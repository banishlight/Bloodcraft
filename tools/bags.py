#!/usr/bin/env python3
"""Clicks, throws and picks at random in inventories on Bloodcraft and on a real vanilla 1.21 server, and compares every answer.

usage: python3 tools/bags.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--steps N] [--seed N]

Both servers must be on this machine, with --online no and RCON turned on. docs/ticking.md says how to set up the vanilla one.
Players stand on pillars high up, so that what they throw falls out of reach. They hear and see each other, so what they wear, its
sounds and what they throw are compared as well.
"""
import argparse, collections, os, random, re, struct, sys, time, types

from compare import Client, Fields, Rcon, pump, read_nbt, wait
from ping import joined, offline_id, varint

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = re.search(r"const ITEMS: .*?= \[(.*?)\n\]", open(os.path.join(HERE, "../src/names.blood")).read(), re.S)[1]
ITEMS = {name: n for n, name in enumerate(re.findall(r'"([^"]+)"', NAMES))}
HIGH = 180
TICK = 0.05
DAMAGE, UNBREAKABLE, CUSTOM_NAME, ENCHANTMENTS, BUNDLE = 3, 4, 5, 9, 30
# What players put in their slots in creative mode, and are given by command.
PLAIN = [ITEMS[n] for n in "netherrack podzol obsidian crying_obsidian ender_pearl egg egg bucket water_bucket diamond_sword iron_pickaxe shield elytra carved_pumpkin player_head iron_helmet iron_chestplate iron_leggings iron_boots leather_boots netherite_chestplate turtle_helmet bundle bundle bundle white_shulker_box totem_of_undying".split()]
GIFTS = """netherrack 64|netherrack 3|netherrack 200|podzol 64|egg 20|ender_pearl 16|iron_helmet|iron_boots|diamond_leggings|golden_chestplate|bundle|feather[custom_name='"x"'] 5
iron_helmet[enchantments={levels:{binding_curse:1}}]|diamond_boots[enchantments={levels:{depth_strider:3,protection:2}},damage=7]|iron_pickaxe[enchantments={levels:{efficiency:5}}]
netherrack[max_stack_size=5] 12|bundle[bundle_contents=[{id:netherrack,count:30},{id:egg,count:3}]]|bundle[bundle_contents=[{id:netherrack,count:64}]]|netherite_helmet[unbreakable={}]|iron_sword[damage=3]
carved_pumpkin|shield|elytra|white_shulker_box|diamond_helmet[enchantments={levels:{respiration:3,aqua_affinity:1}}]|feather[attribute_modifiers={modifiers:[{type:"generic.armor",id:"a:b",amount:3.5,operation:add_value,slot:hand}]}] 2""".replace("\n", "|").split("|")
# What --crafts has them make things from, and things that need more than a list.
STUFF = """oak_log 5|oak_planks 64|oak_planks 9|birch_planks 7|stick 30|cobblestone 64|cobblestone 12|iron_ingot 12|iron_nugget 40|gold_ingot 9|coal 9|redstone 20|string 9|paper 20|leather 12|gunpowder 12|white_dye 6|red_dye 6|blue_dye 3
honey_bottle 9|milk_bucket|milk_bucket|milk_bucket|sugar 9|egg 9|wheat 20|cocoa_beans 4|lava_bucket|sand 20|gravel 20|glass 20|white_wool 12|red_wool 12|iron_pickaxe[damage=200]|iron_pickaxe[damage=40]|iron_pickaxe[damage=90,enchantments={levels:{efficiency:2}}]|crafting_table 2
iron_helmet[damage=70]|iron_helmet[damage=33]|leather_boots|leather_boots[dyed_color={rgb:1234567}]|leather_helmet[damage=9]|white_shulker_box|shulker_box[container=[{slot:3,item:{id:stone}}]]|firework_star[firework_explosion={shape:star,colors:[I;255]}] 5
white_banner 3|white_banner[banner_patterns=[{pattern:"minecraft:creeper",color:red},{pattern:"minecraft:bricks",color:blue}]]|shield|shield[damage=5]|red_mushroom 3|brown_mushroom 3|bowl 3|poppy 3|azure_bluet|brick 12|arms_up_pottery_sherd 2|glass_bottle 5|diamond 5
writable_book 2|written_book[written_book_content={title:"a",author:"b",pages:["c"]}]|written_book[written_book_content={title:"a",author:"b",generation:2,pages:["c"]}]|arrow 20|lingering_potion[potion_contents={potion:"minecraft:swiftness"}]|feather 9|flint 9
filled_map[map_id=3]|map 4|diamond_sword[custom_name='"x"']|stick[custom_name='"x"'] 9|firework_rocket 3|book 3|ink_sac 3|blaze_powder 3|creeper_head 2|fire_charge 2|glowstone_dust 5""".replace("\n", "|").split("|")
# The same for --furnaces.
HEATED = """raw_iron 9|iron_ore 3|sand 20|cobblestone 64|cobblestone 7|beef 9|potato 20|kelp 9|wet_sponge|wet_sponge|stone 12|oak_log 9|oak_planks 20|coal 5|coal 64|charcoal 3|lava_bucket|lava_bucket|bucket 3|bucket|water_bucket|bamboo 20|stick 30|blaze_rod 2
gold_ore 3|golden_sword[damage=7]|golden_sword|iron_ingot 5|glass 63|cooked_beef 2|dried_kelp_block 2|crimson_planks 5|cactus 5|chorus_fruit 5|sand[custom_name='"x"'] 5|white_wool 9|red_carpet 9|bow|netherrack 20""".replace("\n", "|").split("|")
FURNACES = ("furnace", "blast_furnace", "smoker")
OWN = 0x12, 0x13, 0x14, 0x15, 0x33, 0x37, 0x41, 0x53
TAKEN = 0x6F
OTHERS = 0x01, 0x08, 0x1F, 0x42, 0x58, 0x5B, 0x68, 0x6F, 0x75


