#!/usr/bin/env python3
"""Sets off the same TNT on Bloodcraft and on a real vanilla 1.21 server, and compares how often each block goes, how players are
pushed, how long it all takes, and what clients are told.

usage: python3 tools/blasts.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--scenes N] [--times N] [--seed N]

Both servers must be on this machine, with --online no and RCON turned on. docs/ticking.md says how to set up the vanilla one.
Explosions are random, so each scene is there 16 times at once, and is played several times over. That every ray goes where
vanilla's would, given the same random numbers, is what src/blast_tests.blood tests.
"""
import argparse, collections, math, random, sys, time, types

from circuits import CLEAR, LEVEL, PLACES, Side, both, listen
from compare import Client, Fields, joined, pump, struct, wait

BLOCKS = "stone dirt glass oak_planks obsidian iron_block end_stone sandstone oak_log white_wool bricks oak_slab oak_stairs[facing=west] oak_fence cobblestone_wall netherrack oak_leaves[persistent=true] ice soul_sand torch red_carpet redstone_wire cauldron oak_trapdoor glass_pane deepslate".split()
WALLS = "obsidian", "stone", "oak_planks", "glass", "white_wool"
TNT, LIGHT = (3, 1, 3), (2, 1, 3)  # Redstone goes next to it.
WIDE, HIGH = 8, 4


def plan(r):
    """What is around the TNT, where more of it is, and where a player stands."""
    kinds = r.sample(BLOCKS, 7)
    share = r.choice((0.25, 0.5, 0.8))
    blocks = {(x, 0, z): r.choice(("stone", "obsidian", "dirt")) for x in range(WIDE) for z in range(WIDE)}
    for y in range(1, HIGH):
        for x in range(WIDE):
            for z in range(WIDE):
                if r.random() < share:
                    blocks[x, y, z] = r.choice(kinds)
    for _ in range(r.choice((0, 0, 1, 3))):
        blocks[r.randrange(WIDE), r.randrange(1, HIGH), r.randrange(WIDE)] = "tnt"
    # It hops when it is lit, so walls keep it from going anywhere, or nobody would be pushed the same way twice.
    for x, z in (-1, 0), (1, 0), (0, -1), (0, 1):
        blocks[TNT[0] + x, TNT[1], TNT[2] + z] = r.choice(WALLS)
    blocks[3, 0, 3] = "obsidian"
    # Open above, so that whoever is over it feels it.
    for spot in TNT, LIGHT, (3, 2, 3), (3, 3, 3):
        blocks.pop(spot, None)
    stand = tuple(r.choice(some) + r.uniform(0, 1) for some in ((1, 2, 3, 4, 6, 8), (2, 3, 3, 4, 5), (0, 2, 3, 4, 5, 7)))
    if r.random() < 0.7:  # Nothing between them, or little.
        for n in range(30):
            blocks.pop(tuple(math.floor(a + (b - a) * n / 30) for a, b in zip((3.5, 1.9, 3.5), (stand[0], stand[1] + 1, stand[2]))), None)
    for x in -1, 0, 1:  # Nobody can stand in a block.
        for z in -1, 0, 1:
            for y in 0, 1, 2:
                spot = tuple(math.floor(c + d) for c, d in zip(stand, (x * 0.3, y * 0.9, z * 0.3)))
                if spot[1] > 1:
                    blocks.pop(spot, None)
    return sorted(blocks.items(), key=lambda b: (b[1] == "tnt", b[0][1], b[0])), stand


class Show:
    """What was seen of one scene on one server."""

    def __init__(self):
        self.gone, self.tries = collections.Counter(), 0
        self.fuses, self.chained, self.pushes, self.slow = [], [], [], []
        self.told = collections.Counter()
        self.looks = set()  # The rest of each packet about an explosion.
        self.first, self.counts = [], collections.Counter()


def read_blast(data):
    p = Fields(data)
    *at, strength = struct.unpack(">dddf", p.recv(28))
    spots = [struct.unpack(">bbb", p.recv(3)) for _ in range(p.varint())]
    return at, spots, struct.unpack(">fff", p.recv(12)), (strength, p.data[p.at:].hex())


