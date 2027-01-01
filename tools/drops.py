#!/usr/bin/env python3
"""Lets the same items fall, slide, float, merge and blow up on Bloodcraft and on a real vanilla 1.21 server, and compares where they end,
what is left of them, and what someone who watches is told about that.

usage: python3 tools/drops.py ./bloodcraft VANILLA_FOLDER VANILLA_JAR [--seed N] [--seconds N] [--port N]

Vanilla builds the scenes and puts items in them, with time standing still, and saves that world. Then ours and vanilla, twice, go on
with a copy each. What the two vanillas don't agree on is up to chance, so it isn't compared.
Now and then they agree by chance, so only what differs twice with the same seed is a mistake.
VANILLA_FOLDER is a server set up as docs/ticking.md says. Its own world isn't touched, and it may be running.
"""
import argparse, collections, json, math, os, random, re, shutil, signal, struct, subprocess, sys, tempfile, time, zlib

import compare
from compare import Client, Fields, Rcon, read_nbt, wait
from bags import Near, read_item
from ping import joined
from saving import Server

SIDE, FLOOR, MIDDLE = 6, 200, 208
SCENES = [(MIDDLE + a * 16 + 5, MIDDLE + b * 16 + 5) for a in range(-3, 3) for b in range(-3, 3)]  # Each in a chunk of its own, since not all chunks start at once.
GROUND = "stone ice packed_ice blue_ice slime_block soul_sand honey_block magma_block oak_planks oak_slab smooth_stone_slab[type=top] oak_stairs[facing=west]".split()
ABOVE = "stone ice slime_block honey_block oak_slab oak_stairs[facing=east] oak_fence cobblestone_wall glass_pane red_carpet oak_trapdoor[open=true] water water water oak_pressure_plate oak_pressure_plate stone_pressure_plate heavy_weighted_pressure_plate piston[facing=up] piston[facing=east] sticky_piston[facing=north] redstone_lamp cactus tripwire ladder[facing=north] brewing_stand snow[layers=4]".split()
ABOVE = [b for b in ABOVE if b.split("[")[0] in " ".join(name for _, name, _ in compare.every_state()).split()]
HARD = "obsidian", "crying_obsidian"  # No explosion takes these.
THINGS = ["netherrack", "netherrack", "netherrack", "egg", "ender_pearl", "diamond_sword", "nether_star", "feather", "bundle"]


def plan(r):
    """Blocks by where they are, and entities as commands have them."""
    blast = r.random() < 0.25
    ground, above = (HARD, HARD + ("water",) * 2) if blast else (r.sample(GROUND, 3), r.sample(ABOVE, 5))
    blocks = {(x, 0, z): r.choice(ground) for x in range(SIDE) for z in range(SIDE)}
    if r.random() < 0.8:
        wall = "obsidian" if blast else r.choice(("glass", "stone", "ice", "slime_block", "honey_block"))
        for i in range(-1, SIDE + 1):
            for y in range(4):
                for spot in (-1, y, i), (SIDE, y, i), (i, y, -1), (i, y, SIDE):
                    blocks[spot] = wall
    share = r.choice((0.1, 0.25, 0.4))
    for y in 1, 2, 3:
        for x in range(SIDE):
            for z in range(SIDE):
                if r.random() < share / y:
                    what = blocks[x, y, z] = r.choice(above)
    for x, y, z in [spot for spot, what in blocks.items() if what == "cactus"]:  # Where it can't stand, it would break, which ours doesn't know.
        if y == 1 and 0 < x < SIDE - 1 and 0 < z < SIDE - 1:
            blocks[x, 0, z], blocks[x, -1, z] = "sand", "stone"
            for beside in (x - 1, 1, z), (x + 1, 1, z), (x, 1, z - 1), (x, 1, z + 1), (x, 2, z):
                blocks.pop(beside, None)
        else:
            blocks.pop((x, y, z), None)
    things = []
    full = lambda at: blocks.get(tuple(map(math.floor, at)), "water") != "water"
    for _ in range(r.randrange(3, 11)):
        for _ in range(20):
            at = [r.uniform(0.2, SIDE - 0.2), r.uniform(1, 5), r.uniform(0.2, SIDE - 0.2)]
            if not full(at) or r.random() < 0.02:
                break
        speed = [r.choice((0, r.uniform(-0.4, 0.4))) for _ in range(3)]
        kind = r.choice(THINGS[:3] if r.random() < 0.6 else THINGS)
        count = 1 if kind in ("diamond_sword", "bundle") else r.choice((1, 2, 5, 16)) if kind in ("egg", "ender_pearl") else r.choice((1, 3, 20, 40, 64))
        more = r.choice(("", "", "", ',components:{"minecraft:max_stack_size":30}' if kind == "netherrack" and count <= 30 else ""))
        if kind == "bundle":
            more = ',components:{"minecraft:bundle_contents":[{id:"minecraft:egg",count:3},{id:"minecraft:netherrack",count:9}]}'
        things.append((at, speed, "item", 'Item:{id:"minecraft:%s",count:%d%s},PickupDelay:%ds,Age:%ds,Health:%ds' % (
            kind, count, more, r.choice((0, 0, 10, 10, 40, 32767)), r.choice((0, 0, 0, 30, 5700, 5900, -32768)), r.choice((5, 5, 5, 1, 3)))))
    if blast:
        for _ in range(r.choice((1, 1, 2))):
            things.append(([r.uniform(0.5, SIDE - 0.5), 1.01, r.uniform(0.5, SIDE - 0.5)], [0, 0, 0], "tnt", "fuse:%ds" % r.randrange(20, 90)))
    return blocks, things


