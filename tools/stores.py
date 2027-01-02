#!/usr/bin/env python3
"""Lets the same machines of hoppers, chests, droppers, furnaces and comparators run on Bloodcraft and on a real vanilla 1.21 server, and compares
what is where in the end, and every block that changed until then, tick by tick.

usage: python3 tools/stores.py ./bloodcraft VANILLA_FOLDER VANILLA_JAR [--seed N] [--ticks N] [--port N]

It works as tools/drops.py does: vanilla builds them with time standing still and saves that world, and then ours and vanilla, twice, go on
with a copy each, for exactly as many ticks. What the two vanillas don't agree on is up to chance, so it isn't compared.
Now and then they agree by chance, so only what differs twice with the same seed is a mistake.
"""
import argparse, collections, json, os, random, shutil, sys, tempfile, time

import drops
from compare import Client, Fields, read_nbt
from drops import FLOOR, SCENES, SIDE, chunks_of
from saving import Server

FLAT, WAYS = ("north", "south", "west", "east"), ("north", "south", "west", "east", "up", "down")
HIGH = 4
STEP = {"north": (0, 0, -1), "south": (0, 0, 1), "west": (-1, 0, 0), "east": (1, 0, 0), "up": (0, 1, 0), "down": (0, -1, 0)}
BACK = dict(zip(WAYS, ("south", "north", "east", "west", "down", "up")))
CLOCKWISE = {"north": "east", "east": "south", "south": "west", "west": "north"}
SIZES = {"chest": 27, "trapped_chest": 27, "barrel": 27, "shulker_box": 27, "red_shulker_box": 27, "hopper": 5, "dropper": 9, "dispenser": 9, "furnace": 3, "blast_furnace": 3, "smoker": 3}
FURNACES = "furnace", "blast_furnace", "smoker"
THINGS = [("stone", 64), ("stone", 64), ("dirt", 64), ("oak_sign", 16), ("diamond_sword", 1), ("shulker_box", 1), ("feather", 64)]
# What there is where there are furnaces.
HOT = [("raw_iron", 64), ("iron_ore", 64), ("sand", 64), ("cobblestone", 64), ("beef", 64), ("potato", 64), ("wet_sponge", 64), ("coal", 64), ("stick", 64), ("bamboo", 64), ("bamboo", 64), ("oak_slab", 64), ("bucket", 16), ("lava_bucket", 1), ("feather", 64)]


def item(r, few):
    name, most = r.choice(HOT if r.hot and r.random() < 0.9 else THINGS)
    return name, r.choice((1, 1, 2, 3, 5)) if few and most > 5 else min(most, r.choice((1, 3, 16, 63, 64)))


def holding(r, what, size):
    """What is in one of them at first."""
    full, slots = r.random(), {}
    if what in FURNACES:
        some = lambda all: '{Slot:%%db,id:"minecraft:%s",count:%d}' % (r.choice(all), r.choice((1, 1, 2, 5, 62, 64)))
        slots = [some(all) % i for i, all in enumerate((("raw_iron", "beef", "sand", "wet_sponge", "stick"), ("coal", "bamboo", "bamboo", "stick"), ("iron_ingot", "cooked_beef", "glass", "sponge"))) if r.random() < (0.7, 0.6, 0.3)[i]]
        return "{Items:[%s],BurnTime:%ds,CookTime:%ds,CookTimeTotal:%ds}" % (",".join(slots), r.choice((0, 0, 1, 5, 150)), r.choice((0, 50, 90, 99)), r.choice((0, 100, 100, 100, 200)))
    if full < 0.1:
        slots = {i: item(r, False) for i in range(size)}
    elif full < 0.75:
        slots = {r.randrange(size) if r.random() < 0.3 else i: item(r, True) for i in range(r.choice((1, 1, 2, 3)))}
    if "shulker" in what:
        slots = {i: s for i, s in slots.items() if s[0] != "shulker_box"}
    more = ["Items:[%s]" % ",".join('{Slot:%db,id:"minecraft:%s",count:%d}' % (i, *s) for i, s in slots.items())]
    if what == "hopper" and r.random() < 0.3:
        more.append("TransferCooldown:%d" % r.choice((0, 1, 3, 7, 8, 20)))
    return "{%s}" % ",".join(more)


def one(r, kinds):
    what = r.choice(kinds)
    if what in ("chest", "trapped_chest"):
        return "%s[facing=%s]" % (what, r.choice(FLAT))
    if what == "hopper":
        return "hopper[facing=%s]" % r.choice(("down", "down") + FLAT)
    if what in FURNACES:
        return "%s[facing=%s]" % (what, r.choice(FLAT))
    if what in SIZES:
        return "%s[facing=%s]" % (what, r.choice(WAYS))
    return what.replace("FLAT", r.choice(FLAT)).replace("WAY", r.choice(WAYS)).replace("MODE", r.choice(("compare", "compare", "subtract"))).replace("DELAY", str(r.choice((1, 1, 2, 4))))


