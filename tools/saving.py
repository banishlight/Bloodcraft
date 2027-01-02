#!/usr/bin/env python3
"""Checks that worlds are saved: across a restart, after being killed, and in the eyes of a real vanilla 1.21 server.

usage: python3 tools/saving.py ./bloodcraft [VANILLA_FOLDER VANILLA_JAR]

Builds nearly every block we can place, writes on every sign, restarts, and looks again. Then it stops while sand is falling, and looks where
that lands, and while pistons move things. With vanilla, that then opens the same world and
must see the same blocks and player, and let the same sand land. It adds hundreds of blocks of every kind, and ours must
see those, and go on with the water, sand and pistons that it left half way.

VANILLA_FOLDER is a server set up as docs/ticking.md says. It must not be running. Its own world isn't touched.
"""
import json, math, os, random, re, shutil, signal, struct, subprocess, sys, tempfile, time, zlib

import compare
from compare import CALLED, FALL, HOLD, ITEMS, KINDS, PLANTS, PLATES, Client, Rcon, every_state, look_around, spot, wait
from ping import joined, varint

PORT = 25651
TABLES = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/names.blood")).read()
BLOCKS = re.findall(r'^    \((\d+), \d+, "(\w+)", "([^"]*)"\),', TABLES, re.M)


class Server:
    all = []

    def __init__(self, command, ready, **more):
        Server.all.append(self)
        self.log = tempfile.TemporaryFile("w+")
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=self.log, stderr=subprocess.STDOUT, **more)
        end = time.monotonic() + 60
        while ready not in self.said():
            assert self.process.poll() is None and time.monotonic() < end, self.said()
            time.sleep(0.05)
        time.sleep(0.2)

    def said(self):
        self.log.seek(0)
        return self.log.read()

    def stop(self, how=signal.SIGTERM):
        self.process.send_signal(how)
        return self.process.wait(60)


def ours(binary, world, *more):
    return Server([binary, "--home", os.path.dirname(os.path.abspath(world)), "--world", world, "--port", str(PORT), "--view", "6", "--radius", "4", "--random-ticks", "0", "--online", "no", *([] if "--mode" in more else ["--mode", "creative"]), *more], "listening")


def spread(state):
    """How many different blocks there are."""
    return len({b for column in state.values() for b in column})


