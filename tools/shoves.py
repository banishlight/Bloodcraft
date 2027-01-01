#!/usr/bin/env python3
"""Has random pistons push players on Bloodcraft and on a real vanilla 1.21 server, and compares where they end up, exactly.

usage: python3 tools/shoves.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD OURS_WORLD VANILLA_WORLD [--rounds N] [--seed N]

Both servers must be on this machine, with --online no and RCON turned on, and the last two are their worlds' folders: what is
compared is what each saves about the players. docs/ticking.md says how to set up the vanilla one.
"""
import argparse, collections, random, sys, time, types

from circuits import CLEAR, LEVEL, PLACES, WAYS, WIDE, Side, both, listen
from compare import Client, Pair, joined, pump, struct, wait

AHEAD = {"north": (0, 0, -1), "south": (0, 0, 1), "west": (-1, 0, 0), "east": (1, 0, 0), "up": (0, 1, 0), "down": (0, -1, 0)}
LOADS = ["stone", "slime_block", "honey_block", "honey_block", "oak_slab[type=bottom]", "oak_slab[type=top]", "oak_stairs[facing=west]", "oak_stairs[facing=north,half=top]", "oak_fence", "cobblestone_wall",
    "oak_trapdoor[facing=east,open=true]", "glass_pane", "repeater", "oak_fence_gate", "enchanting_table", "soul_sand", "lightning_rod", "composter", "cauldron", "candle[candles=3]", "oak_trapdoor[facing=north,half=top]", "lantern", "daylight_detector", "sand", "iron_bars", "snow[layers=3]"]
STICKS = "slime_block", "honey_block"


def plan(r):
    """What to build, where the player stands, and what happens to the piston."""
    way = r.choice(WAYS)
    ahead = AHEAD[way]
    base = (3, 3, 3)
    blocks = {}
    if r.random() < 0.6:
        blocks.update({(x, 2, z): "stone" for x in range(7) for z in range(7)})
    at = base
    for _ in range(r.choice((0, 1, 1, 2, 3))):
        at = tuple(a + b for a, b in zip(at, ahead))
        blocks[at] = r.choice(LOADS)
        if blocks[at] in STICKS:  # And something next to it.
            for _ in range(r.randrange(3)):
                blocks.setdefault(tuple(a + b for a, b in zip(at, AHEAD[r.choice(WAYS)])), r.choice(LOADS))
    near = r.choice(sorted(blocks.keys() - {(x, 2, z) for x in range(7) for z in range(7)}) or [base]) if r.random() < 0.8 else base
    blocks[base] = r.choice(("piston", "sticky_piston", "sticky_piston")) + "[facing=%s]" % way
    if r.random() < 0.6:  # On top of it, which is the height of something.
        stand = near[0] + r.uniform(-0.25, 1.25), near[1] + r.choice((0.5, 0.875, 0.9375, 1, 1, 1, 1.5)), near[2] + r.uniform(-0.25, 1.25)
    else:
        stand = tuple(c + d + r.choice((0.5, r.uniform(-0.3, 1.3))) for c, d in zip(near, ahead))
        stand = stand[0], near[1] + ahead[1] + r.choice((0, 0, 0, 0.5, -1, r.uniform(-1.8, 1))), stand[2]
    power = tuple(a - b for a, b in zip(base, ahead))
    return sorted(blocks.items(), key=lambda b: ("piston" in b[1], b[0])), stand, power, [r.random() < 0.85 for _ in range(5)]


