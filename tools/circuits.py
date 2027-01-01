#!/usr/bin/env python3
"""Builds the same random redstone circuits on Bloodcraft and on a real vanilla 1.21 server, gives them power, takes it away
again, and compares everything they do, tick by tick.

usage: python3 tools/circuits.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--rounds N] [--seed N] [--strings]

Both servers must be on this machine, with --online no and RCON turned on. docs/ticking.md says how to set up the vanilla one.
With --strings, all of them have tripwires and none have pistons, which is much faster.
Circuits float high above the ground around the origin, and are gone afterwards.
"""
import argparse, collections, random, sys, threading, time

from compare import Client, Rcon, joined, pump, struct, wait

LEVEL, WIDE, HIGH = 150, 8, 3  # How high up circuits are, and how big.
PLACES = [(x * 16 + 4, z * 16 + 4) for x in range(-2, 2) for z in range(-2, 2)]
FLAT, WAYS = ("north", "south", "west", "east"), ("north", "south", "west", "east", "up", "down")
TICK = 0.05
AROUND = 3  # How far pistons may carry blocks out of there.
CLEAR = ["fill %d %d %d %d %d %d air" % (x - 4, LEVEL - 4, z - 4, x + WIDE + 3, LEVEL + HIGH + 5, z + WIDE + 3) for x, z in PLACES]


PARTS = {  # What circuits are made of, and how often.
    "repeater[facing=%(flat)s,delay=%(delay)d]": 8, "comparator[facing=%(flat)s,mode=%(mode)s]": 7, "redstone_torch": 4, "redstone_wall_torch[facing=%(flat)s]": 5,
    "observer[facing=%(way)s]": 6, "glass": 2, "oak_slab[type=%(half)s]": 2, "redstone_block": 1, "redstone_lamp": 3, "waxed_copper_bulb": 3, "note_block": 2, "target": 1,
    "lever[face=floor,facing=%(flat)s,powered=%(on)s]": 1, "cake[bites=%(bites)d]": 1, "composter[level=%(level)d]": 2, "iron_door[facing=%(flat)s,half=lower]": 1,
    "oak_trapdoor[facing=%(flat)s,half=%(half)s]": 2, "oak_fence_gate[facing=%(flat)s]": 1, "powered_rail[shape=%(along)s]": 2, "rail": 1, "sand": 1,
}
PUSHERS = {  # Two in three circuits have all of these too.
    "piston[facing=%(way)s]": 8, "sticky_piston[facing=%(way)s]": 12, "slime_block": 5, "honey_block": 3, "obsidian": 1, "white_glazed_terracotta": 1, "observer[facing=%(way)s] ": 6, "redstone_block ": 3, "sand ": 3, "red_sand": 2,
}


def strings(r, blocks, only):
    """Puts string between hooks into a circuit. Returns where it is."""
    some = []
    for _ in range(r.choice((1, 2, 2, 3))):
        across, y, low, high = r.randrange(WIDE), r.choice((1, 1, 2)), r.choice((0, 0, 1, 2)), r.choice((WIDE - 1, WIDE - 1, WIDE - 2, WIDE - 4))
        at = (lambda n: (n, y, across)) if r.random() < 0.5 else (lambda n: (across, y, n))
        ways = ("east", "west") if at(1)[0] == 1 and at(2)[0] == 2 else ("south", "north")
        for n, what in [(low, "stone"), (high, "stone"), (low + 1, "tripwire_hook[facing=%s]" % ways[0]), (high - 1, "tripwire_hook[facing=%s]" % ways[1])] + [(n, "tripwire") for n in range(low + 2, high - 1)]:
            if what == "stone" or r.random() < 0.97:
                blocks[at(n)] = what
        line = [at(n) for n in range(low + 2, high - 1)]
        some += line
        for c in line:
            # Some of it has sand to fall through it.
            blocks.pop((c[0], c[1] + 1, c[2]), None)
            if r.random() < 0.15:
                blocks[c[0], c[1] + 1, c[2]] = r.choice(("piston[facing=down]", "sticky_piston[facing=down]", "redstone_wire", "stone")[2 * only:])
    return some


def one(r, parts):
    """A random block, and how it is turned."""
    if r.random() < (0.3 if "slime_block" in parts else 0.55):
        return r.choice(("redstone_wire", "redstone_wire", "redstone_wire", "stone"))
    return r.choices(parts, [PARTS.get(p) or PUSHERS[p] for p in parts])[0].strip() % {
        "flat": r.choice(FLAT), "way": r.choice(WAYS), "delay": r.choice((1, 1, 2, 3, 4)), "mode": r.choice(("compare", "subtract")), "half": r.choice(("top", "bottom")),
        "on": r.choice(("true", "false")), "bites": r.randrange(7), "level": r.choice((0, 3, 6, 8)), "along": r.choice(("north_south", "east_west")),
    }