def plan(r):
    """Blocks by where they are, and entities as commands have them."""
    r.hot = r.random() < 0.5
    kinds = [*FURNACES] * 2 * r.hot + ["hopper"] * 7 + r.sample(["chest", "chest", "trapped_chest", "barrel", "shulker_box", "red_shulker_box"] + ["dropper", "dropper", "dispenser"] * (r.random() < 0.5), 4)
    others = ["redstone_wire", "redstone_wire", "redstone_wire", "comparator[facing=FLAT,mode=MODE]", "comparator[facing=FLAT,mode=MODE]"] + r.sample(
        ["repeater[facing=FLAT,delay=DELAY]", "redstone_lamp", "observer[facing=WAY]", "observer[facing=WAY]", "redstone_torch", "redstone_block", "waxed_copper_bulb", "piston[facing=WAY]", "sticky_piston[facing=WAY]", "stone", "glass", "composter[level=5]"], 4)
    blocks = {(x, 0, z): "stone" for x in range(-1, SIDE + 1) for z in range(-1, SIDE + 1)}
    for i in range(-1, SIDE + 1):  # Nothing falls out.
        for y in range(HIGH + 2):
            for spot in (-1, y, i), (SIDE, y, i), (i, y, -1), (i, y, SIDE):
                blocks[spot] = "glass"
    share = r.choice((0.3, 0.5, 0.7))
    for y in range(1, HIGH + 1):
        for x in range(SIDE):
            for z in range(SIDE):
                if r.random() < share and (x, y, z) not in blocks:
                    blocks[x, y, z] = one(r, kinds if r.random() < 0.65 else others)
    for at in sorted(at for at, what in blocks.items() if what.startswith("hopper")):
        if not blocks[at].startswith("hopper"):
            continue  # Another took its place.
        # Most lead somewhere.
        to = tuple(map(sum, zip(at, STEP[blocks[at].split("=")[1][:-1]])))
        if r.random() < 0.6 and blocks.get(to, "stone") not in ("glass",) and to[1] and blocks.get(to, "stone").split("[")[0] not in SIZES:
            blocks[to] = one(r, kinds)
    for at in sorted(at for at, what in blocks.items() if what.startswith("comparator")):
        if not blocks[at].startswith("comparator"):
            continue  # Another took its place.
        behind = tuple(map(sum, zip(at, STEP[blocks[at].split("facing=")[1].split(",")[0]])))
        if r.random() < 0.6 and behind in blocks and blocks[behind] != "glass" and blocks[behind].split("[")[0] not in SIZES:
            blocks[behind] = one(r, kinds)
    for at in sorted(at for at, what in blocks.items() if "chest" in what):
        # Some are large.
        if "type" in blocks[at]:
            continue
        name, way = blocks[at].split("[facing=")
        to = tuple(map(sum, zip(at, STEP[CLOCKWISE[way.strip("]")]])))
        if r.random() < 0.5 and blocks.get(to) != "glass" and "type" not in blocks.get(to, ""):
            blocks[at], blocks[to] = ("%s[facing=%s,type=%s]" % (name, way.strip("]"), t) for t in ("left", "right"))
    for (x, y, z), what in sorted(blocks.items()):
        # What can't stand in the air.
        if what.startswith(("redstone_wire", "comparator", "repeater", "redstone_torch")) and (x, y - 1, z) not in blocks:
            blocks[x, y - 1, z] = "stone" if r.random() < 0.7 else one(r, kinds)
    for at, what in sorted(blocks.items()):
        name = what.split("[")[0]
        if name in SIZES:
            blocks[at] = what + holding(r, name, SIZES[name])
    things = []
    for (x, y, z), what in sorted(blocks.items()):
        # Never inside of a block, which pushes them out some way or other.
        if what.startswith("hopper") and (x, y + 1, z) not in blocks and r.random() < 0.5:
            name, count = item(r, True)
            things.append(([x + r.uniform(0.3, 0.7), y + r.choice((1.01, 1.5)), z + r.uniform(0.3, 0.7)], [0, 0, 0], "item", 'Item:{id:"minecraft:%s",count:%d}' % (name, count)))
    return blocks, things