def text(p):
    return p.recv(p.varint())


def explosion(p):
    return p.varint(), p.recv(4 * p.varint()), p.recv(4 * p.varint()), p.recv(2)


# What else there may be in an item, for crafting: how to read each.
PARTS = {
    24: lambda p: p.recv(5),
    26: lambda p: p.varint(),
    31: lambda p: ([p.varint()] if p.recv(1)[0] else [], p.recv(4) if p.recv(1)[0] else b"", nothing(p)),
    32: lambda p: tuple((p.varint(), p.varint()) for _ in range(p.varint())),
    34: lambda p: (text(p), maybe(p, text), text(p), p.varint(), tuple((repr(read_nbt(p)), maybe(p, read_nbt)) for _ in range(p.varint())), p.recv(1)),
    45: explosion,
    46: lambda p: (p.varint(), tuple(explosion(p) for _ in range(p.varint()))),
    49: lambda p: tuple((p.varint(), p.varint()) for _ in range(p.varint())),
    50: lambda p: p.varint(),
    51: lambda p: tuple(p.varint() for _ in range(p.varint())),
    52: lambda p: tuple(read_item(p) for _ in range(p.varint())),
}


def maybe(p, read):
    return read(p) if p.recv(1)[0] else None


def nothing(p):
    assert p.varint() == 0, "a potion with effects of its own"


def read_item(p):
    """An item, with its data in an order that doesn't depend on the server."""
    count = p.varint()
    if count == 0:
        return ()
    item, added, removed = p.varint(), p.varint(), p.varint()
    data = {}
    for _ in range(added):
        part = p.varint()
        if part in (1, 2, DAMAGE, 8):
            data[part] = p.varint()
        elif part in (UNBREAKABLE,):
            data[part] = p.recv(1)
        elif part == CUSTOM_NAME:
            data[part] = repr(read_nbt(p))
        elif part == ENCHANTMENTS:
            data[part] = tuple(sorted((p.varint(), p.varint()) for _ in range(p.varint()))), p.recv(1)
        elif part == BUNDLE:
            data[part] = tuple(read_item(p) for _ in range(p.varint()))
        elif part == 12:
            data[part] = tuple((p.varint(), p.recv(p.varint()), p.recv(8), p.varint(), p.varint()) for _ in range(p.varint())), p.recv(1)
        elif part in PARTS:
            data[part] = PARTS[part](p)
        else:
            raise ValueError("unknown data %d of item %d" % (part, item))
    return count, item, tuple(sorted(data.items())), tuple(sorted(p.varint() for _ in range(removed)))


def item_bytes(it):
    """The same the other way, for what clients may send."""
    if not it:
        return b"\0"
    count, item, data, removed = it
    out = varint(count) + varint(item) + varint(len(data)) + varint(len(removed))
    for part, v in data:
        out += varint(part)
        if part in (1, 2, DAMAGE, 8):
            out += varint(v)
        elif part == UNBREAKABLE:
            out += v
        elif part == ENCHANTMENTS:
            out += varint(len(v[0])) + b"".join(varint(a) + varint(b) for a, b in v[0]) + v[1]
        elif part == BUNDLE:
            out += varint(len(v)) + b"".join(map(item_bytes, v))
        else:
            return b"\0"
    return out + b"".join(map(varint, removed))