def plan(r, only=False):
    """A circuit: what goes where, from the ground up, and then where power comes and goes."""
    parts = r.sample(list(PARTS), 4) + list(PARTS)[:r.choice((0, 1, 2, 2))]  # Few kinds, so that they have to do with each other.
    pushes = r.random() < 0.67 and not only
    if pushes:
        parts += PUSHERS
    blocks = {(x, 0, z): "stone" for x in range(WIDE) for z in range(WIDE)}
    for y, share in zip(range(1, HIGH + 1), (0.75, 0.55, 0.45) if pushes else (0.95, 0.4, 0.2)):
        for x in range(WIDE):
            for z in range(WIDE):
                if r.random() < share:
                    blocks[x, y, z] = one(r, parts)
                    if blocks[x, y, z].startswith("iron_door"):
                        blocks[x, y + 1, z] = blocks[x, y, z].replace("lower", "upper")
    for x, y, z in [at for at in blocks if at[1]]:
        # Something to stand on, for some of those that need it.
        if y > 1 and (x, y - 1, z) not in blocks and r.random() < 0.7:
            blocks[x, y - 1, z] = "stone"
    line = strings(r, blocks, only) if only or r.random() < 0.4 else []
    # Where it reaches much.
    near = lambda x, z: sum(blocks.get((x + a, 1, z + b), "").startswith(("redstone_wire", "repeater", "comparator", "piston", "sticky")) for a, b in ((0, 1), (1, 0), (0, -1), (-1, 0)))
    a, b, c = [(x, 1, z) for _, x, z in sorted(((near(x, z) + r.random() * 2, x, z) for x in range(WIDE) for z in range(WIDE)), reverse=True)[:3]]
    power = [r.choice(("redstone_block", "redstone_block", "redstone_block", "stone", "redstone_torch", "lever[face=floor,powered=true]")) for _ in range(3)]
    steps = [(a, power[0]), (b, power[1]), (a, "air"), (c, power[2]), (b, "air"), (a, power[0]), (c, "air"), (a, "air")]
    if line:  # Half of what happens is done to the string, or to what is over it.
        for n in r.sample(range(8), 4):
            x, y, z = r.choice(line)
            steps[n] = r.choice((((x, y, z), "air"), ((x, y, z), "tripwire"), ((x, y, z), "tripwire[disarmed=true]"), ((x, y, z), "tripwire[powered=true]"), ((x, y + 2, z), "sand"), ((x, y + 2, z), "sand"), ((x, y, z), "stone")))
    return sorted(blocks.items(), key=lambda b: (b[0][1], b[0])), steps