def left(world):
    """Every block in the machines, what it holds, and what lies there."""
    out = collections.defaultdict(list)
    for name in os.listdir(world + "/region"):
        _, rx, rz, _ = name.split(".")
        for i, data in chunks_of(world + "/region/" + name):
            x, z = (int(rx) * 32 + i % 32) * 16, (int(rz) * 32 + i // 32) * 16
            if (x + 5, z + 5) not in SCENES:
                continue
            c, scene = read_nbt(Fields(data[:1] + data[3:])), SCENES.index((x + 5, z + 5))
            for s in c["sections"]:
                if not 0 <= s["Y"] * 16 + 16 - FLOOR < 32:
                    continue
                palette, words = [(p["Name"][10:], tuple(sorted(p.get("Properties", {}).items()))) for p in s["block_states"]["palette"]], s["block_states"].get("data")
                wide = max(4, (len(palette) - 1).bit_length())
                for n in range(4096):
                    state = palette[(words[n // (64 // wide)] >> n % (64 // wide) * wide) & (1 << wide) - 1] if words else palette[0]
                    if state[0] not in ("air", "stone", "glass"):
                        out[scene].append(((n & 15, s["Y"] * 16 + (n >> 8), n >> 4 & 15), *state))
            for b in c["block_entities"]:
                out[scene].append(((b["x"] - x, b["y"], b["z"] - z), "holds", json.dumps({k: v for k, v in b.items() if k not in ("keepPacked", "x", "y", "z", "components") and (k, v) != ("Items", [])}, sort_keys=True)))
            for e in c.get("entities", ()):
                add(out, e)
    folder = world + "/entities"
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        for _, data in chunks_of(folder + "/" + name):
            for e in read_nbt(Fields(data[:1] + data[3:]))["Entities"]:
                add(out, e)
    return {k: sorted(v, key=repr) for k, v in out.items()}


def add(out, e):
    scene = drops.scene_of(e["Pos"])
    if scene is not None and e["id"] == "minecraft:item":  # Where they jump to when they come out of something is up to chance.
        out[scene].append(((), "item", e["Item"]["id"], e["Item"]["count"]))
        out["at", scene].append((e["Item"]["id"], e["Item"]["count"], [round(c - o, 3) for c, o in zip(e["Pos"], (SCENES[scene][0] - 5, 0, SCENES[scene][1] - 5))], e["OnGround"], e["PickupDelay"]))  # For whoever looks into it.


class Watcher(Client):
    """Notes every block that changes, and which packet said so."""

    def __init__(self, port, name):
        super().__init__(port, name)
        self.stories, self.listening, self.packets = [], True, 0

    def read(self):
        super().read()
        news(self)


def news(c):
    for what, *more in c.heard:
        when = c.packets = c.packets + 1
        if what == "block":
            c.stories.append((when, more[0], more[1]))
        elif what == "blocks":
            n = int(more[0], 16)
            x, z, y = ((n >> at & (1 << wide) - 1 ^ 1 << wide - 1) - (1 << wide - 1) for at, wide in ((42, 22), (20, 22), (0, 20)))
            c.stories += [(when, (x * 16 + (b >> 8 & 15), y * 16 + (b & 15), z * 16 + (b >> 4 & 15)), b >> 12) for b in more[1]]
    c.heard = []


def story(all, scene):
    """What changed in one of them, one entry for each tick in which something did, with its number. The observers next to it tell the time."""
    ticks, now, x, z = collections.defaultdict(dict), 0, *SCENES[scene]
    packets = collections.defaultdict(list)
    for when, at, what in all:
        if (at[0] >> 4, at[2] >> 4) == (x >> 4, z >> 4):
            packets[when].append((at, what))
    for changes in packets.values():
        # All that changed in a tick comes together.
        now += any(at[0] < x - 3 for at, _ in changes)
        ticks[now].update((at, what) for at, what in changes if at[0] >= x - 3)
    return [(n, tuple(sorted(w.items()))) for n, w in ticks.items() if w]


def compare_all(plans, ends, stories):
    bad, counts = 0, collections.Counter()
    for i, (blocks, things) in enumerate(plans):
        ours, first, second = (e.get(i, []) for e in ends)
        mine, one, other = (story(s, i) for s in stories)
        counts["changes"] += sum(len(w) for _, w in one)
        x, z = SCENES[i]
        here = {(at[0] + 5, at[1] + FLOOR, at[2] + 5): w for at, w in blocks.items()}
        # These pick what they take at random, so that the vanillas may agree by luck.
        luck = any(w.startswith(("dropper", "dispenser")) for w in blocks.values())
        if first == second:
            counts["ends alike"] += 1
            if ours != first and luck:
                counts["ends differ, maybe by chance"] += 1
            elif ours != first:
                bad += 1
                counts["ends differ"] += 1
                if bad < 6:
                    print("machine %d ends otherwise:" % i)
                    for who, some, rest in ("ours", ours, first), ("vanilla", first, ours):
                        for e in some:
                            if e not in rest:
                                print("  only in %s: %s" % (who, e))
        if one == other:
            counts["stories alike"] += 1
            if mine != one and luck:
                counts["stories differ, maybe by chance"] += 1
            elif mine != one:
                bad += 1
                counts["stories differ"] += 1
                if bad < 6:
                    print("machine %d goes otherwise, %d and %d ticks:" % (i, len(mine), len(one)))
                    for who, some in ("ours", mine), ("vanilla", one):
                        print("  %s: %s" % (who, [(n, [((a[0] - x + 5, a[1], a[2] - z + 5), b) for a, b in w]) for n, w in some[:8]]))
    print("%d machines, %s" % (len(plans), dict(counts)))
    return bad


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "folder", "jar":
        args.add_argument(name)
    for name, usual in ("seed", 1), ("ticks", 300), ("port", 25660):
        args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--keep", help="a file for everything that was seen")
    args = args.parse_args()
    folder = tempfile.mkdtemp(prefix="bloodcraft-")
    try:
        plans, _, ends, stories = drops.run(args, folder, plan, left, Watcher, args.ticks)
        bad = compare_all(plans, ends, stories)
    finally:
        for s in Server.all:
            if s.process.poll() is None:
                s.process.kill()
        shutil.rmtree(folder)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