class Player(Client):
    """One of a pair. `own` is what it was told about its own screen, and `seen` what it saw and heard."""

    def __init__(self, port, name):
        super().__init__(port, name)
        self.own, self.seen, self.caught = [], [], []
        self.slots, self.state, self.window, self.top = {}, 0, 0, 45
        self.who, self.things, self.lids = {}, {}, {}
        self.names = {offline_id(name).hex(): "themselves"}

    def take(self, data):
        if self.phase != "play":
            return super().take(data)
        p = Fields(data)
        size = p.varint()
        if size > 20000:
            self.count += 1
            return
        whole = data
        if size:
            import zlib
            p = Fields(zlib.decompress(data[p.at:]))
        kind = p.varint()
        if kind in OWN:
            self.hear_own(kind, p)
        elif kind in OTHERS:
            self.see(kind, p)
        else:
            super().take(whole)

    def hear_own(self, kind, p):
        if kind == 0x13:
            window, self.state = p.recv(1)[0], p.varint()
            all = [read_item(p) for _ in range(p.varint())]
            self.slots, self.top = dict(enumerate(all)), len(all) - 1
            self.own.append(("everything", window, self.state, all, read_item(p)))
        elif kind == 0x15:
            window, state, slot = struct.unpack(">b", p.recv(1))[0], p.varint(), struct.unpack(">h", p.recv(2))[0]
            it = read_item(p)
            if window in (0, self.window):
                self.slots[slot] = it
            if window != -2:
                self.state = state
            self.own.append(("slot", window, state, slot, it))
        elif kind == 0x33:
            self.window = p.varint()
            self.own.append(("opens", self.window, p.varint(), repr(read_nbt(p))))
        elif kind == 0x12:
            self.own.append(("closes", p.recv(1)[0]))
            self.window, self.slots, self.top = 0, {}, 45
        elif kind == 0x14:
            self.own.append(("bar", *struct.unpack(">Bhh", p.recv(5))))
        elif kind == 0x37:
            self.own.append(("ghost", p.recv(1)[0], text(p)))
        elif kind == 0x41:
            what, views = p.varint(), p.recv(8)
            all = [sorted(text(p) for _ in range(p.varint())) for _ in range(1 + (what == 0))]
            # Vanilla's own order is that of a hash table, and which of several it learns first is up to chance.
            if self.own and self.own[-1][:2] == ("recipes", what) and what == 1:
                all[0] = sorted(all[0] + self.own.pop()[3][0])
            self.own.append(("recipes", what, views, all))
        else:
            self.own.append(("holds", p.recv(1)[0]))

    def see(self, kind, p):
        if kind == 0x01:
            number, id, what = p.varint(), p.recv(16).hex(), p.varint()
            place = struct.unpack(">ddd", p.recv(24))
            if what == 58:
                p.recv(3)
                p.varint()
                self.things[number] = [place, struct.unpack(">hhh", p.recv(6)), None]
            elif what == 128:
                self.who[number] = self.names[id]
        elif kind == 0x42:
            for _ in range(p.varint()):
                self.things.pop(p.varint(), None)
        elif kind == 0x1F:
            number, what = struct.unpack(">iB", p.recv(5))
            if what == 55:
                self.seen.append(("swaps hands", self.who.get(number, "themselves")))
        elif kind == 0x58:
            number = p.varint()
            if number in self.things and p.recv(1)[0] == 8 and p.varint() == 7:
                thing = self.things[number]
                it = read_item(p)
                if thing[2] is None:
                    self.seen.append(("thrown", it, Near(thing[0], 0.01), Near(thing[1], (400, 1700, 400))))
                thing[2] = it
        elif kind == TAKEN:
            number, who, count = p.varint(), self.who.get(p.varint(), "themselves"), p.varint()
            self.caught.append((who, count, self.things[number][2] if number in self.things else None))
        elif kind == 0x5B:
            who, more, all = self.who.get(p.varint(), "themselves"), True, []
            while more:
                slot = p.recv(1)[0]
                more = slot > 127
                all.append((slot & 127, read_item(p)))
            self.seen.append(("wears", who, tuple(all)))
        elif kind == 0x68:
            sound, group = p.varint(), p.varint()
            *where, loud, pitch = struct.unpack(">iiiff", p.recv(20))
            if group == 4:
                self.seen.append(("block sounds", sound, tuple(where), round(loud, 3), Near(pitch, 0.11)))
            elif group == 7:
                self.seen.append(("sound", sound, tuple(where), round(loud, 3), Near(pitch, 2.9 if sound == 763 else 0.5)))
        elif kind == 0x08:
            where, what = p.recv(8).hex(), (p.recv(2).hex(), p.varint())
            if self.lids.get(where) != what:  # It is said again every five ticks.
                self.lids[where] = what
                self.seen.append(("block does", where, *what))
        elif kind == 0x75:
            who, all = self.who.get(p.varint(), "themselves"), []
            for _ in range(p.varint()):
                what, usual = p.varint(), struct.unpack(">d", p.recv(8))[0]
                all.append((what, usual, tuple(sorted((p.recv(p.varint()), p.recv(8).hex(), p.recv(1)[0]) for _ in range(p.varint())))))
            self.seen.append(("can do", who, tuple(sorted(all))))