def play(sides, people, blocks, stand, shows):
    """Plays a scene in all places at once."""
    at = lambda place, c: "%r %r %r" % (place[0] + c[0], LEVEL + c[1], place[1] + c[2])
    for s in sides:
        s.now, s.eyes.blasts = {}, []
    both(sides, ["setblock %s %s" % (at(place, c), what) for place in PLACES for c, what in blocks])
    for n, s in enumerate(sides):
        for p, place in zip(people, PLACES):
            s.rcon("tp %s %s 0 0" % (p.name, at(place, stand)))
    pump([c for p in people for c in p.both], time.monotonic() + 0.3)
    for p in people:
        for c in p.both:
            c.send(b"".join(c.confirm))
            c.confirm, c.blasts = [], []
    both(sides, ["setblock %s tnt" % at(place, TNT) for place in PLACES])
    listen(sides, 0.3)
    before = [dict(s.now) for s in sides]
    for s in sides:
        s.news, s.eyes.blasts = [], []
    both(sides, ["setblock %s redstone_block" % at(place, LIGHT) for place in PLACES])
    clients = [c for p in people for c in p.both]
    until = time.monotonic() + 5.4 + 1.5 * sum(what == "tnt" for _, what in blocks)
    while time.monotonic() < until:
        listen(sides, 0.05)
        pump(clients, time.monotonic() + 0.005)
    for n, (s, show) in enumerate(zip(sides, shows)):
        where = lambda c: next((i for i, (x, z) in enumerate(PLACES) if -4 <= c[0] - x < 12 and -4 <= c[2] - z < 12), None)
        lit, known = {}, {}
        for when, kind, data in s.eyes.blasts:
            p = Fields(data)
            if kind == 0x01:
                who = p.varint()
                p.recv(16)
                if p.varint() != 106:
                    continue
                known[who] = [when, struct.unpack(">ddd", p.recv(24)), []]
                show.first.append((p.recv(3).hex(), p.varint(), [v / 8000 for v in struct.unpack(">hhh", p.recv(6))][1]))
            elif kind == 0x20:
                spot, spots, push, rest = read_blast(data)
                show.looks.add(rest)
                # Which one it was: the nearest that isn't done.
                near = min((w for w in known if len(known[w]) == 3), key=lambda w: math.dist(known[w][1], spot), default=None)
                if near is None:
                    continue
                known[near].append(when)
            elif kind != 0x42:
                who = p.varint()
                if who in known:
                    known[who][2].append(kind)
        for came, spot, told, *went in known.values():
            first = tuple(int(math.floor(c)) for c in spot) in {(x + 3, LEVEL + 1, z + 3) for x, z in PLACES}
            (show.fuses if first else show.chained).append(told.count(0x58))  # One for each tick.
            if first:
                show.told.update(told)
                show.slow.append((went[0] - came) / 0.05 - told.count(0x58) if went else 0)
        show.counts["lit"] += len(known)
        show.counts["went off"] += sum(len(k) > 3 for k in known.values())
        show.tries += len(PLACES)
        for spot, state in before[n].items():
            i = where(spot)
            if i is not None and state and spot[1] >= LEVEL and s.now.get(spot) == 0:
                show.gone[spot[0] - PLACES[i][0], spot[1] - LEVEL, spot[2] - PLACES[i][1]] += 1
        for p, place in zip(people, PLACES):
            mine = [read_blast(d) for _, kind, d in p.both[n].blasts if kind == 0x20]
            first = [push for spot, _, push, _ in mine if math.dist(spot, (place[0] + 3.5, LEVEL + 1, place[1] + 3.5)) < 1]
            show.pushes.append(first[0] if first else None)
            show.counts["told players"] += len(mine)
    both(sides, CLEAR)
    listen(sides, 0.3)


def mean(some):
    return sum(some) / max(len(some), 1)


