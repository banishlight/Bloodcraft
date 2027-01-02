#!/usr/bin/env python3
"""Crafts everything there is on Bloodcraft and on a real vanilla 1.21 server, and compares every answer.

usage: python3 tools/craft.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [PART...] [--seed N]

PARTS: recipes, each at a table, and also laid out a bit wrong. items, each given to someone to see what it teaches them. special, what
depends on more than which items there are, such as dyes, fireworks and repairs. The packet with every recipe is always compared. Random crafting is `tools/bags.py --crafts`.
Both servers must be on this machine, with --online no and RCON turned on. docs/ticking.md says how to set up the vanilla one.
"""
import argparse, random, re, struct, sys, time, types, zlib

from bags import HIGH, ITEMS, Player, item_bytes, text_bytes
from compare import Fields, Rcon, pump, wait
from ping import joined, offline_id, varint

KINDS = "shaped shapeless dye clone_book clone_map extend_map rocket star fade tipped banner shield shulker stew repair smelting blasting smoking campfire cutting transform trim pot".split()


class Crafter(Player):
    """Keeps the packet with all recipes, too."""
    recipes, asked, answers = None, 0, 0

    def take(self, data):
        if self.phase == "play":
            p = Fields(data)
            size = p.varint()
            whole = zlib.decompress(data[p.at:]) if size else data[p.at:]
            if whole[0] == 0x77:
                self.recipes = whole
            elif whole[0] == 0x10:
                self.answers += 1
        super().take(data)


def read_recipes(whole):
    """Name, kind, width, and what may go in each slot."""
    p = Fields(whole)
    p.varint()
    text = lambda: p.recv(p.varint()).decode()

    def item():
        count, number, added, removed = p.varint(), p.varint(), p.varint(), p.varint()
        assert not added and not removed
        return number

    def part():
        return [item() for _ in range(p.varint())]

    all = []
    for _ in range(p.varint()):
        name, kind = text(), KINDS[p.varint()]
        wide, parts = 0, []
        if kind in ("shaped", "shapeless"):
            text(), p.varint()
            if kind == "shaped":
                wide, high = p.varint(), p.varint()
                parts = [part() for _ in range(wide * high)]
            else:
                parts = [part() for _ in range(p.varint())]
            item()
            if kind == "shaped":
                p.recv(1)
        elif kind in ("smelting", "blasting", "smoking", "campfire"):
            text(), p.varint(), part(), item(), p.recv(4), p.varint()
        elif kind == "cutting":
            text(), part(), item()
        elif kind == "transform":
            part(), part(), part(), item()
        elif kind == "trim":
            part(), part(), part()
        else:
            p.varint()
        all.append((name, kind, wide, parts))
    return all