class Near:
    """Something that is up to chance, by up to `by`."""

    def __init__(self, v, by):
        self.v, self.by = v if isinstance(v, tuple) else (v,), by

    def __eq__(self, other):
        by = self.by if isinstance(self.by, tuple) else (self.by,) * len(self.v)
        return all(abs(a - b) <= c for a, b, c in zip(self.v, other.v, by))

    def __lt__(self, other):
        return False

    def __repr__(self):
        return "about %s" % (self.v,)


def order(seen):
    return sorted(seen, key=lambda s: repr([x for x in s if not isinstance(x, Near)]))


# What stands between two players with --stores, from the one in the west, and how many slots it has.
STORES = [((3, 1, -1), "chest[facing=west,type=right]", 27), ((3, 1, 0), "chest[facing=west,type=left]", 27), ((3, 1, 1), "hopper[facing=down]", 5), ((3, 3, -1), "shulker_box[facing=up]", 27),
          ((3, 3, 0), "barrel[facing=up]", 27), ((3, 3, 1), "dropper[facing=down]", 9), ((3, 2, -2), "ender_chest[facing=west]", 0), ((3, 2, 2), "trapped_chest[facing=west]", 27)]


def look_into(r, at):
    """Opens one of what stands between two players."""
    x, y, z = (a + b for a, b in zip((at[0], HIGH, at[1]), r.choice(STORES)[0]))
    return joined(0x38, varint(0) + struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF) + varint(1) + struct.pack(">fff?", 0.5, 1.0, 0.5, False) + varint(0))


def craft(r, p, mode, at, recipes):
    """The same for those who make things."""
    what = r.random()
    if sum(1 for it in p.slots.values() if it) > 28:  # What they have no room for would fall, and who knows when they catch it.
        return "clear %s"
    if not p.window and what < 0.2:
        x, y, z = at[0] + 3, HIGH + 1, at[1]
        return joined(0x38, varint(0) + struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF) + varint(1) + struct.pack(">fff?", 0.5, 1.0, 0.5, False) + varint(0))
    if what < 0.33:
        return "give %s " + r.choice(STUFF)
    if what < 0.5:
        return joined(0x22, bytes([p.window if r.random() < 0.95 else 7]) + text_bytes(r.choice(recipes[0])) + bytes([r.random() < 0.4]))
    if what < 0.52:
        return "recipe %s %%s %s" % (r.choice(["give", "give", "take"]), r.choice(["*", *recipes[1]]))
    if what < 0.53:
        return joined(0x28, varint(r.randrange(4)) + bytes([r.randrange(2), r.randrange(2)])) if r.random() < 0.5 else joined(0x29, text_bytes(r.choice(recipes[1])))
    if what < 0.7:
        kind = r.choice([0, 0, 1, 1, 2, 4, 6])
        button = {2: r.choice([*range(9), 40]), 4: r.randrange(2)}.get(kind, r.randrange(2))
        return joined(0x0E, bytes([p.window]) + varint(p.state) + struct.pack(">hb", 0, button) + varint(kind) + varint(0) + b"\0")
    if what < 0.8:  # Some of what they have goes somewhere in the grid.
        most = 9 if p.window else 4
        mine = [s for s, it in p.slots.items() if it and s > most] or [20]
        click = lambda slot, button: joined(0x0E, bytes([p.window]) + varint(p.state) + struct.pack(">hb", slot, button) + varint(0) + varint(0) + b"\0")
        return click(r.choice(mine), r.randrange(2)) + b"".join(click(r.randrange(1, most + 1), 1) for _ in range(r.randrange(1, 5)))
    return act(r, p, mode)