def play(sides, folders, seed, apart=0):
    """Plays one round. Players arrive up to `apart` seconds earlier on one side than on the other. Returns the players, each with what differed if anything did, and how many of them were moved at all."""
    plans = [plan(random.Random("%d %d" % (seed, i))) for i in range(len(PLACES))]
    at = lambda place, c: "%r %r %r" % (place[0] + c[0], LEVEL + c[1], place[1] + c[2])
    both(sides, ["setblock %s %s" % (at(place, c), what) for place, (blocks, *_) in zip(PLACES, plans) for c, what in blocks])
    stamp = time.time() % 1e6
    people = [types.SimpleNamespace(name="S%d_%d" % (i, stamp), answers=0, differs=None, log=[], goal=([b for b in p[0] if b[0][1] != 2 or b[1] != "stone"], *p[1:])) for i, p in enumerate(plans)]
    for p in people:
        p.both = [Client(s.eyes.s.getpeername()[1], p.name) for s in sides]
    clients = [c for p in people for c in p.both]
    wait(clients + [s.eyes for s in sides], lambda: all(c.place and c.count >= 25 for c in clients))
    for s in random.sample(sides, 2):
        pump(clients, time.monotonic() + random.uniform(0, apart))
        for p, place, (_, stand, *_) in zip(people, PLACES, plans):
            for line in "gamemode survival %s", "effect give %s resistance infinite 255 true", "tp %s " + at(place, stand) + " 0 0":
                s.rcon(line % p.name)
    pump(clients, time.monotonic() + 0.4)
    for c in clients:
        c.send(b"".join(c.confirm))
        c.confirm = []
    listen(sides, 0.4)
    for step in range(5):
        both(sides, ["setblock %s %s" % (at(place, power), "air" if step % 2 else "redstone_block") for place, (_, _, power, steps) in zip(PLACES, plans) if steps[step]])
        listen(sides, 0.45)
        pump(clients, time.monotonic() + 0.02)
    for c in clients:
        assert not c.gone, c.heard[-1:]
        c.s.close()
    listen(sides, 0.3)
    moved = 0
    for p, place, (_, stand, *_) in zip(people, PLACES, plans):
        Pair.compare_saves(p, folders, ["Pos"])  # How fast they fall when they leave depends on the tick.
        x, y, z = p.saved[1]["Pos"]
        moved += abs(x - place[0] - stand[0]) + abs(z - place[1] - stand[2]) + max(0, y - LEVEL - stand[1]) > 0.001
    both(sides, CLEAR)
    listen(sides, 0.3)
    return people, moved


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "our_console", "vanilla", "console":
        args.add_argument(name, type=int)
    for name in "password", "our_world", "world":
        args.add_argument(name)
    for name, usual in ("rounds", 10), ("seed", 1):
        args.add_argument("--" + name, type=int, default=usual)
    args = args.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    sides = Side(args.ours, args.our_console, args.password), Side(args.vanilla, args.console, args.password)
    wait([s.eyes for s in sides], lambda: all(s.eyes.place and s.eyes.count >= 169 for s in sides))
    for s in sides:
        for line in "gamerule randomTickSpeed 0", "gamerule doTileDrops false", "gamerule fallDamage false", "gamerule spawnRadius 0":
            s.rcon(line)
        s.settle()
    both(sides, CLEAR)
    listen(sides, 0.5)
    folders, total, always = (args.our_world, args.world), collections.Counter(), 0
    for seed in range(args.seed, args.seed + args.rounds):
        people, moved = play(sides, folders, seed)
        total += {"players": len(people), "moved": moved}
        # A late tick changes things too. And someone in the air falls a little further each tick, until they land, and is put back. Whether
        # honey carries them and how they fit between blocks depends on that. So this counts only if no try on one side ever ends like one on the other.
        odd = {i: [{s["Pos"]} for s in p.saved] for i, p in enumerate(people) if p.differs}
        total["differed once"] += len(odd)
        for _ in range(6):
            if odd:
                people, _ = play(sides, folders, seed, 1.5)
                for ends, p in [(ends, people[i]) for i, ends in odd.items()]:
                    for seen, s in zip(ends, p.saved):
                        seen.add(s["Pos"])
                odd = {i: ends for i, ends in odd.items() if not ends[0] & ends[1]}
        for i, ends in odd.items():
            always += 1
            if always < 8:
                print("round %d, place %d at %s: %s\n  ours:    %s\n  vanilla: %s" % (seed, i, PLACES[i], people[i].goal, *ends))
    print(", ".join("%s %d" % n for n in sorted(total.items())))
    print("%d always differed" % always)
    sys.exit(bool(always))


if __name__ == "__main__":
    main()