def unlike(blocks, ours, vanilla):
    """What differs more than chance allows."""
    odd = []
    for c, what in blocks:
        a, b, n = ours.gone[c], vanilla.gone[c], ours.tries
        share = (a + b) / (2 * n)
        if abs(a - b) > max(4.5 * math.sqrt(2 * n * share * (1 - share)), 1):
            odd.append("%s at %s went %d and %d times of %d" % (what, c, a, b, n))
    for name in "fuses", "chained":
        a, b = getattr(ours, name), getattr(vanilla, name)
        # A random number of ticks from 10 to 29 for those that others light, which is 5.8 from the middle on average.
        if abs(mean(a) - mean(b)) > (4.5 * 5.8 * math.sqrt(1 / max(len(a), 1) + 1 / max(len(b), 1)) if name == "chained" else 0) or name == "chained" and a and not 11 <= min(a) <= max(a) <= 30:  # Once more, as it appears.
            odd.append("%s take %.1f and %.1f ticks, from %d to %d and from %d to %d" % (name, mean(a), mean(b), min(a), max(a), min(b), max(b)))
    if None in ours.pushes or None in vanilla.pushes:
        odd.append("%d and %d players heard nothing" % (ours.pushes.count(None), vanilla.pushes.count(None)))
    else:
        a, b = ([mean([p[i] for p in s.pushes]) for i in range(3)] for s in (ours, vanilla))
        if math.dist(a, b) > 0.03:
            odd.append("players are pushed by %s and %s" % (a, b))
    if ours.looks != vanilla.looks:
        odd.append("explosions look like %s and %s" % (ours.looks, vanilla.looks))
    a, b = ({(turn, more, round(up, 2)) for turn, more, up in s.first} for s in (ours, vanilla))
    if a != b:
        odd.append("TNT appears as %s and %s" % (a, b))
    for kind in {*ours.told, *vanilla.told}:
        a, b = (s.told[kind] / max(len(s.fuses), 1) for s in (ours, vanilla))
        if abs(a - b) > max(0.05 * max(a, b), 1):
            odd.append("packets of kind 0x%02X come %.1f and %.1f times for each" % (kind, a, b))
    for s, who in (ours, "ours"), (vanilla, "vanilla"):
        if s.counts["lit"] != s.counts["went off"]:
            odd.append("%s: %s" % (who, dict(s.counts)))
    return odd


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "our_console", "vanilla", "console":
        args.add_argument(name, type=int)
    args.add_argument("password")
    for name, usual in ("scenes", 2), ("times", 4), ("seed", 1):
        args.add_argument("--" + name, type=int, default=usual)
    args = args.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    sides = Side(args.ours, args.our_console, args.password), Side(args.vanilla, args.console, args.password)
    wait([s.eyes for s in sides], lambda: all(s.eyes.place and s.eyes.count >= 169 for s in sides))
    for s in sides:
        for line in "gamerule randomTickSpeed 0", "gamerule doTileDrops false", "gamerule doEntityDrops false", "gamerule fallDamage false", "gamerule spawnRadius 0":
            s.rcon(line)
        s.settle()
    both(sides, CLEAR)
    stamp = time.time() % 1e6
    people = [types.SimpleNamespace(name="B%d_%d" % (i, stamp)) for i in range(len(PLACES))]
    for p in people:
        p.both = [Client(s.eyes.s.getpeername()[1], p.name) for s in sides]
    clients = [c for p in people for c in p.both]
    wait(clients + [s.eyes for s in sides], lambda: all(c.place and c.count >= 25 for c in clients))
    for s in sides:
        for p in people:
            s.rcon("gamemode creative " + p.name)
    bad = 0
    for seed in range(args.seed, args.seed + args.scenes):
        blocks, stand = plan(random.Random(seed))
        shows = Show(), Show()
        for _ in range(args.times):
            play(sides, people, blocks, stand, shows)
        ours, vanilla = shows
        odd = unlike(blocks, ours, vanilla)
        bad += len(odd)
        print("scene %d: %d blocks, of which %.1f and %.1f go, TNT burns %.1f and %.1f ticks, %d and %d more with %.1f and %.1f, pushes %s and %s" % (
            seed, len(blocks), *(sum(s.gone.values()) / s.tries for s in shows), mean(ours.fuses), mean(vanilla.fuses), len(ours.chained), len(vanilla.chained), mean(ours.chained), mean(vanilla.chained),
            *(["%.3f" % mean([p[i] for p in s.pushes if p]) for i in range(3)] for s in shows)))
        print("  late by %.1f and %.1f ticks at most, told for each: %s and %s" % (*(max(s.slow, default=0) for s in shows), *({"0x%02X" % k: round(n / max(len(s.fuses), 1), 1) for k, n in sorted(s.told.items())} for s in shows)))
        for what in odd[:12]:
            print("  DIFFERS: " + what)
    for c in clients:
        assert not c.gone, c.heard[-1:]
    print("%d things differ" % bad)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