def heat(r, p, mode, at, recipes):
    """The same for those who have furnaces."""
    what = r.random()
    if sum(1 for it in p.slots.values() if it) > 26:
        return "clear %s"
    if not p.window and what < 0.3:
        x, y, z = at[0] + 3, HIGH + 1, at[1] + r.randrange(-1, 2)
        return joined(0x38, varint(0) + struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF) + varint(1) + struct.pack(">fff?", 0.5, 1.0, 0.5, False) + varint(0))
    if what < 0.37:  # One that is nearly done, and just got a name or not.
        k = r.randrange(3)
        thing = lambda slot, all: "{Slot:%db,id:%s,count:%d}" % (slot, r.choice(all), r.choice([1, 2, 5, 63, 64]))
        all = [x for x in (thing(0, ["raw_iron", "beef", "cobblestone", "sand", "stick"]), thing(1, ["coal", "stick", "bamboo", "oak_slab"]), thing(2, ["iron_ingot", "cooked_beef", "stone", "glass"])) if r.random() < 0.6]
        names = ["iron_ingot_from_smelting_raw_iron", "stone", "glass", "cooked_beef", "iron_ingot_from_blasting_raw_iron", "cooked_beef_from_smoking", "nonsense"]
        used = ",".join('"minecraft:%s":%d' % (n, r.randrange(1, 9)) for n in r.sample(names, r.randrange(3)))
        return "setblock %d %d %d %s[facing=west]{Items:[%s],BurnTime:%ds,CookTime:%ds,CookTimeTotal:%ds,RecipesUsed:{%s}}|%%s" % (at[0] + 3, HIGH + 1, at[1] + k - 1, FURNACES[k], ",".join(all), r.choice([0, 1, 3, 9, 300]), r.choice([0, 90, 95, 195]), r.choice([100, 200, 200 if k == 0 else 100, 0]), used)
    if what < 0.5:
        return "give %s " + r.choice(HEATED)
    if what < 0.62:
        return joined(0x22, bytes([p.window]) + text_bytes(r.choice(recipes[2] if p.window else recipes[0])) + bytes([r.random() < 0.4]))
    if what < 0.64:
        return "recipe %s %%s %s" % (r.choice(["give", "give", "take"]), r.choice(["*", *recipes[1]]))
    click = lambda slot, button, kind: joined(0x0E, bytes([p.window]) + varint(p.state) + struct.pack(">hb", slot, button) + varint(kind) + varint(0) + b"\0")
    mine = [s for s, it in p.slots.items() if it and s > 2] or [20]
    if what < 0.8 and p.window:
        kind = r.choice([0, 0, 1, 1, 1, 2, 4, 6])
        return click(r.choice([0, 1, 2, 2]), {2: r.choice([*range(9), 40]), 4: r.randrange(2)}.get(kind, r.randrange(2)), kind)
    if what < 0.95 and p.window:
        return click(r.choice(mine), 0, 1) if r.random() < 0.6 else click(r.choice(mine), r.randrange(2), 0) + click(r.randrange(3), r.randrange(2), 0)
    return act(r, p, mode)


def text_bytes(s):
    return varint(len(s)) + s.encode()