def build(c, chunks):
    """Places every item next to the one before, going back and forth in four layers of one section.
    Full blocks go first, since digging among fences would change more than one block, and carpets last, since they need something below."""
    x, y, z = c.place
    top = max(i for i, b in enumerate(chunks[0, 0][1 << 4 | 1::256]) if b) - 64
    level = (top // 16 + 1) * 16
    number = 0

    def place(item, on, face):
        nonlocal number
        number += 1
        c.send(joined(0x32, struct.pack(">h", 36) + varint(1) + varint(item) + b"\0\0"))
        c.send(joined(0x38, varint(0) + spot(*on) + varint(face) + struct.pack(">fff?", 0.5, 0.5, 0.5, False) + varint(number)))

    def write(cell):
        """Writes on a sign just placed, and then colors, lights or waxes it."""
        lines = ["No. %d" % number, "\u00e9 \"q\" \\", "\U0001F600", ""]
        c.send(joined(0x35, spot(*cell) + b"\1" + b"".join(varint(len(s.encode())) + s.encode() for s in lines)))
        for tool in ((944 + number % 16,), (942,), (944 + number % 16, 942, 1221), ())[number % 4]:
            place(tool, cell, 1)

    def go(*to):
        c.send(joined(0x1A, struct.pack(">ddd?", *to, False)))
        compare.pump([c], time.monotonic() + 0.012)

    while c.confirm:
        c.send(c.confirm.pop())
    c.send(joined(0x23, b"\2") + joined(0x2F, b"\0\0"))
    while y < level + 7:
        y += 1
        go(x, y, z)
    for low in range(top, level - 1):
        go(3.5, max(low + 3.5, y - 4), 3.5)
        place(1, (1, low, 1), 1)
    held = [i for i in ITEMS if i in PLANTS or i in CORAL or i not in KINDS["Hanging"] and any(i in KINDS[k] for k in HOLD + ("Rail",))]
    held.sort(key=lambda i: i not in KINDS["Cube"])  # Those at the start don't mind each other.
    order = sorted((i for i in ITEMS if i not in FALL and i not in held and i not in KINDS["Hanging"] and i not in CLICKED), key=lambda i: not any(i in KINDS[k] for k in ("Cube", "Pillar", "Facing")))
    cells = []
    for layer in range(5):
        rows = [(a if b % 2 else 13 - a, b) for b in range(1, 13) for a in range(1, 13)]
        cells += [(a, level + layer, b) for a, b in (rows if layer % 2 else reversed(rows))]
    if cells[0][0] != 1 or cells[0][2] != 1:
        cells = [(a, y, 13 - b) for a, y, b in cells]
    last = 1, level - 1, 1
    faces = {(0, 1, 0): 1, (0, 0, -1): 2, (0, 0, 1): 3, (-1, 0, 0): 4, (1, 0, 0): 5}
    # Four layers of what stands by itself, and then ground for the rest to stand on.
    assert len(order) <= 576 and len(held) <= 144, (len(order), len(held))
    order += [1] * (576 - len(order)) + [ground(i) for i in held] + [1] * (144 - len(held))
    for item, cell in zip(order, cells):
        step = tuple(a - b for a, b in zip(cell, last))
        go(cell[0] + 0.5, max(level + 5.2, cell[1] + 2.2), cell[2] + 0.5)
        place(item, last, faces[step])
        last = cell
    for cell in cells[:575:-8]:  # Back to where they begin, not too fast.
        go(cell[0] + 0.5, cell[1] + 3.2, cell[2] + 0.5)
    for item, cell in zip(held, cells[576:]):
        go(cell[0] + 0.5, cell[1] + 3.2, cell[2] + 0.5)
        place(item, cell, 1)
        if item in KINDS["Sign"]:
            write((cell[0], cell[1] + 1, cell[2]))
    # Hanging signs hold on to the outside of the lowest layer, which is all full blocks.
    x, y, z = cell[0] + 0.5, level + 8.2, cell[2] + 0.5
    go(x, y, z)
    for to in (6.5, y, 6.5), (6.5, y, -2.5), (6.5, level + 1.2, -2.5):
        for i in range(1, 4):
            go(*(a + (b - a) * i / 3 for a, b in zip((x, y, z), to)))
        x, y, z = to
    for a, item in enumerate(KINDS["Hanging"], 1):
        go(6.5 + (a - 6) / 2, y, z)
        place(item, (a, level, 1), 2)
        write((a, level, 0))
    go(x, y, z)
    for to in (x, level + 8.2, z), (x, level + 8.2, 6.5), (c.place[0], level + 8.25, c.place[2]):
        for i in range(1, 4):
            go(*(a + (b - a) * i / 3 for a, b in zip((x, y, z), to)))
        x, y, z = to
    go(*yard(c, chunks, level, place, go))
    # What is left behind: something in each part of the inventory.
    for slot, item, count in (36, 27, 5), (44, 1, 3), (9, 8, 64), (5, 1, 1), (45, 35, 2):
        c.send(joined(0x32, struct.pack(">h", slot) + varint(count) + varint(item) + b"\0\0"))
    c.send(joined(0x2F, b"\0\3"))
    go(*c.place[:1], level + 8.25, c.place[2])
    compare.pump([c], time.monotonic() + 0.3)
    assert not c.gone, c.heard
    return c.place[0], level + 8.25, c.place[2]


SWORD = KINDS["Gentle"][0]  # Clicking with it does nothing else.
STATES = {name: (first, first + math.prod(len(v) for _, v in has)) for first, name, has in every_state()}
STATES["redstone"] = STATES["redstone_wire"]
STORES = KINDS["Chest"] + KINDS["Ender"] + KINDS["Hopper"] + KINDS["Shulker"] + [CALLED[n] for n in ("dispenser", "dropper", "barrel", "furnace", "blast_furnace", "smoker")]
HEATED = "furnace", "blast_furnace", "smoker"
CLICKED = [i for kind in ("Bed", "Door", "Trapdoor", "Gate", "Switch") for i in KINDS[kind]] + PLATES + KINDS["Dust"] + KINDS["Diode"] * 3 + KINDS["Note"] + STORES + [CALLED["cake"], CALLED["daylight_detector"], CALLED["cake"]]  # Or what has to lie on the ground.


def yard(c, chunks, level, place, go):
    """Puts what players can click on next to the rest, on a floor of its own, since clicking on it wouldn't place anything. Some of it is
    left open or switched on, and one bed is used."""
    top = max(i for i, b in enumerate(chunks[1, 0][1 << 4 | 1::256]) if b) - 64
    home = c.place[0], level + 8.2, c.place[2]
    level = max(level, max(i for i, b in enumerate(chunks[1, 0]) if b) // 256 - 64 + 2)  # Above any hill there.
    way = [(home[0] + (17.5 - home[0]) * i / 4, home[1], home[2] + (1.5 - home[2]) * i / 4) for i in range(5)]
    for to in way:
        go(*to)
    down = list(range(math.ceil(level + 8.2 - top - 3) // 4 + 1))
    for i in down:
        go(17.5, level + 8.2 - i * 4, 1.5)
    for low in range(top, level - 1):
        go(17.5, low + 3.5, 1.5)
        place(1, (17, low, 1), 1)
    last = 17, level - 1, 1
    for b in range(1, 15):
        for a in range(17, 29) if b % 2 else range(28, 16, -1):
            go(a + 0.5, level + 3.2, b + 0.5)
            if (a, b) != (17, 1):
                place(1, last, 5 if a > last[0] else 4 if a < last[0] else 3)
            last = a, level - 1, b
    spots = [(a, b) for b in (1, 3) for a in range(17, 29)][:len(KINDS["Bed"])]  # Their heads are to the south.
    spots += [(a, b) for b in range(5, 15) for a in range(17, 29)]
    assert len(CLICKED) <= len(spots), (len(CLICKED), len(spots))
    at = 17.5, 14.5
    for i, (item, (a, b)) in enumerate(zip(CLICKED, spots)):
        while abs(at[0] - a - 0.5) + abs(at[1] - b - 0.5) > 8:
            at = tuple(p + max(-4, min(4, q + 0.5 - p)) for p, q in zip(at, (a, b)))
            go(at[0], level + 3.2, at[1])
        at = a + 0.5, b + 0.5
        go(at[0], level + 3.2, at[1])
        place(item, (a, level - 1, b), 1)
        if item in KINDS["Bed"][:1] or i % 3 == 0 and item not in STORES + KINDS["Bed"] + KINDS["Switch"][1:] + CLICKED[-1:]:
            if item in KINDS["Bed"]:
                go(at[0], level + 1.8, at[1])
            place(SWORD, (a, level, b), 1)
    while abs(at[0] - 17.5) + abs(at[1] - 1.5) > 0.1:
        at = tuple(p + max(-4, min(4, q - p)) for p, q in zip(at, (17.5, 1.5)))
        go(at[0], level + 3.2, at[1])
    go(17.5, level + 8.2, 1.5)
    for to in reversed(way):
        go(*to)
    return home


CORAL = [i for name, i in CALLED.items() if re.search("coral(_fan)?$", name)]


def ground(item):
    """What an item can stand on."""
    name = next(n for n, i in CALLED.items() if i == item)
    for word, on in ("mushroom", "mycelium"), ("fungus|roots|sprouts", "crimson_nylium"), ("dripleaf", "clay"):
        if re.search(word, name):
            return CALLED[on]
    return CALLED["dirt"]


BOXES = -13, -5, 5, 20  # Where they are, from west to east. Further from the spawn point, nothing happens while nobody is there.


def drop(level):
    """Puts sand all around the second layer. Some of it is falling when this ends, and some is only about to."""
    c = Client(PORT, "Dropper")
    wait([c], lambda: c.place and c.count >= 25)
    x, y, z = c.place
    c.send(b"".join(c.confirm) + joined(0x23, b"\2") + joined(0x2F, b"\0\0") + joined(0x32, struct.pack(">h", 36) + varint(1) + varint(57) + b"\0\0"))
    while y < level + 6:
        y += 1
        c.send(joined(0x1A, struct.pack(">ddd?", x, y, z, False)))
        compare.pump([c], time.monotonic() + 0.012)
    edge = [(1, b, 4) for b in range(1, 13)] + [(a, 12, 3) for a in range(1, 13)] + [(12, b, 5) for b in range(12, 0, -1)] + [(a, 1, 2) for a in range(12, 0, -1)]
    for n, (a, b, face) in enumerate(edge):
        c.send(joined(0x1A, struct.pack(">ddd?", a + 0.5, y, b + 0.5, False)))
        c.send(joined(0x38, varint(0) + spot(a, level + 1, b) + varint(face) + struct.pack(">fff?", 0.5, 0.5, 0.5, False) + varint(n + 1)))
        compare.pump([c], time.monotonic() + 0.012)
    return len(edge)


def machines(rcon, y):
    """Two rows of pistons with something to push or pull. Those in the second one are out."""
    for z, kinds, power in (-20, ("piston", "sticky_piston"), "air"), (12, ("sticky_piston",), "redstone_block"):
        for i in range(15):
            x, way = i * 4 - 28, ("south", "up", "down", "east", "west")[i % 5]
            a, b, c = {"south": (0, 0, 1), "up": (0, 1, 0), "down": (0, -1, 0), "east": (1, 0, 0), "west": (-1, 0, 0)}[way]
            rcon("setblock %d %d %d %s[facing=%s]" % (x, y, z, kinds[i % len(kinds)], way))
            rcon("setblock %d %d %d %s" % (x + a, y + b, z + c, ("stone", "slime_block", "oak_stairs[facing=east]", "honey_block", "oak_slab[type=top]", "glass", "observer[facing=up]")[i % 7]))
        rcon("fill -30 %d %d 30 %d %d %s" % (y, z - 1, y, z - 1, power))


def start(rcon, y):
    """Sends the first row of pistons out, and the second in."""
    for z, power in (-21, "redstone_block"), (11, "air"):
        rcon("fill -30 %d %d 30 %d %d %s" % (y, z, y, z, power))


def boxes(rcon, y):
    """TNT in obsidian, which holds, and next to wool, which never does. So for once it's certain what is left."""
    for x in BOXES:
        rcon("fill %d %d 3 %d %d 5 obsidian" % (x - 1, y - 1, x + 3, y + 1))
        for a, what in enumerate(("air", "tnt", "white_wool")):
            rcon("setblock %d %d 4 %s" % (x + a, y, what))


def light(rcon, y):
    for x in BOXES:
        rcon("setblock %d %d 4 redstone_block" % (x, y))


def empty(chunks, y):
    return not any(chunks[x + a >> 4, 0][(y + 64) * 256 + 4 * 16 + (x + a & 15)] for x in BOXES for a in range(3))


def below(chunks, y):
    return {at: column[:(y + 64) * 256] for at, column in chunks.items()}


def unfinished(world):
    """How many blocks are in the air in a saved world, how many places wait for something to happen, how many blocks are on the move, and how much
    TNT is lit."""
    falling = waiting = moving = lit = 0
    for name in os.listdir(world + "/region"):
        data = open(world + "/region/" + name, "rb").read()
        for i in range(1024):
            at = int.from_bytes(data[i * 4:i * 4 + 3], "big") * 4096
            if at:
                chunk = zlib.decompress(data[at + 5:at + 4 + int.from_bytes(data[at:at + 4], "big")])
                falling += chunk.count(b"minecraft:falling_block")
                lit += chunk.count(b"\x02\0\x04fuse")
                moving += chunk.count(b"\x08\0\x02id\0\x10minecraft:piston")
                for kind in b"block_ticks", b"fluid_ticks":
                    waiting += int.from_bytes(chunk[(n := chunk.index(kind) + 12):n + 4], "big")
    return falling, waiting, moving, lit


def examples(a, b):
    """What differs most, for when it shouldn't: the chunk, each block's number in both, how many, and how high."""
    kinds = {}
    for at in a:
        for i, (m, n) in enumerate(zip(a[at], b[at])):
            if m != n:
                kinds.setdefault((at, m, n), []).append(i // 256 - 64)
    return [(*k, len(v), min(v), max(v)) for k, v in sorted(kinds.items(), key=lambda k: -len(k[1]))[:12]]


def differ(a, b):
    assert len(a) == len(b) == 25, (len(a), len(b))
    sun = range(*STATES["daylight_detector"])  # Time goes on.
    return sum(m != n and not (m in sun and n in sun) for at in a for m, n in zip(a[at], b[at]))


def same_signs(a, b, least=0):
    """Fails unless both say the same on all signs, and there are enough of them."""
    odd = [(at, a.signs.get(at), b.signs.get(at)) for at in a.signs.keys() | b.signs.keys() if a.signs.get(at) != b.signs.get(at)]
    assert not odd and len(a.signs) >= least, (len(a.signs), len(odd), odd[:2])


def belongings():
    """What a player has in each slot, and what they see lying around."""
    from bags import Player  # Which needs most of compare.py, too.
    c = Player(PORT, "Owner")
    wait([c], lambda: c.place and c.slots)
    for _ in range(12):
        c.send(b"".join(c.confirm) + joined(0x1A, struct.pack(">ddd?", *c.place, False)))
        c.confirm = []
        compare.pump([c], time.monotonic() + 0.1)
    assert not c.gone, c.heard
    c.s.close()
    time.sleep(0.3)
    return {slot: it for slot, it in c.slots.items() if it}, sorted(repr(it) for _, _, it in c.things.values())


def well(world):
    """How a saved player is."""
    (name,) = [n for n in os.listdir(world + "/playerdata") if n.endswith(".dat")]
    data = zlib.decompress(open(world + "/playerdata/" + name, "rb").read(), 31)
    all = compare.read_nbt(compare.Fields(data[:1] + data[3:]))
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in all.items() if k in ("Health", "AbsorptionAmount", "Air", "foodLevel", "foodSaturationLevel", "foodExhaustionLevel", "XpLevel", "XpP", "XpTotal", "Score")}


def stored(world):
    """What is in each chest and the like in a saved world."""
    from drops import chunks_of
    found = {}
    for name in os.listdir(world + "/region"):
        for _, data in chunks_of(world + "/region/" + name):
            for b in compare.read_nbt(compare.Fields(data[:1] + data[3:]))["block_entities"]:
                if "Items" in b or "CustomName" in b or "lock" in b or b["id"] == "minecraft:hopper":
                    found[b["x"], b["y"], b["z"]] = {k: sorted(v, key=lambda i: i["Slot"]) if k == "Items" else v for k, v in b.items() if k not in ("keepPacked", "x", "y", "z") and v not in ([], {})}
    return found


COWS = ["CustomName:'{\"text\":\"Bess\",\"color\":\"red\"}',CustomNameVisible:1b,Health:4.5f", "Age:-20000,ForcedAge:3,PersistenceRequired:1b", "Silent:1b,LeftHanded:1b,Rotation:[45.5f,-20f]", "Invulnerable:1b,NoGravity:1b",
        'attributes:[{id:"minecraft:generic.follow_range",base:16d,modifiers:[{id:"minecraft:random_spawn_bonus",amount:0.0625d,operation:"add_multiplied_base"}]}],Age:5000']
ZOMBIES = ['IsBaby:1b,CanPickUpLoot:1b,PersistenceRequired:1b,HandItems:[{id:"iron_sword",count:1,components:{damage:7,enchantments:{levels:{sharpness:2}}}},{id:"shield",count:1}],HandDropChances:[2f,0.5f]',
           'CanBreakDoors:1b,PersistenceRequired:1b,Health:17.5f,ArmorItems:[{id:"leather_boots",count:1},{},{id:"diamond_chestplate",count:1,components:{custom_name:\'"Shiny"\'}},{id:"carved_pumpkin",count:1}],ArmorDropChances:[0.085f,0.085f,2f,0f]',
           'CustomName:\'"Ned"\',LeftHanded:1b,DrownedConversionTime:250,attributes:[{id:"minecraft:generic.max_health",base:20d,modifiers:[{id:"minecraft:leader_zombie_bonus",amount:1.5d,operation:"add_multiplied_total"}]},'
           '{id:"minecraft:zombie.spawn_reinforcements",base:0.05d,modifiers:[{id:"minecraft:leader_zombie_bonus",amount:0.6d,operation:"add_value"}]}]']
USUAL = dict(HandItems=[{}, {}], ArmorItems=[{}] * 4, HandDropChances=[struct.unpack(">f", struct.pack(">f", 0.085))[0]] * 2, ArmorDropChances=[struct.unpack(">f", struct.pack(">f", 0.085))[0]] * 4)
HERD = [("cow", more) for more in COWS] + [("zombie", more) for more in ZOMBIES]


def herd(world):
    """The cows and zombies in a saved world, which vanilla keeps in files of their own."""
    from drops import chunks_of
    found = {}
    for where, what in ("region", "entities"), ("entities", "Entities"):
        for name in os.listdir(world + "/" + where) if os.path.isdir(world + "/" + where) else ():
            for _, data in chunks_of(world + "/" + where + "/" + name):
                for e in compare.read_nbt(compare.Fields(data[:1] + data[3:])).get(what, ()):
                    if e["id"] in ("minecraft:cow", "minecraft:zombie") and e.get("NoAI"):  # Others came by themselves.
                        found[tuple(e["UUID"])] = e
    return found


def same_herd(a, b):
    """Nobody forgot anything about them that doesn't change by itself."""
    assert len(a) == len(b) == len(HERD) and a.keys() == b.keys(), (len(a), len(b))
    for id in a:
        for k in "Pos", "Rotation", "Motion", "Health", "CustomName", "CustomNameVisible", "PersistenceRequired", "Silent", "LeftHanded", "Invulnerable", "NoGravity", "NoAI", "ForcedAge", "OnGround", "IsBaby", "CanBreakDoors", "CanPickUpLoot", "InWaterTime", "DrownedConversionTime", "HandItems", "ArmorItems", "HandDropChances", "ArmorDropChances":
            # Java writes a name its own way.
            v, w = (json.loads(x[id][k]) if k == "CustomName" and k in x[id] else x[id].get(k) for x in (a, b))
            # Ours leaves out what is as usual.
            v, w = (USUAL.get(k) if x is None else x for x in (v, w))
            assert v == w, (k, a[id].get(k), b[id].get(k))
        assert "Age" not in a[id] or abs(a[id]["Age"] - b[id]["Age"]) < 3000 and (a[id]["Age"] > 0) == (b[id]["Age"] > 0), (a[id]["Age"], b[id]["Age"])
        bonus = [sorted((m["id"], m["amount"]) for t in x[id]["attributes"] for m in t.get("modifiers", ()) if m["amount"]) for x in (a, b)]
        assert bonus[0] == bonus[1], bonus


def fill_up(rcon):
    """Puts up one of each kind, with something of every sort in it."""
    from bags import GIFTS
    gifts = [re.fullmatch(r"(\w+)(\[.*\])?( \d+)?", g) for g in GIFTS]
    for i, item in enumerate(STORES):
        name = next(n for n, k in CALLED.items() if k == item)
        size = 5 if name == "hopper" else 9 if name in ("dropper", "dispenser") else 0 if name == "ender_chest" else 3 if name in HEATED else 27
        items = []
        for slot in range(0 if name in HEATED else i % 3, size, 2):  # No fuel, so that it stays as it is.
            what, data, count = gifts[(i * 7 + slot) % len(gifts)].groups()
            if not data and int(count or 1) < 65 and not ("shulker" in what and "shulker" in name):
                items.append('{Slot:%db,id:"minecraft:%s",count:%d}' % (slot, what, int(count or 1)))
            elif data and "damage=3" in data:
                items.append('{Slot:%db,id:"minecraft:%s",count:1,components:{"minecraft:damage":3,"minecraft:custom_name":\'"x"\'}}' % (slot, what))
        more = ["Items:[%s]" % ",".join(items)] * (size > 0) + ["CustomName:'\"Mine\"'"] * (i % 4 == 0) + ['lock:"key"'] * (i % 5 == 1 and size > 0) + ["TransferCooldown:6"] * (name == "hopper") + ['CookTimeTotal:200s,RecipesUsed:{"minecraft:stone":3,"minecraft:charcoal":1}'] * (name in HEATED)
        said = rcon("setblock %d 150 %d %s{%s}" % (i % 7 - 3, i // 7 * 2 - 3, name, ",".join(more)))
        assert said.startswith("Changed"), (name, said)
    rcon("setblock %d 149 %d redstone_block" % (STORES.index(CALLED["hopper"]) % 7 - 3, STORES.index(CALLED["hopper"]) // 7 * 2 - 3))  # So that it gives nothing away.


def things(binary, folder, vanilla):
    """Items of many kinds, carried and on the ground, here, after a restart, and in vanilla, and back."""
    from bags import GIFTS
    world = os.path.join(folder, "things")
    s = ours(binary, world, "--mode", "adventure")
    rcon = Rcon(PORT + 2, "here")
    c = Client(PORT, "Owner")
    wait([c], lambda: c.place and c.count >= 25)
    for line in ["give Owner " + what for what in GIFTS] + ["give Owner netherrack 2300", "give Owner elytra 9"]:  # Too much, so that some is left over.
        said = rcon(line)
        assert said.startswith("Gave"), said
    c.send(b"".join(c.confirm) + joined(0x24, varint(3) + bytes(8) + b"\0" + varint(0)))  # And something thrown.
    fill_up(rcon)
    for i, (kind, more) in enumerate(HERD):  # On something, above everything else, and out of the sun.
        rcon("setblock %d 160 9 stone" % (i * 3 - 6))
        rcon("setblock %d 164 9 stone" % (i * 3 - 6))
        said = rcon("summon %s %d 161 9 {NoAI:1b,OnGround:1b,%s}" % (kind, i * 3 - 6, more))
        assert said.startswith("Summoned"), said
    compare.pump([c], time.monotonic() + 0.5)
    c.s.close()
    rcon("gamerule doDaylightCycle false")
    rcon("gamerule naturalRegeneration false")
    time.sleep(0.3)
    first = belongings()
    c = Client(PORT, "Owner")
    wait([c], lambda: c.place)
    compare.pump([c], time.monotonic() + 3.2)  # Nobody is hurt in their first 60 ticks.
    for line in "damage Owner 7.5 cactus", "xp add Owner 345", "xp add Owner 2 levels":
        said = rcon(line)
        assert said.startswith(("Applied", "Gave")), said
    compare.pump([c], time.monotonic() + 0.2)
    c.s.close()
    time.sleep(0.3)
    assert len(first[0]) >= 36 and len(first[1]) >= 8, (len(first[0]), len(first[1]))
    s.stop()
    full, fine, cows = stored(world), well(world), herd(world)
    assert fine["Health"] < 20 and fine["foodExhaustionLevel"] > 0 and fine["XpLevel"] > 10 and len(fine) == 10, fine
    assert len(full) >= len(STORES) - 1 and sum(len(b.get("Items", ())) for b in full.values()) > 100, full
    s = ours(binary, world, "--mode", "adventure")
    again = belongings()
    Rcon(PORT + 2, "here")("setblock 0 152 0 stone")  # So that the chunk is saved again.
    s.stop()
    assert stored(world) == full, ("chests changed in a restart", [(b, stored(world).get(at)) for at, b in full.items() if stored(world).get(at) != b])
    assert well(world) == fine, ("their health changed in a restart", fine, well(world))
    same_herd(cows, herd(world))
    assert again == first, ("items changed in a restart", [i for i in first[0] if again[0].get(i) != first[0][i]], len(first[1]), len(again[1]))
    print("ok: %d slots, %d items on the ground, %d chests and the like and %d cows and zombies are the same after a restart" % (len(first[0]), len(first[1]), len(full), len(cows)))
    if not vanilla:
        return
    home, jar = vanilla
    level_file = open(world + "/level.dat", "rb").read()
    # In peaceful the zombies would be gone, and it goes by the file when it starts.
    easy = folder + "/easy"
    os.mkdir(easy)
    for name in "eula.txt", "libraries", "versions":
        if os.path.exists(home + "/" + name):
            os.symlink(os.path.abspath(home + "/" + name), easy + "/" + name)
    with open(easy + "/server.properties", "w") as f:
        f.write(re.sub(r"(?m)^difficulty=.*$", "difficulty=easy", open(home + "/server.properties").read()))
    v = Server(["java", "-Xmx1G", "-jar", os.path.abspath(jar), "--nogui", "--universe", folder, "--world", "things", "--port", str(PORT)], "RCON running", cwd=easy)
    try:
        there = belongings()
        assert there == first, ("vanilla reads other items", [(i, first[0][i], there[0].get(i)) for i in first[0] if there[0].get(i) != first[0][i]], first[1], there[1])
        said = dict(line.strip().split("=", 1) for line in open(home + "/server.properties") if "=" in line and line[0] != "#")
        rcon = Rcon(int(said["rcon.port"]), said["rcon.password"])
        rcon("forceload add -4 -4 4 4")
        rcon("tick freeze")  # Or hoppers go on while we look.
        assert well(world) == fine, ("vanilla reads their health otherwise", fine, well(world))
        c = Client(PORT, "Owner")
        wait([c], lambda: c.place)
        compare.pump([c], time.monotonic() + 3.2)
        for line in "damage Owner 2.25 out_of_world", "xp add Owner 77":
            said = rcon(line)
            assert said.startswith(("Applied", "Gave")), said
        compare.pump([c], time.monotonic() + 0.2)
        c.s.close()
        time.sleep(0.3)
        for (x, y, z), b in full.items():
            if b["id"] != "minecraft:ender_chest":  # Vanilla saves only what changes.
                said = rcon("item replace block %d %d %d container.0 with stone 3" % (x, y, z))
                assert said.startswith("Replaced"), said
                b["Items"] = [{"Slot": 0, "id": "minecraft:stone", "count": 3}] + [i for i in b.get("Items", ()) if i["Slot"]]
        rcon("save-all flush")
    finally:
        v.stop()
    same_herd(cows, herd(world) if os.path.isdir(world + "/entities") else {})
    shutil.rmtree(world + "/entities")
    changed = stored(world)
    worse = well(world)
    assert worse["Health"] == fine["Health"] - 2.25 and worse["XpTotal"] == fine["XpTotal"] + 77, (fine, worse)
    assert changed == full, ("vanilla reads chests otherwise", [(b, changed.get(at)) for at, b in full.items() if changed.get(at) != b][:3], [(at, b) for at, b in changed.items() if at not in full][:3])
    open(world + "/level.dat", "wb").write(level_file)
    s = ours(binary, world, "--mode", "adventure")
    back = belongings()[0]
    Rcon(PORT + 2, "here")("setblock 0 153 0 stone")
    s.stop()
    assert stored(world) == full, ("vanilla's chests read wrong", [(b, stored(world).get(at)) for at, b in full.items() if stored(world).get(at) != b][:3])
    assert well(world) == worse, ("vanilla's health read wrong", worse, well(world))
    assert back == first[0], ("vanilla's items read wrong", [(i, first[0][i], back.get(i)) for i in first[0] if back.get(i) != first[0][i]])
    print("ok: vanilla sees the same slots, items, chests, cows, zombies, health and experience, and we read the ones that it saved")


def main():
    binary = os.path.abspath(sys.argv[1])
    folder = tempfile.mkdtemp(prefix="bloodcraft-")
    world = os.path.join(folder, "w")
    try:
        run(binary, folder, world)
        things(binary, folder, sys.argv[2:4])
    finally:
        for s in Server.all:
            if s.process.poll() is None:
                s.stop(signal.SIGKILL)
        shutil.rmtree(folder)


def run(binary, folder, world):
    s = ours(binary, world, "--seed", "7")
    before, _ = look_around(PORT)
    c = Client(PORT, "Keeper")
    wait([c], lambda: c.place and c.count >= 25)
    left = build(c, before)
    built, _ = look_around(PORT)
    changed = differ(before, built)
    assert changed > 500 and spread(built) > 500, "only %d blocks were placed, of %d kinds" % (changed, spread(built))
    written = sum("No. " in what for _, what in built.signs.values())
    assert written == len(KINDS["Sign"] + KINDS["Hanging"]) and sum('"is_waxed": 1' in what for _, what in built.signs.values()) > 2, (written, len(built.signs))
    there = {b for column in built.values() for b in column}
    missing = [name for name, i in CALLED.items() if i in CLICKED and not there & set(range(*STATES[name]))]
    assert not missing and sum(kind == 24 for kind, _ in built.signs.values()) == 2 * len(KINDS["Bed"]), missing
    second = subprocess.run([binary, "--home", os.path.dirname(os.path.abspath(world)), "--world", world, "--port", str(PORT + 1)], capture_output=True, text=True, timeout=10)
    assert second.returncode == 1 and "another server" in second.stderr, second
    assert s.stop(signal.SIGINT) == 0, s.said()
    wait([c], lambda: c.gone)
    assert c.heard[-1] == ("kick", "multiplayer.disconnect.server_shutdown"), c.heard[-1]
    print("ok: %d blocks of %d kinds placed, and everyone was told that the server stops" % (changed, spread(built)))

    s = ours(binary, world)  # It knows its own seed.
    again, _ = look_around(PORT)
    assert differ(again, built) == 0, "%d blocks changed in a restart" % differ(again, built)
    same_signs(again, built)
    c = Client(PORT, "Keeper")
    wait([c], lambda: c.place)
    assert c.place == left, (c.place, left)
    print("ok: blocks, signs and players are the same after a restart")
    x, y, z = left
    level = int(y - 8.25)
    c.send(b"".join(c.confirm))
    for a in range(1, 4):  # Within reach of the corner.
        c.send(joined(0x24, varint(0) + spot(a, level + 5, 1) + b"\1" + varint(a)))
    compare.pump([c], time.monotonic() + 0.3)
    edited, _ = look_around(PORT)
    assert differ(edited, built) == 3, (differ(edited, built), c.heard[-5:])
    compare.pump([c], time.monotonic() + 11)  # Changes are saved within ten seconds.
    s.stop(signal.SIGKILL)
    s = ours(binary, world)
    again, _ = look_around(PORT)
    assert differ(again, edited) == 0, "%d blocks lost by being killed" % differ(again, edited)
    same_signs(again, edited)
    assert s.stop() == 0
    print("ok: being killed loses nothing older than ten seconds")

    settings = os.path.join(folder, "server.properties")
    text = re.sub("(?m)^(enable-rcon|rcon.port|rcon.password)=.*\n", "", open(settings).read())
    open(settings, "w").write(text + "enable-rcon=true\nrcon.port=%d\nrcon.password=here\n" % (PORT + 2))
    s = ours(binary, world)
    rcon = Rcon(PORT + 2, "here")
    machines(rcon, 285)
    boxes(rcon, 292)
    c = Client(PORT, "Keeper")  # Things only happen near someone.
    wait([c], lambda: c.place and c.count >= 25)
    compare.pump([c], time.monotonic() + 1)
    steady, _ = look_around(PORT)
    count = drop(level)
    light(rcon, 292)
    start(rcon, 285)
    time.sleep(0.06)  # They act at the end of the tick and take two more.
    assert s.stop() == 0, s.said()
    falling, waiting, moving, lit = unfinished(world)
    assert falling > 5 and waiting > 0 and moving > 20 and lit == len(BOXES), (falling, waiting, moving, lit)
    copy = os.path.join(folder, "copy")
    shutil.copytree(world, copy)
    s = ours(binary, copy)
    look_around(PORT)
    time.sleep(5)
    landed, _ = look_around(PORT)
    assert s.stop() == 0
    assert differ(below(landed, 280), below(edited, 280)) == count and unfinished(copy) == (0, 0, 0, 0), (differ(below(landed, 280), below(edited, 280)), count, unfinished(copy))
    moved = differ(landed, steady) - count
    assert moved > 60 and not any(2063 <= b < 2075 for column in landed.values() for b in column), moved  # None are still moving.
    assert empty(landed, 292) and not empty(steady, 292), "lit TNT didn't go off after a restart"
    print("ok: %d blocks that were falling and %d that were about to all land after a restart, %d that pistons moved arrive, and %d TNT go off" % (falling, waiting, moving, lit))
    if len(sys.argv) < 4:
        return

    home, jar = sys.argv[2:4]
    level_file = open(world + "/level.dat", "rb").read()
    said = dict(re.findall(r"^([\w.-]+)=(.*)$", open(home + "/server.properties").read(), re.M))
    v = Server(["java", "-Xmx1G", "-jar", os.path.abspath(jar), "--nogui", "--universe", folder, "--world", "w", "--port", str(PORT)], "RCON running", cwd=home)
    try:
        rcon = Rcon(int(said["rcon.port"]), said["rcon.password"])
        for rule in "randomTickSpeed 0", "doMobSpawning false", "doDaylightCycle false":
            rcon("gamerule " + rule)
        look_around(PORT)
        time.sleep(5)
        there, _ = look_around(PORT)
        assert differ(there, landed) == 0, ("vanilla sees other blocks", examples(there, landed))
        same_signs(there, landed, 15)
        c = Client(PORT, "Keeper")
        wait([c], lambda: c.place)
        assert c.place == left, ("vanilla puts them somewhere else", c.place, left)
        bag = rcon("data get entity Keeper Inventory")
        found = sorted((int(slot), name, int(count)) for count, slot, name in re.findall(r'count: (\d+), Slot: (-?\d+)b, id: "minecraft:(\w+)"', bag))
        assert found == [(-106, "cobblestone", 2), (0, "grass_block", 5), (8, "stone", 3), (9, "deepslate", 64), (103, "stone", 1)], bag
        print("ok: vanilla sees the same blocks and %d signs, and the same player with" % len(there.signs), found)
        bed = [int(rcon("data get entity Keeper Spawn" + axis).split()[-1]) for axis in "XYZ"]
        assert there.signs.get(tuple(bed), (0,))[0] == 24, bed
        assert rcon("data get entity Keeper SelectedItemSlot").endswith(": 3")
        # Any blocks at all, up in the air.
        first = there
        dice = random.Random(3)
        rcon("forceload add -32 -32 47 47")
        for i in range(700):
            _, name, how = dice.choice(BLOCKS)
            props = ",".join("%s=%s" % (p.split("=")[0], dice.choice(p.split("=")[1].split(","))) for p in how.split(";") if p)
            rcon("setblock %d %d %d minecraft:%s[%s] replace" % (i % 10 * 3 - 14, 210 + i // 100 * 3, i // 10 % 10 * 3 - 14, name, props))
        for i, what in enumerate(("oak_sign", "warped_wall_sign[facing=west]", "birch_hanging_sign", "cherry_wall_hanging_sign[facing=south]")):
            for x, y, z in (0, -1, 0), (0, 1, 0), (1, 0, 0):  # Something for it to hold on to.
                rcon("setblock %d %d %d stone" % (i * 4 + x, 300 + y, z))
            rcon("""setblock %d 300 0 %s{is_waxed:%db,front_text:{color:"lime",has_glowing_text:1b,messages:['"By vanilla"','{"text":"bold","bold":true,"color":"red"}','["a","b"]','"\\u00e9\\ud83d\\ude00"']}}""" % (i * 4, what, i % 2))
        # Until everything has flowed and fallen as far as it does. Ours doesn't know how most of it moves.
        rcon("tick sprint 3000")
        while "Sprint completed" not in v.said():
            time.sleep(0.1)
        rcon("tick freeze")
        time.sleep(0.2)
        there, _ = look_around(PORT)
        rcon("save-all flush")
        added = differ(there, first)
        assert added > 400 and "ERROR" not in v.said(), (added, re.findall(".*ERROR.*", v.said())[:5])
        # Water and sand in the air that wait to go on. The first saved copy is for ours, and then vanilla shows how.
        rcon("fill 34 240 34 46 240 46 stone")
        rcon("setblock 40 240 41 air")
        machines(rcon, 270)
        rcon("tick unfreeze")
        time.sleep(1)
        rcon("tick freeze")
        start(rcon, 270)
        rcon("tick step 2")
        time.sleep(0.4)
        for what, where in ("water", "39 243 39"), ("sand", "36 250 36"), ("gravel", "36 251 36"), ("white_concrete_powder", "41 245 39"):
            rcon("setblock %s %s" % (where, what))
        rcon("save-all flush")
        half = os.path.join(folder, "half")
        shutil.copytree(world, half)
        rcon("tick unfreeze")
        rcon("tick sprint 1500")
        while v.said().count("Sprint completed") < 2:
            time.sleep(0.1)
        rcon("tick freeze")
        settled, _ = look_around(PORT)
    finally:
        v.stop()
    refused = subprocess.run([binary, "--home", os.path.dirname(os.path.abspath(world)), "--world", world, "--port", str(PORT)], capture_output=True, text=True, timeout=10)
    assert refused.returncode == 1 and "vanilla" in refused.stderr, refused
    print("ok: a world that vanilla has used is refused:", refused.stderr.strip())
    open(world + "/level.dat", "wb").write(level_file)  # Pretend it wasn't, to see whether we read vanilla's chunks.
    s = ours(binary, world)
    here, _ = look_around(PORT)
    s.stop()
    assert differ(here, settled) == 0, ("vanilla's blocks read wrong", examples(here, settled))
    same_signs(here, settled, 19)
    print("ok: %d blocks and %d signs that vanilla added are read right" % (added, len(settled.signs) - len(landed.signs)))
    open(half + "/level.dat", "wb").write(level_file)
    _, waiting, moving, _ = unfinished(half)  # Vanilla keeps what is in the air in files of its own, which ours doesn't read.
    assert waiting >= 4 and moving > 20, (waiting, moving)
    s = ours(binary, half)
    c = Client(PORT, "Watcher")  # Things only happen near someone.
    same, end = 0, time.monotonic() + 45
    while same < 3 and time.monotonic() < end:  # It must also stay that way.
        compare.pump([c], time.monotonic() + 3)
        here, _ = look_around(PORT)
        same = same + 1 if differ(here, settled) == 0 else 0
    s.stop()
    assert differ(here, settled) == 0, ("water and sand went elsewhere than in vanilla", examples(here, settled))
    print("ok: %d things that vanilla left waiting and %d on the move go on the same way: %d blocks changed" % (waiting, moving, differ(settled, there)))


if __name__ == "__main__":
    main()