def lay_out(r, wide, parts):
    """Puts a recipe somewhere in a grid of nine, maybe mirrored. Sometimes something is wrong with it."""
    grid = [0] * 9
    if wide:
        high = len(parts) // wide
        left, top, flip = r.randrange(4 - wide), r.randrange(4 - high), r.random() < 0.3
        for i, p in enumerate(parts):
            x = i % wide
            grid[(top + i // wide) * 3 + left + (wide - 1 - x if flip else x)] = r.choice(p) if p else 0
    else:
        for slot, p in zip(r.sample(range(9), len(parts)), parts):
            grid[slot] = r.choice(p)
    if r.random() < 0.25:
        grid[r.randrange(9)] = r.choice([0, ITEMS["stick"], ITEMS["oak_planks"], r.choice(grid)])
    return grid


COLORS = "white orange magenta light_blue yellow lime pink gray light_gray cyan purple blue brown green red black".split()
SHAPES = "fire_charge feather gold_nugget creeper_head skeleton_skull player_head dragon_head".split()
FLOWERS = "dandelion blue_orchid poppy torchflower allium azure_bluet red_tulip orange_tulip white_tulip pink_tulip oxeye_daisy cornflower lily_of_the_valley wither_rose".split()
PATTERNS = "[banner_patterns=[%s]]"
TOOLS = "iron_pickaxe 250|leather_boots 65|bow 384|shield 336|turtle_helmet 275|elytra 432|flint_and_steel 64|golden_sword 32".split("|")


def special(r):
    """Something that belongs together more or less: what to give, and which of it goes in each slot, counted from 1."""
    dye = lambda: r.choice(COLORS) + "_dye"
    star = lambda: "firework_star[firework_explosion={shape:%s,colors:[I;%d,%d],has_twinkle:%s}]" % (r.choice(["star", "burst", "small_ball"]), r.randrange(1 << 24), r.randrange(1 << 24), r.choice(["true", "false"]))
    some = lambda what, most: [what() for _ in range(r.randrange(1, most + 1))]
    color = r.choice(COLORS)
    banner = lambda: color + "_banner" + (PATTERNS % ",".join('{pattern:"minecraft:%s",color:%s}' % (r.choice(["creeper", "bricks", "stripe_top"]), r.choice(COLORS)) for _ in range(r.choice([1, 2, 6, 7]))) if r.random() < 0.6 else "")
    what = r.randrange(13)
    if what == 0:
        worn = "leather_" + r.choice(["helmet", "boots", "horse_armor", "chestplate"])
        all = [worn + r.choice(["", "[dyed_color={rgb:%d}]" % r.randrange(1 << 24), "[dyed_color={rgb:%d,show_in_tooltip:false},damage=3]" % r.randrange(1 << 24)])] + some(dye, 5)
    elif what == 1:
        all = ['written_book[written_book_content={title:"a",author:"b",generation:%d,pages:["c"]}]' % r.randrange(4)] + ["writable_book"] * r.randrange(1, 9)
    elif what == 2:
        all = ["filled_map[map_id=%d]" % r.randrange(5)] + ["map"] * r.randrange(1, 9)
    elif what == 3:
        all = ["paper"] + ["gunpowder"] * r.randrange(1, 4) + (some(star, 4) if r.random() < 0.7 else [])
    elif what == 4:
        all = ["gunpowder"] + some(dye, 4) + [x for x in (r.choice(SHAPES), "diamond", "glowstone_dust") if r.random() < 0.5]
    elif what == 5:
        all = [star()] + some(dye, 4)
    elif what == 6:
        all = ["arrow"] * 4 + [r.choice(["lingering_potion", "lingering_potion", "potion"]) + r.choice(["", '[potion_contents={potion:"minecraft:strong_swiftness"}]'])] + ["arrow"] * 4
    elif what == 7:
        all = [banner(), banner()]
    elif what == 8:
        all = ["shield" + r.choice(["", "[damage=5]", "[base_color=red]"]), banner()]
    elif what == 9:
        all = [r.choice(["", "red_", "white_"]) + "shulker_box" + r.choice(["", '[container=[{slot:3,item:{id:stone}}],custom_name=\'"x"\']']), dye()]
    elif what == 10:
        all = ["bowl", "red_mushroom", "brown_mushroom", r.choice(FLOWERS)]
    elif what == 11:
        tool, most = r.choice(TOOLS).split()
        all = [tool + r.choice(["", "[damage=%d]", "[damage=%d]", "[damage=%d,enchantments={levels:{unbreaking:2}}]", "[damage=%d,enchantments={levels:{vanishing_curse:1}}]"]).replace("%d", str(r.randrange(int(most)))) for _ in range(2)]
    else:
        pot = lambda: r.choice(["brick", "brick", "arms_up_pottery_sherd", "skull_pottery_sherd"])
        all = [None, pot(), None, pot(), None, pot(), None, pot(), None]
    if r.random() < 0.15:
        all.append(r.choice([dye(), "stick", all[0] or "brick"]))
    all = all[:9]
    if what not in (6, 12):
        all += [None] * (9 - len(all))
        r.shuffle(all)
    give = sorted({x for x in all if x})[:9]
    return give, [give.index(x) + 1 if x in give else 0 for x in all]


def main():
    a = argparse.ArgumentParser()
    for name in "ours", "ours_rcon", "vanilla", "vanilla_rcon":
        a.add_argument(name, type=int)
    a.add_argument("password")
    a.add_argument("parts", nargs="*", default=[])
    a.add_argument("--players", type=int, default=16)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--limited", action="store_true")
    a = a.parse_args()
    rcons = [Rcon(a.ours_rcon, a.password), Rcon(a.vanilla_rcon, a.password)]
    r = random.Random(a.seed)
    stamp = int(time.time()) % 1000000
    pairs = [types.SimpleNamespace(name="C%d_%d" % (i, stamp), at=(i % 4 * 6 - 9, i // 4 * 6 - 9), both=[Crafter(p, "C%d_%d" % (i, stamp)) for p in (a.ours, a.vanilla)]) for i in range(a.players)]
    clients = [c for p in pairs for c in p.both]
    for c in clients:
        c.names = {offline_id(p.name).hex(): p.name for p in pairs}
    wait(clients, lambda: all(c.place and c.recipes for c in clients))
    bad = 0

    def both(line):
        said = [r(line) for r in rcons]
        assert said[0] == said[1], "%s: %r, but vanilla said %r" % (line, *said)

    def settle():
        """Waits until both servers are done with everything that was sent, and then for the end of the tick."""
        for c in clients:
            c.asked += 1
            c.send(joined(0x0B, varint(c.asked) + text_bytes("/zzz")))
        wait(clients, lambda: all(c.answers >= c.asked or c.gone for c in clients))
        pump(clients, time.monotonic() + 0.11)

    def compare(p, what):
        nonlocal bad
        ours, vanilla = p.both
        if ours.own != vanilla.own or ours.gone != vanilla.gone:
            bad += 1
            if bad <= 5:
                print("%s, %s:\n  ours:    %s\n  vanilla: %s" % (p.name, what, [x for x in ours.own if x not in vanilla.own] or ours.own, [x for x in vanilla.own if x not in ours.own] or vanilla.own))
        for c in p.both:
            c.own = []

    pump(clients, time.monotonic() + 0.5)
    for p in pairs:  # What they know when they come.
        for c in p.both:
            c.own = [x for x in c.own if x[0] == "recipes"]
        compare(p, "when joining")
    whole = [c.recipes for c in pairs[0].both]
    same = whole[0] == whole[1]
    print("the packet with all recipes has %d bytes, %s" % (len(whole[0]), "as vanilla's" if same else "and vanilla's has %d" % len(whole[1])))
    bad += not same
    recipes = read_recipes(whole[1])

    for p in pairs:
        for line in "fill %d %d %d %d %d %d air" % (p.at[0] - 1, HIGH, p.at[1] - 1, p.at[0] + 3, HIGH + 3, p.at[1] + 1), "tp %s %r %d %r 0 0" % (p.name, p.at[0] + 0.5, HIGH + 1, p.at[1] + 0.5), "setblock %d %d %d stone" % (p.at[0], HIGH, p.at[1]), "setblock %d %d %d crafting_table" % (p.at[0] + 2, HIGH + 1, p.at[1]), "gamemode creative " + p.name:
            for c in rcons:
                c(line)
    both("gamerule doLimitedCrafting %s" % str(a.limited).lower())
    for _ in range(5):
        pump(clients, time.monotonic() + 0.3)
        for c in clients:
            c.send(b"".join(c.confirm) + joined(0x1A, struct.pack(">ddd?", *c.place, True)))
            c.confirm = []
    for c in clients:
        c.own = []

    def click(p, slot, button, kind):
        return joined(0x0E, bytes([p.both[1].window]) + varint(0) + struct.pack(">hb", slot, button) + varint(kind) + varint(0) + b"\0")

    def open_table(p):
        x, y, z = p.at[0] + 2, HIGH + 1, p.at[1]
        return joined(0x38, varint(0) + struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF) + varint(1) + struct.pack(">fff?", 0.5, 1.0, 0.5, False) + varint(0))

    if not a.parts or "items" in a.parts:
        names = sorted(ITEMS)[1:]
        r.shuffle(names)
        for n in range(0, len(names), len(pairs)):
            for p, name in zip(pairs, names[n:]):
                p.now = name
                for c in p.both:
                    c.send(joined(0x32, struct.pack(">h", 36) + item_bytes((1, ITEMS[name], (), ()))))
            settle()
            for p in pairs:
                compare(p, "given " + p.now)
        print("everyone had %d things" % -(-len(names) // len(pairs)))

    if not a.parts or "recipes" in a.parts:
        todo = [x for x in recipes if x[1] in ("shaped", "shapeless")]
        r.shuffle(todo)
        for n in range(0, len(todo), len(pairs)):
            for p, (name, _, wide, parts) in zip(pairs, todo[n:]):
                grid = lay_out(r, wide, parts)
                p.now = "%s as %s" % (name, grid)
                count = r.choice([1, 1, 2])
                out = b"".join(joined(0x32, struct.pack(">h", 36 + i) + item_bytes((count, it, (), ()) if it else ())) for i, it in enumerate(grid))
                out += open_table(p)
                for c in p.both:
                    c.send(out)
                p.grid = grid
                p.take = r.choice([(0, 0), (0, 1), (1, 0), (2, 8), (2, 40), (4, 0), (4, 1)])
            settle()
            for p in pairs:
                out = b"".join(click(p, 37 + i, 0, 0) + click(p, 1 + i, 0, 0) for i, it in enumerate(p.grid) if it) + click(p, 0, p.take[1], p.take[0]) + joined(0x0F, bytes([p.both[1].window]))
                for c in p.both:
                    c.send(out)
            settle()
            for p in pairs:
                compare(p, p.now)
                for c in p.both:
                    c.window, c.slots, c.top = 0, {}, 45
        print("made %d things" % len(todo))

    if not a.parts or "special" in a.parts:
        made = 0
        for n in range(40):
            for p in pairs:
                both("clear " + p.name) if any(p.both[1].slots.values()) else None
                give, p.grid = special(r)
                p.now = "%s as %s" % (give, p.grid)
                for what in give:
                    both("give %s %s%s" % (p.name, what, " 9" if re.match("arrow|map|writ.*able|gunpowder|brick|.*sherd", what) else ""))
            for c in clients:
                c.send(open_table(next(p for p in pairs if c in p.both)))
            settle()
            for p in pairs:
                out = b""
                for i in range(9):
                    cells = [k for k in range(9) if p.grid[k] == i + 1]
                    out += click(p, 37 + i, 0, 0) + b"".join(click(p, 1 + k, 1, 0) for k in cells) + click(p, 37 + i, 0, 0) if cells else b""
                for c in p.both:
                    c.send(out)
            settle()
            for p in pairs:
                made += bool(p.both[1].slots.get(0))
                how = r.choice([(0, 0), (1, 0), (2, 8), (4, 1)])
                for c in p.both:
                    c.send(click(p, 0, how[1], how[0]) + joined(0x0F, bytes([p.both[1].window])))
            settle()
            for p in pairs:
                compare(p, p.now)
                for c in p.both:
                    c.window, c.top = 0, 45
        print("made %d special things out of %d" % (made, 40 * len(pairs)))
    print("%d differences" % bad)
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