def act(r, p, mode, at=None):
    """What a player does next: packets, or a command for both servers."""
    top = p.top  # The last slot of what they look at.
    slot = r.choice([-999, r.randrange(1, top + 1), r.randrange(1, top + 1), r.randrange(1, 46), r.randrange(0, 9), r.randrange(top - 9, top + 1), r.choice([-1, top + 1, 0, top, 5, 6, 7, 8])])
    what = r.random()
    if at and r.random() < (0.1 if p.window else 0.6):
        return look_into(r, at)
    if what < 0.05:
        return "give %s " + r.choice(GIFTS)
    if what < 0.06:
        return "clear %s" + r.choice(["", " netherrack", " netherrack 3", " netherrack 0"])
    if what < 0.08:
        return "gamemode " + r.choice(["creative", "survival", "survival", "adventure", "spectator"]) + " %s"
    if what < (0.3 if mode == "creative" else 0.1):
        it = (r.choice([1, 1, 2, 16, 64, 99]), r.choice(PLAIN), (), ()) if r.random() < 0.85 else ()
        return joined(0x32, struct.pack(">h", r.choice([-1, slot, slot, slot, slot])) + item_bytes(it))
    if what < 0.34:
        return joined(0x2F, struct.pack(">h", r.randrange(9)))
    if what < 0.38:
        return joined(0x24, varint(r.choice([6, 6, 3, 4])) + bytes(8) + b"\0" + varint(0))
    if what < 0.4:
        return joined(0x20, varint(r.randrange(36)))
    if what < 0.43:
        was, p.window = p.window, 0
        if was:
            p.slots, p.top = {}, 45
        return joined(0x0F, bytes([was]))
    state = p.state if r.random() < 0.85 else r.randrange(40)
    known = [it for it in p.slots.values() if it] or [()]
    some = lambda: r.choice(known) if r.random() < 0.7 else ()
    claims = {r.randrange(top + 1): some() for _ in range(r.choice([0, 0, 0, 1, 2, 5]))}
    if r.random() < 0.5 and 0 <= slot <= top:
        claims[slot] = some()
    tail = varint(len(claims)) + b"".join(struct.pack(">h", s) + item_bytes(it) for s, it in claims.items()) + item_bytes(some())
    click = lambda slot, button, kind: joined(0x0E, bytes([p.window]) + varint(state) + struct.pack(">hb", slot, button) + varint(kind) + tail)
    if what < 0.5:  # Drags something over several slots, and sometimes gets it wrong.
        way = r.choice([0, 0, 1, 1, 2])
        all = [click(-999, way * 4, 5)] + [click(r.randrange(1, top + 1), way * 4 + 1, 5) for _ in range(r.randrange(7))] + [click(-999, way * 4 + 2, 5)]
        if r.random() < 0.15:
            all.pop(r.randrange(len(all)))
        return b"".join(all)
    kind = r.choice([0, 0, 0, 0, 1, 1, 2, 2, 3, 4, 6, 5])
    button = {2: r.choice([*range(9), 40, 40, 9]), 5: r.randrange(11)}.get(kind, r.choice([0, 1, 1, 0, 2]) if r.random() < 0.9 else r.randrange(-3, 12))
    if kind in (2, 5) and slot < 0:
        slot = 9  # Vanilla fails at these, and no client sends them.
    return click(slot, button, kind)


def catch(a, pairs, clients, rcons, both):
    """Everyone throws things at a wall, and picks them up again. How they fly is up to chance, but not what is where in the end."""
    for p in pairs:
        x, z = p.at
        for dx, dz in (1, 0), (-1, 0), (0, 1), (0, -1):
            for r in rcons:
                r("fill %d %d %d %d %d %d stone" % (x + dx, HIGH + 1, z + dz, x + dx, HIGH + 4, z + dz))
    bad, thrown, caught = 0, 0, 0
    for step in range(a.steps):
        for _ in range(3):  # There was no room for some, so those still lie there.
            for p in pairs:
                for r in rcons:
                    r("clear " + p.name)
            pump(clients, time.monotonic() + 0.3)
        for p in pairs:
            for _ in range(p.r.choice((2, 5, 12, 30))):
                both("give %s %s" % (p.name, p.r.choice(GIFTS)))
        pump(clients, time.monotonic() + 0.4)
        for c in clients:
            c.own, c.seen, c.caught = [], [], []
        before = [dict(p.both[1].slots) for p in pairs]
        for _ in range(p.r.choice((1, 2, 4))):
            for p in pairs:
                slot = p.r.randrange(9)
                what = joined(0x2F, struct.pack(">h", slot)) + joined(0x24, varint(p.r.choice((3, 4))) + bytes(8) + b"\0" + varint(0))
                if p.r.random() < 0.5:  # Out of the window.
                    slot = p.r.randrange(9, 45)
                    what = b"".join(joined(0x0E, b"\0" + varint(p.both[1].state) + struct.pack(">hb", s, 0) + varint(0) + b"\0\0") for s in (slot, -999))
                for c in p.both:
                    c.send(what)
            pump(clients, time.monotonic() + 2 * TICK)
        pump(clients, time.monotonic() + 3)
        for p, was in zip(pairs, before):
            ours, vanilla = p.both
            thrown += sum(s[0] == "thrown" for s in vanilla.seen)
            caught += sum(who == "themselves" for who, _, _ in vanilla.caught)
            mine, real = ({s: it for s, it in c.slots.items() if it} for c in p.both)
            if mine != real:
                bad += 1
                print("round %d, %s:\n  ours:    %s\n  vanilla: %s\n  before:  %s" % (step, p.name, sorted(mine.items() - real.items()), sorted(real.items() - mine.items()), sorted(was.items() - real.items())))
    print("%d of %d times something else was where it shouldn't be. %d things were thrown, and caught %d times" % (bad, a.steps * len(pairs), thrown, caught))
    return bad