def chunks_of(path):
    """Every chunk in a region file, by its place in it."""
    data = open(path, "rb").read()
    for i in range(1024 if data else 0):
        at = int.from_bytes(data[i * 4:i * 4 + 3], "big") * 4096
        if at:
            yield i, zlib.decompress(data[at + 5:at + 4 + int.from_bytes(data[at:at + 4], "big")])


def inside(world):
    """Puts what vanilla keeps in files of its own into the chunks, where ours has it."""
    number = collections.Counter()
    folder = world + "/entities"
    for name in sorted(os.listdir(folder)):
        lists = {}
        for i, data in chunks_of(folder + "/" + name):
            at = data.index(b"\x09\0\x08Entities")
            p = Fields(data)
            p.at = at + 11
            number.update(e["id"][10:] for e in read_nbt(p, 9))
            lists[i] = b"\x09\0\x08entities" + data[at + 11:p.at]
        path = world + "/region/" + name
        head, body = bytearray(8192), bytearray()
        for i, data in chunks_of(path):
            packed = zlib.compress(data[:3] + lists.get(i, b"") + data[3:])
            packed = struct.pack(">IB", len(packed) + 1, 2) + packed
            packed += bytes(-len(packed) % 4096)
            head[i * 4:i * 4 + 4] = struct.pack(">I", (len(body) // 4096 + 2) << 8 | len(packed) // 4096)
            body += packed
        open(path, "wb").write(head + body)
    shutil.rmtree(folder)
    return number


def lying(world):
    """Every item in a saved world, and how old the oldest entity that ages is."""
    for folder, key in (world + "/entities", "Entities"), (world + "/region", "entities"):
        for name in os.listdir(folder) if os.path.isdir(folder) else ():
            for _, data in chunks_of(folder + "/" + name):
                for e in read_nbt(Fields(data[:1] + data[3:])).get(key, ()):
                    if e["id"] == "minecraft:item":
                        yield e


def left(world):
    return list(lying(world))


def scene_of(at):
    for i, (x, z) in enumerate(SCENES):  # What fell out of it isn't there yet, or gone already.
        if at[1] > FLOOR - 2 and x - 5 <= at[0] < x + 11 and z - 5 <= at[2] < z + 11:
            return i


def gist(stories):
    """What each was when it was first seen, by where that was. Where they are told it is later depends on when that chunk was loaded."""
    return {repr(s[0]): s[1:2] for s in stories}


class Watcher(Client):
    """Notes what it is told of each item, by what it was first told."""

    def __init__(self, port, name):
        super().__init__(port, name)
        self.stories, self.now = [], {}
        self.blasts = self

    def append(self, news):
        _, kind, data = news
        p = Fields(data)
        if kind == 0x01:
            number, _, what = p.varint(), p.recv(16), p.varint()
            if what == 58:
                at = struct.unpack(">ddd", p.recv(24))
                self.now[number] = story = [("appears", at, p.recv(3).hex(), p.varint(), struct.unpack(">hhh", p.recv(6)))]
                self.stories.append(story)
        elif kind == 0x42:
            for _ in range(p.varint()):
                number = p.varint()
                if number in self.now:
                    self.now.pop(number).append(("goes",))
        elif kind in (0x2E, 0x58, 0x5A, 0x70):
            number = p.varint()
            if number not in self.now:
                return
            if kind == 0x58:
                assert p.recv(1)[0] == 8 and p.varint() == 7
                what = "is", read_item(p)
            elif kind == 0x2E:
                what = ("steps",) + struct.unpack(">hhh?", p.recv(7))
            elif kind == 0x5A:
                what = "speed", struct.unpack(">hhh", p.recv(6))
            else:
                what = "jumps", struct.unpack(">ddd", p.recv(24)), p.recv(3).hex()
            self.now[number].append(what)


def same(a, b, by):
    """Whether two things are the same, except for how exact numbers in them are."""
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(c, d, by) for c, d in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], by) for k in a)
    return abs(a - b) <= (by if isinstance(a, float) else by * 8000 if by > 1e-6 else 0) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a == b