class Side:
    """One of the servers, and someone there who watches."""

    def __init__(self, port, console, password):
        self.rcon = Rcon(console, password)
        self.name = "Watcher%d" % (time.time() % 1e6)
        self.eyes = Client(port, self.name)
        self.news, self.now = [], {}
        self.clicks = 0  # Of tripwires.
        self.refused = None  # What a server didn't understand, if anything.

    def settle(self):
        for line in "gamemode creative %s", "tp %s 0 156 0 0 0", "effect give %s resistance infinite 255 true":
            self.rcon(line % self.name)
        self.eyes.send(joined(0x23, b"\2"))
        pump([self.eyes], time.monotonic() + 0.3)
        self.eyes.send(b"".join(self.eyes.confirm))
        self.eyes.confirm, self.eyes.listening = [], True

    def hear(self):
        """Notes when everything was heard that came just now."""
        when = time.monotonic()
        for what, *more in self.eyes.heard:
            if what == "block":
                self.add(when, more[0], more[1])
            elif what == "blocks":
                n = int(more[0], 16)
                x, z, y = ((n >> at & (1 << wide) - 1 ^ 1 << wide - 1) - (1 << wide - 1) for at, wide in ((42, 22), (20, 22), (0, 20)))
                for b in more[1]:
                    self.add(when, (x * 16 + (b >> 8 & 15), y * 16 + (b & 15), z * 16 + (b >> 4 & 15)), b >> 12)
            elif what in ("does", "broke"):
                self.news.append((when, more[0] if what == "does" else more[1], (what, *more)))
            elif what == "sound":
                x, y, z, loud, pitch = more[1]
                if 1392 < more[0] < 1397:
                    self.clicks += 1
                self.news.append((when, (x // 8, y // 8, z // 8), (what, more[0], loud, pitch)))
        self.eyes.heard = []

    def add(self, when, at, state):
        self.now[at] = state
        self.news.append((when, at, state))

    def tell(self, lines):
        for line in lines:
            said = self.rcon(line)
            if not said.startswith(("Changed", "Successfully", "Could not set", "No blocks", "Gamerule", "Set the time")):
                self.refused = "%s: %s" % (line, said)


def listen(sides, seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        for s in sides:
            pump([s.eyes], time.monotonic() + 0.002)
            s.hear()


def both(sides, lines):
    """Says the same to both, while listening."""
    threads = [threading.Thread(target=s.tell, args=(lines,)) for s in sides]
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        listen(sides, 0.01)
    assert not any(s.refused for s in sides), [s.refused for s in sides]


def within(at, place):
    # Sand that fell out of one lies on the ground below for ever.
    return at[1] > LEVEL - 20 and all(0 <= at[i] - p + AROUND < WIDE + 2 * AROUND for i, p in zip((0, 2), place))


def story(news, place):
    """What happened in one circuit: for each tick in which a block changed, when that was and how they look then. And what was
    heard, which vanilla sends at once, so what a command sets off may come a tick before the blocks."""
    ticks, heard = [], collections.Counter()
    for when, at, what in news:
        if not within(at, place):
            continue
        if not isinstance(what, int):
            heard[at, what] += 1
            continue
        if not ticks or when - ticks[-1][2] > TICK / 2:
            ticks.append([round((when - ticks[0][2]) / TICK) if ticks else 0, {}, when])
        ticks[-1][1][at] = what
    return [(n, sorted(what.items())) for n, what, _ in ticks], heard


def play(sides, seed, only=False):
    """Plays one round. Returns how many circuits did nothing, something and never stop, and what differed."""
    circuits = [plan(random.Random("%d %d" % (seed, i)), only) for i in range(len(PLACES))]
    at = lambda place, c: "%d %d %d" % (place[0] + c[0], LEVEL + c[1], place[1] + c[2])
    for s in sides:
        s.now = {}
    both(sides, ["setblock %s %s" % (at(place, c), what) for place, (blocks, _) in zip(PLACES, circuits) for c, what in blocks if "piston" not in what])
    listen(sides, 2)
    # Pistons move as soon as they are there, so each goes in once the last is done.
    late = [[b for b in blocks if "piston" in b[1]] for blocks, _ in circuits]
    for n in range(max(map(len, late))):
        both(sides, ["setblock %s %s" % (at(place, some[n][0]), some[n][1]) for place, some in zip(PLACES, late) if n < len(some)])
        listen(sides, 0.5)
    for s in sides:
        s.news = []
    listen(sides, 1)
    restless = [any(within(c, place) for s in sides for _, c, _ in s.news) for place in PLACES]
    unlike = [{c: n for c, n in sides[0].now.items() if within(c, place)} != {c: n for c, n in sides[1].now.items() if within(c, place)} for place in PLACES]
    odd, counts = {}, collections.Counter(steps=0)
    for i, place in enumerate(PLACES):
        if restless[i]:
            counts["never rest"] += 1
        elif unlike[i]:
            counts["differ before they start"] += 1
            odd[i] = "at first", *[{c: n for c, n in a.now.items() if within(c, place) and b.now.get(c) != n} for a, b in (sides, sides[::-1])]
    for step in range(8):
        for s in sides:
            s.news = []
        both(sides, ["setblock %s %s" % (at(place, steps[step][0]), steps[step][1]) for place, (_, steps) in zip(PLACES, circuits)])
        listen(sides, 1.6)
        for i, place in enumerate(PLACES):
            if restless[i] or i in odd:
                continue
            (ours, loud), (vanilla, noisy) = (story(s.news, place) for s in sides)
            # Those that go on for ever are only compared for as long as both were heard.
            restless[i] = any(within(c, place) and when > time.monotonic() - 0.7 for s in sides for when, c, _ in s.news)  # Power would go at another moment.
            most = min(len(ours), len(vanilla)) - 1 if restless[i] else None
            ours, vanilla = ours[:most], vanilla[:most]
            counts["steps"] += len(vanilla)
            counts["changes"] += sum(len(w) for _, w in vanilla)
            for (_, what), n in noisy.items():
                if what[0] == "does" and what[3] in (121, 128):
                    counts[("pushes", "pulls", "drops")[int(what[2][:2])]] += n
            if [w for _, w in ours] != [w for _, w in vanilla]:
                n = next(n for n in range(max(len(ours), len(vanilla))) if ours[n:n + 1] != vanilla[n:n + 1])
                odd[i] = "push %d, step %d of %d" % (step, n, len(vanilla)), ours[n:n + 1], vanilla[n:n + 1]
            elif most is None and loud != noisy:
                odd[i] = "push %d, heard" % step, dict(loud - noisy), dict(noisy - loud)
            elif ours != vanilla:
                counts["only differ in when"] += 1
                if any(abs(a - b) > 1 for (a, _), (b, _) in zip(ours, vanilla)):
                    odd[i] = "push %d, when" % step, [n for n, _ in ours], [n for n, _ in vanilla]
    both(sides, CLEAR)
    listen(sides, 0.3)
    counts["circuits"] = len(PLACES)
    return counts, odd, circuits


def daylight(sides, seed):
    """Compares daylight detectors under all kinds of roof, at all times of day. Returns how many ever differed."""
    r = random.Random(seed)
    cycle = sides[1].rcon("gamerule doDaylightCycle").split()[-1]
    lines, eyes = ["gamerule doDaylightCycle false"], []
    for place in PLACES:
        x, z = place
        lines.append("fill %d %d %d %d %d %d stone" % (x, LEVEL, z, x + WIDE - 1, LEVEL, z + WIDE - 1))
        for _ in range(10):
            a, y, b = x + r.randrange(WIDE), LEVEL + 1 + r.choice((0, 0, 1)), z + r.randrange(WIDE)
            eyes.append((a, y, b))
            lines.append("setblock %d %d %d daylight_detector[inverted=%s]" % (a, y, b, r.choice(("true", "false"))))
        for _ in range(r.choice((0, 3, 6))):
            low = [x + r.randrange(-1, WIDE), LEVEL + 1 + r.randrange(3), z + r.randrange(-1, WIDE)]
            high = [min(c + r.randrange(5), top) for c, top in zip(low, (x + WIDE, LEVEL + 4, z + WIDE))]
            lines.append("fill %d %d %d %d %d %d %s keep" % (*low, *high, r.choice(("stone", "stone", "glass", "oak_leaves", "oak_slab", "tinted_glass"))))
    for s in sides:
        s.now = {}
    both(sides, lines)
    odd, levels = {}, collections.Counter()
    for when in [0, 6000, 12000, 18000] + [r.randrange(24000) for _ in range(12)]:
        both(sides, ["time set %d" % when])
        listen(sides, 1.3)
        for at in eyes:
            ours, vanilla = (s.now.get(at) for s in sides)
            levels[vanilla] += 1
            assert vanilla, "nobody heard of the detector at %d %d %d" % at
            if ours != vanilla:
                odd[at] = when, ours, vanilla
    both(sides, CLEAR + ["time set 1000", "gamerule doDaylightCycle %s" % cycle])
    listen(sides, 1)
    print("%d daylight detectors were in %d states, and %d ever differed: %s" % (len(eyes), len(levels), len(odd), list(odd.items())[:4]))
    return len(odd)


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "our_console", "vanilla", "console":
        args.add_argument(name, type=int)
    args.add_argument("password")
    for name, usual in ("rounds", 5), ("seed", 1):
        args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--strings", action="store_true")
    args = args.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    sides = Side(args.ours, args.our_console, args.password), Side(args.vanilla, args.console, args.password)
    wait([s.eyes for s in sides], lambda: all(s.eyes.place and s.eyes.count >= 169 for s in sides))
    for s in sides:
        s.rcon("gamerule randomTickSpeed 0")
        s.rcon("gamerule doTileDrops false")
        s.rcon("gamerule doEntityDrops false")  # Where sand that became an item lands, on a pressure plate or not, is up to chance.
        s.settle()
    both(sides, CLEAR)  # Something may be left of a run that was stopped.
    listen(sides, 0.5)
    total, twice = collections.Counter(), 0 if args.strings else daylight(sides, args.seed)
    for seed in range(args.seed, args.seed + args.rounds):
        counts, odd, circuits = play(sides, seed, args.strings)
        total += counts
        if not odd:
            continue
        # A late tick changes things too, so only what happens twice counts.
        _, again, _ = play(sides, seed, args.strings)
        for i in odd.keys() & again.keys():
            twice += 1
            if twice < 6:
                print("round %d, circuit %d at %s, given %s: %s\n  ours:    %s\n  vanilla: %s" % (seed, i, PLACES[i], circuits[i][1][:4], *again[i]))
        print("round %d: %d differed, and %d of them again" % (seed, len(odd), len(odd.keys() & again.keys())))
    total["clicks of hooks"] = sides[1].clicks
    print(", ".join("%s %d" % n for n in sorted(total.items())))
    print("%d circuits differed twice" % twice)
    sys.exit(bool(twice))


if __name__ == "__main__":
    main()