def main():
    a = argparse.ArgumentParser()
    a.add_argument("ours", type=int)
    a.add_argument("ours_rcon", type=int)
    a.add_argument("vanilla", type=int)
    a.add_argument("vanilla_rcon", type=int)
    a.add_argument("password")
    a.add_argument("--steps", type=int, default=250)
    a.add_argument("--players", type=int, default=16)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--catch", action="store_true", help="throw things in a narrow pit and catch them again, for STEPS rounds of four seconds")
    a.add_argument("--stores", action="store_true", help="let every two players look into the same chests and the like")
    a.add_argument("--crafts", action="store_true", help="have everyone craft things, in their inventory and at a table")
    a.add_argument("--furnaces", action="store_true", help="have everyone use furnaces, while time goes on a few ticks at once")
    a.add_argument("--limited", action="store_true", help="let them craft only what they know how to")
    a = a.parse_args()
    here = open(os.path.join(HERE, "../src/recipes.blood")).read()
    every = [("minecraft:" + n, int(kind)) for n, kind in re.findall(r'^    \("([a-z0-9_/]+)", (\d+)', here, re.M)]
    recipes = [n for n, kind in every if kind < 2]  # Vanilla fails at the others, which don't belong in a crafting grid.
    rcons = [Rcon(a.ours_rcon, a.password), Rcon(a.vanilla_rcon, a.password)]
    stamp = int(time.time()) % 1000000
    pairs = []
    for i in range(a.players):
        name = "B%d_%d" % (i, stamp)
        pairs.append(types.SimpleNamespace(name=name, r=random.Random("%d %d" % (a.seed, i)), both=[Player(p, name) for p in (a.ours, a.vanilla)], mode="survival", log=[], late=False, at=(i % 4 * 6 - 9, i // 4 * 6 - 9)))
    clients = [c for p in pairs for c in p.both]
    for c in clients:
        c.names = {offline_id(p.name).hex(): p.name for p in pairs}
    wait(clients, lambda: all(c.place for c in clients))

    def both(line):
        said = [r(line) for r in rcons]
        assert said[0] == said[1], "%s: %r, but vanilla said %r" % (line, *said)

    # The last time may have left pits, chests and items there.
    west, north, east, south = (f(p.at[i] for p in pairs) + by for f, by in ((min, -4), (max, 4)) for i in (0, 1))
    for r in rcons:
        said = [r("fill %d %d %d %d %d %d air" % (west, HIGH, north, east, HIGH + 7, south)) for _ in range(2)]
        assert said[1] == "No blocks were filled", said
        r("kill @e[type=item]")
    for i, p in enumerate(pairs):
        p.store = (p.at[0] - i % 2 * 6, p.at[1]) if a.stores else None
        for (x, y, z), what, size in STORES if a.stores and not i % 2 else ():
            things = ",".join("{Slot:%db,id:%s,count:%d}" % (s, p.r.choice(["netherrack", "egg", "diamond_sword", "iron_helmet", "podzol"] + ["white_shulker_box"] * ("shulker" not in what)), 1) for s in range(size) if p.r.random() < 0.4)
            both("setblock %d %d %d %s%s" % (p.at[0] + x, HIGH + y, p.at[1] + z, what, "{Items:[%s]}" % things if size else ""))
    for p in pairs:
        for r in rcons:
            r("tp %s %r %d %r %d 0" % (p.name, p.at[0] + 0.5, HIGH + 1, p.at[1] + 0.5, 0))
            r("setblock %d %d %d stone" % (p.at[0], HIGH, p.at[1]))
            r("tp %s %r %d %r %d 0" % (p.name, p.at[0] + 0.5, HIGH + 1, p.at[1] + 0.5, 0))
            r("gamemode survival %s" % p.name)
    for _ in range(3):
        pump(clients, time.monotonic() + 0.4)
        for c in clients:
            for answer in c.confirm:
                c.send(answer)
            c.confirm = []
    wait(clients, lambda: all(c.slots for c in clients))
    assert all(c.place[1] == HIGH + 1 for c in clients)
    for _ in range(4):  # Vanilla does nothing for those who haven't said that they are there.
        pump(clients, time.monotonic() + 0.4)
        for c in clients:
            c.send(b"".join(c.confirm) + joined(0x1A, struct.pack(">ddd?", *c.place, True)))
            c.confirm = []
    for c in clients:
        c.own, c.seen = [], []
    if a.catch:
        sys.exit(catch(a, pairs, clients, rcons, both) > 0)
    if a.furnaces:
        for p in pairs:
            both("recipe give %s *" % p.name) if p.r.random() < 0.7 else None
            for k, what in enumerate(FURNACES):
                both("setblock %d %d %d %s[facing=west]" % (p.at[0] + 3, HIGH + 1, p.at[1] + k - 1, what))
        both("tick freeze")
        pump(clients, time.monotonic() + 0.4)
        for c in clients:
            c.own, c.seen = [], []
    if a.crafts:
        both("gamerule doLimitedCrafting %s" % ("true" if a.limited else "false"))
        for p in pairs:
            both("setblock %d %d %d crafting_table" % (p.at[0] + 3, HIGH + 1, p.at[1]))
            both("recipe give %s *" % p.name) if p.r.random() < 0.7 else None
        # Most clicks in the book are for something they have things for.
        easy = [n for n in recipes if re.search("oak_|stick|iron_|torch|bread|cake|dye|paper|book|banner|honey|sugar|stone|glass|chest|hopper|piston|rail|bucket|wool|bed|tnt|arrow|sand|gold_|redstone", n)]
        pump(clients, time.monotonic() + 0.4)
        for c in clients:
            c.own, c.seen = [], []
    counts, bad = collections.Counter(), 0
    for step in range(a.steps):
        for i, p in enumerate(pairs):
            if not p.both or a.stores and step % 2 != i % 2:  # Two never touch the same chest in the same tick, when either may be first.
                continue
            what = heat(p.r, p.both[1], p.mode, p.at, (recipes, [n for n, kind in every], [n for n, kind in every if 15 <= kind < 20])) if a.furnaces else craft(p.r, p.both[1], p.mode, p.at, (easy if p.r.random() < 0.8 else recipes, [n for n, kind in every])) if a.crafts else act(p.r, p.both[1], p.mode, p.store)
            p.log.append(what)
            counts[what.split()[0] if isinstance(what, str) else hex(what[2])] += 1
            if isinstance(what, str):
                if what.startswith("gamemode"):
                    p.mode = what.split()[1]
                both((what % p.name).split("|")[0])
            else:
                for c in p.both:
                    c.send(what)
        if a.furnaces:
            pump(clients, time.monotonic() + 2 * TICK)
            ticks = pairs[0].r.choice([1, 2, 5, 5, 9])
            both("tick step %d" % ticks)
            pump(clients, time.monotonic() + ticks * TICK)
        pump(clients, time.monotonic() + 4 * TICK)  # What players are able to do is told every other tick, and that after they changed.
        for p in pairs:
            if not p.both:
                continue
            ours, vanilla = p.both
            # A chest looks every five ticks whether those who opened it are still there, which may be just before the end of a step on one server and
            # just after it on the other. So blocks get one more step to agree.
            odd = [x for x in order(ours.seen) if x not in order(vanilla.seen)] + [x for x in order(vanilla.seen) if x not in order(ours.seen)]
            p.late = waits = bool(odd) and not p.late and all(x[0].startswith("block") for x in odd)
            for what, mine, real in (("is told", ours.own, vanilla.own), ("sees", [] if waits else order(ours.seen), [] if waits else order(vanilla.seen)), ("is gone", ours.gone, vanilla.gone)):
                if mine != real:
                    bad += 1
                    p.both = []
                    if bad > 2:
                        break  # The others most likely saw the same.
                    print("step %d, %s after %r %s" % (step, p.name, p.log[-1:], what))
                    only = lambda a, b: [x for x in a if x not in b] or a
                    if isinstance(mine, list):
                        print("  ours:    %s\n  vanilla: %s" % (only(mine, real), only(real, mine)))
                    print("  before that: %r" % p.log[-6:-1])
                    if ours.caught or vanilla.caught:
                        print("  caught: %r, and in vanilla %r" % (ours.caught[-3:], vanilla.caught[-3:]))
                    break
            ours.own, vanilla.own = [], []
            if not waits:
                ours.seen, vanilla.seen = [], []
        if bad > 3:
            break
    if a.furnaces:
        both("tick unfreeze")
    print("%d of %d players were told something else. They did %s" % (bad, len(pairs), dict(counts)))
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