def ours_like(ours, vanilla):
    """What still moves may be a few ticks behind."""
    still = lambda e: e[5] and max(map(abs, e[8])) < 1e-4
    return len(ours) == len(vanilla) and all(same(a[:5] + a[6:7], b[:5] + b[6:7], 0) and math.dist(a[7], b[7]) < (0.006 if still(a) and still(b) else 0.3) for a, b in zip(ours, vanilla))


def run(a, folder, plan=plan, left=left, Watcher=Watcher, ticks=0):
    """With `ticks`, time stands still until everyone watches, and then goes on for exactly that long. Returns the plans, how many entities there were, and for each server what is left and what someone saw."""
    home, port = os.path.abspath(a.folder), a.port
    world, binary = folder + "/w", os.path.abspath(a.ours)
    settings = "enable-rcon=true\nrcon.port=%d\nrcon.password=here\nserver-ip=127.0.0.1\nonline-mode=false\nview-distance=6\nsimulation-distance=6\nsync-chunk-writes=false\ngamemode=spectator\nforce-gamemode=true\ndifficulty=peaceful\nlevel-name=w\nserver-port=%d\n"
    void = 'level-type=minecraft\\:flat\ngenerate-structures=false\ngenerator-settings={"layers"\\:[{"block"\\:"minecraft\\:air","height"\\:1}],"biome"\\:"minecraft\\:the_void"}\n'  # Making hills takes vanilla longer than everything else.
    homes = []
    for i, name in enumerate(("ours", "a", "b")):
        homes.append(folder + "/" + name)
        os.mkdir(homes[i])
        open(homes[i] + "/server.properties", "w").write(settings % (port + i * 2 + 1, port + i * 2) + void * (i > 0))
        if i:
            open(homes[i] + "/eula.txt", "w").write(open(home + "/eula.txt").read())
            for shared in "libraries", "versions":
                os.symlink(home + "/" + shared, homes[i] + "/" + shared)
    ours = lambda: Server([binary, "--home", homes[0], "--world", homes[0] + "/w", "--seed", "5", "--radius", "2", "--random-ticks", "0"], "listening")
    vanilla = lambda i: Server(["java", "-Xmx1G", "-jar", os.path.abspath(a.jar), "--nogui"], "RCON running", cwd=homes[i])
    ours().stop()
    v = vanilla(1)
    rcon = Rcon(port + 3, "here")
    for line in "tick freeze", "gamerule randomTickSpeed 0", "gamerule doTileDrops false", "gamerule spawnChunkRadius 0", "gamerule doMobSpawning false", "forceload add 150 150 260 260":
        rcon(line)
    for z in (-5, -3) if ticks else ():
        # Two observers that face each other do something every other tick, and these pairs take turns. So whoever watches knows how
        # much time went by, even if a server falls behind and hurries then.
        for x, zs in SCENES:
            for at, way in (-5, "east"), (-4, "west"):
                assert rcon("setblock %d %d %d observer[facing=%s]" % (x + at, FLOOR + 1, zs + z, way)).startswith("Changed")
        if z == -5:
            rcon("tick step 1")
            time.sleep(0.5)
    plans, number = [], 0
    for i, (x, z) in enumerate(SCENES):
        blocks, things = plan(random.Random("%d %d" % (a.seed, i)))
        plans.append((blocks, things))
        for (bx, by, bz), what in sorted(blocks.items(), key=lambda b: (b[0][1], b[1].startswith(("cactus", "water")), b[0])):
            said = rcon("setblock %d %d %d %s" % (x + bx, FLOOR + by, z + bz, what))
            assert said.startswith("Changed"), (what, said)
    if not ticks:
        rcon("tick unfreeze")
        time.sleep(4)  # Until water has gone everywhere, since chunks let that go on a bit before what is in the air.
        rcon("tick freeze")
    for (x, z), (_, things) in zip(SCENES, plans):
        for at, speed, kind, more in things:
            said = rcon("summon %s %r %r %r {Motion:[%r,%r,%r],%s}" % (kind, x + at[0], FLOOR + at[1], z + at[2], *map(float, speed), more))
            assert said.startswith("Summoned"), said
            number += 1
    rcon("forceload remove all")
    v.stop()
    shutil.copytree(homes[1] + "/w", homes[2] + "/w")
    shutil.copytree(homes[1] + "/w", homes[0] + "/v")
    found = inside(homes[0] + "/v")
    assert found["item"] + found["tnt"] >= number, (found, number)
    for name in os.listdir(homes[0] + "/v/region"):
        shutil.copy(homes[0] + "/v/region/" + name, homes[0] + "/w/region/" + name)
    servers = [ours(), vanilla(1), vanilla(2)]
    rcons = [Rcon(port + i * 2 + 1, "here") for i in range(3)]
    for rcon in rcons:
        rcon("gamerule doTileDrops false")  # Ours only got the blocks.
        if ticks:
            rcon("tick freeze")
    eyes = [Watcher(port + i * 2, "Eyes") for i in range(3)]
    wait(eyes, lambda: all(c.place and c.count > 20 for c in eyes))
    for c, rcon in zip(eyes, rcons):
        rcon("gamemode spectator Eyes")
        rcon("tp Eyes %d %d %d" % (MIDDLE, FLOOR + 12, MIDDLE))
    start = time.monotonic()
    end, steps = start + (ticks * 0.05 + 5 if ticks else a.seconds), ticks
    while time.monotonic() < end:
        if steps and time.monotonic() > start + 4:  # By then they have all chunks.
            steps = 0
            for rcon in rcons:
                assert "Stepping" in rcon("tick step %d" % ticks)
        compare.pump(eyes, time.monotonic() + 0.05)
        for c in eyes:
            # Vanilla only looks at what is around them when they move, even if they get nowhere.
            c.send(b"".join(c.confirm) + joined(0x1A, struct.pack(">ddd?", *c.place, False)))
            c.confirm = []
    for s, rcon in zip(servers[1:], rcons[1:]):  # Vanilla sometimes takes half a minute to stop.
        assert "Saved" in rcon("save-all flush"), s.said()[-2000:]
        s.stop(signal.SIGKILL)
    servers[0].stop()
    ends = [left(h + "/w") for h in homes]
    if a.keep:
        import pickle
        pickle.dump((plans, number, ends, [c.stories for c in eyes]), open(a.keep, "wb"))
    return plans, number, ends, [c.stories for c in eyes]


def compare_all(a, plans, number, ends, stories):
    def sort(all, where):
        out = collections.defaultdict(list)
        for one in all:
            out[scene_of(where(one))].append(one)
        return out

    def brief(e):
        item = e["Item"]
        return item["id"][10:], item["count"], json.dumps(item.get("components"), sort_keys=True), e["Health"], e["PickupDelay"], e["OnGround"], e["Age"] == -32768, tuple(e["Pos"]), (e["Motion"][0], 0.0 if e["OnGround"] else e["Motion"][1], e["Motion"][2])  # What lies still goes up and down in turns.

    bad, sure, counts = 0, 0, collections.Counter()
    ends = [{k: sorted(map(brief, v), key=lambda e: (e[:5], e[6], [round(c, 2) for c in e[7]])) for k, v in sort(all, lambda e: e["Pos"]).items()} for all in ends]
    stories = [{k: gist(v) for k, v in sort(all, lambda s: s[0][1]).items()} for all in stories]
    for i, (blocks, things) in enumerate(plans):
        ours, first, second = (e.get(i, []) for e in ends)
        counts["lie there"] += len(first)
        if same(first, second, 0.003):
            sure += 1
            if not ours_like(ours, first):
                bad += 1
                if bad < 5:
                    print("scene %d, %d things, of %s:" % (i, len(things), sorted({b.split("[")[0] for b in blocks.values()})))
                    x, z = SCENES[i]
                    for who, mine, other in ("ours", ours, first), ("vanilla", first, ours):
                        for e in mine:
                            if not any(ours_like([e], [o]) for o in other):
                                print("  only in %s: %s at %s, %s" % (who, e[:7], tuple(round(c - d, 4) for c, d in zip(e[7], (x, FLOOR, z))), tuple(round(c, 4) for c in e[8])))
        ours, first = (s.get(i, {}) for s in stories[:2])
        for spot in ours.keys() & first.keys():
            counts["stories"] += 1
            if ours[spot] != first[spot]:
                counts["told otherwise"] += 1
                print("  told %s and %s of %s" % (ours[spot], first[spot], spot))
    print("%d things in %d scenes. What is left is certain in %d of them, and differs in %d. %s" % (number, len(plans), sure, bad, dict(counts)))
    return bad + counts["told otherwise"]


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "folder", "jar":
        args.add_argument(name)
    for name, usual in ("seed", 1), ("seconds", 10), ("port", 25660):
        args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--keep", help="a file for everything that was seen")
    args = args.parse_args()
    folder = tempfile.mkdtemp(prefix="bloodcraft-")
    try:
        bad = compare_all(args, *run(args, folder))
    finally:
        for s in Server.all:
            if s.process.poll() is None:
                s.process.kill()
        shutil.rmtree(folder)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
