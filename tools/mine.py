#!/usr/bin/env python3
"""Breaks the same blocks with the same tools on Bloodcraft and on a real vanilla 1.21 server, and compares what comes of it.

usage: python3 tools/mine.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--part PART] [--seed N] [--rounds N]

--part drops   every kind of block, each with a tool that makes it quick: what is left, what it turns into, and how much that wears
               the tool out. What differs by chance is left to the next one.
--part luck    only blocks that leave something else each time, over and over, until the odds can be compared
--part times   how long it takes, by what others see of it: with all sorts of tools and magic, under water and in the air
--part buckets filling and emptying buckets among all sorts of blocks, looking all sorts of ways. Use --players 24 or more
--part uses    placing blocks, lighting TNT and the like in survival mode, and breaking and placing in adventure mode

Both servers must be on this machine, with --online no and RCON turned on. docs/ticking.md says how to set up the vanilla one.
"""
import argparse, collections, math, random, re, select, struct, sys, threading, time, zlib

from bags import DAMAGE, NAMES, read_item
from compare import Client, Fields, Rcon, every_state, spot, spot_of, wait
from ping import joined, varint

ITEMS = re.findall(r'"([^"]+)"', NAMES)
HIGH = 180
TICK = 0.05
WIDE = 24  # Far enough apart that nothing one does gets in the way of another, and close enough to see cracks.
AROUND = [(x, y, z) for y in (0, 3) for x in (-3, 0, 3) for z in (-3, 0, 3) if (x, z) != (0, 0)]
FAR = 3  # Where the only block is that someone breaks: too far to pick up what is left of it.
SLOW = {"obsidian", "crying_obsidian", "ancient_debris", "netherite_block", "respawn_anchor", "reinforced_deepslate", "ender_chest", "vault", "trial_spawner", "heavy_core"}
# What can't be broken, isn't there for players, or is a liquid. The last few do things that ours has yet to learn.
NOT = re.compile("(.*air|water|lava|bubble_column|moving_piston|piston_head|.*fire|.*portal|end_gateway|.*command_block|jigsaw|structure_.*|light|barrier|bedrock|end_portal_frame"
                 "|dragon_egg|turtle_egg|beehive|bee_nest|decorated_pot|suspicious_.*|lectern|bamboo|bamboo_sapling|cactus|chorus_.*|.*dripleaf.*|kelp.*|scaffolding|pointed_dripstone|sugar_cane|.*vines.*)$")
# What leaves something else each time.
LUCKY = ".*_ore|.*leaves|gravel|melon|glowstone|sea_lantern|amethyst_cluster|clay|.*mushroom_block|mushroom_stem|short_grass|fern|tall_grass|large_fern|wheat|carrots|potatoes|beetroots|nether_wart|sweet_berry_bush|cocoa|twisting_vines.*|weeping_vines.*|cave_vines.*|gilded_blackstone|.*mangrove.*|pitcher_crop|torchflower_crop|campfire|soul_campfire|bookshelf|melon_stem|pumpkin_stem|attached_.*_stem|dead_bush"
FAST = 'attribute_modifiers={modifiers:[{type:"player.block_break_speed",id:"a:b",amount:1023,operation:add_value,slot:mainhand}]}'
MAGIC = "enchantments={levels:{%s}}"
TOOLS = ["stick", "iron_pickaxe", "diamond_pickaxe", "diamond_pickaxe:silk_touch:1", "diamond_pickaxe:fortune:3", "shears", "diamond_shovel", "iron_axe", "diamond_hoe:fortune:2"]
MORE = ["stone_pickaxe", "golden_pickaxe", "netherite_sword", "wooden_pickaxe", "iron_shovel:silk_touch:1", "iron_hoe:silk_touch:1", "netherite_axe:fortune:1", "shears:fortune:3", "stone_shovel:fortune:3"]


def text(tool, more=FAST):
    name, *magic = tool.split(":")
    parts = ["max_damage=3000"] * (more == FAST and "_" in name) + [MAGIC % ",".join("%s:%s" % m for m in zip(magic[::2], magic[1::2]))] * bool(magic) + [more] * bool(more)
    return name + ("[%s]" % ",".join(parts) if parts else "")


class Digger(Client):
    """Notes everything around that has to do with breaking blocks."""

    def __init__(self, port, name):
        super().__init__(port, name)
        self.called = name
        self.items, self.blocks, self.slots, self.cracks, self.broke, self.events, self.noises, self.done = {}, {}, {}, [], [], [], [], 0

    def take(self, data):
        if self.phase != "play":
            return super().take(data)
        p = Fields(data)
        size = p.varint()
        if size > 20000:
            self.count += 1
            return
        whole, now = data, time.monotonic()
        if size:
            p = Fields(zlib.decompress(data[p.at:]))
        kind = p.varint()
        if kind == 0x01:
            number, _, what = p.varint(), p.recv(16), p.varint()
            if what == 58:
                self.items[number] = [struct.unpack(">ddd", p.recv(24)), None]
        elif kind == 0x58:
            number = p.varint()
            if number in self.items and self.items[number][1] is None and p.recv(1)[0] == 8 and p.varint() == 7:
                try:
                    self.items[number][1] = read_item(p)
                except ValueError:
                    self.items[number][1] = "more"
        elif kind == 0x09:
            at = spot_of(p.recv(8))  # Before the state, which Python would read first.
            self.blocks[at] = p.varint()
        elif kind == 0x49:
            n = struct.unpack(">Q", p.recv(8))[0]
            x, z, y = ((n >> at & (1 << wide) - 1 ^ 1 << wide - 1) - (1 << wide - 1) for at, wide in ((42, 22), (20, 22), (0, 20)))
            for _ in range(p.varint()):
                b = p.varint()
                self.blocks[x * 16 + (b >> 8 & 15), y * 16 + (b & 15), z * 16 + (b >> 4 & 15)] = b >> 12
        elif kind == 0x15:
            window, _, slot = p.recv(1)[0], p.varint(), struct.unpack(">h", p.recv(2))[0]
            self.slots[slot] = wear_of(p)
        elif kind == 0x13:
            p.recv(1), p.varint()
            for slot in range(p.varint()):
                self.slots[slot] = wear_of(p)
                if self.slots[slot] and self.slots[slot][2] == "?":
                    break
        elif kind == 0x06:
            self.cracks.append((now, p.varint(), spot_of(p.recv(8)), struct.unpack(">b", p.recv(1))[0]))
        elif kind == 0x28:
            what, at, state = p.recv(4), spot_of(p.recv(8)), p.recv(4)
            self.broke.append((now, int.from_bytes(what, "big"), at, int.from_bytes(state, "big")))
        elif kind == 0x1F:
            self.events.append((now, int.from_bytes(p.recv(4), "big"), p.recv(1)[0]))
        elif kind == 0x05:
            self.done = max(self.done, p.varint())
        elif kind == 0x68:
            number, source = p.varint(), p.varint()
            self.noises.append((number - 1, source) + struct.unpack(">iiiff", p.recv(20)))
        else:
            super().take(whole)


def wear_of(p):
    """Which item it is, how many, and how worn."""
    start = p.at
    try:
        it = read_item(p)
    except ValueError:  # Something that we don't read here, and nothing comes after it that we need.
        p.at = start
        many = p.varint()
        return p.varint(), many, "?"
    return (it[1], it[0], dict(it[2]).get(DAMAGE, 0)) if it else None


class Side:
    """One of the two servers, with everyone on it."""

    def __init__(self, port, rcon_port, password, players):
        self.rcon, self.password = Rcon(rcon_port, password), password
        for line in "gamerule doTileDrops true", "gamerule randomTickSpeed 0", "gamerule doMobSpawning false", "gamerule announceAdvancements false", "gamerule sendCommandFeedback false", "time set 6000", "difficulty peaceful":
            self.rcon(line)
        self.all = []
        for i in range(players):
            c = Digger(port, "M%d" % i)
            c.at = (i % 4 * WIDE + 8, HIGH, i // 4 * WIDE + 8)
            self.all.append(c)
            wait(self.all, lambda: c.phase == "play" and c.confirm)
        for c in self.all:
            self.rcon("gamemode creative " + c.called)
        self.rcon("kill @e[type=!player]")
        self.stand()

    def stand(self):
        for _ in range(3):
            for c in self.all:
                self.rcon("setblock %d %d %d stone" % (c.at[0], HIGH - 1, c.at[2]))
                self.rcon("tp %s %.1f %d %.1f 0 0" % (c.called, c.at[0] + 0.5, HIGH, c.at[2] + 0.5))
            listen(self.all, 0.5)
            for c in self.all:
                c.send(b"".join(c.confirm))
                c.confirm = []
        for _ in range(3):  # Vanilla does nothing for those who haven't said that they are there.
            for c in self.all:
                c.send(b"".join(c.confirm) + joined(0x1A, struct.pack(">ddd?", c.at[0] + 0.5, HIGH, c.at[2] + 0.5, True)))
                c.confirm = []
            listen(self.all, 0.3)
        for c in self.all:
            self.rcon("gamemode survival " + c.called)

    def clear(self):
        self.rcon("gamerule doTileDrops false")  # Or torches and the like drop now that what held them is gone.
        for c in self.all:
            for _ in range(2):
                self.rcon("fill %d %d %d %d %d %d air" % (c.at[0] - 6, HIGH - 3, c.at[2] - 6, c.at[0] + 6, HIGH + 6, c.at[2] + 6))
            self.rcon("setblock %d %d %d stone" % (c.at[0], HIGH - 1, c.at[2]))
        listen(self.all, 12 * TICK)  # Whoever still breaks something notices that it's gone, and what lay there falls out of reach.
        self.rcon("gamerule doTileDrops true")

    def leave(self):
        """Takes everything away, and the water and lava that ran down from it, which would stand still and wait for the next to come by."""
        self.clear()
        wide, deep = max(c.at[0] for c in self.all) + 20, max(c.at[2] for c in self.all) + 20
        for y in range(-64, HIGH + 8, 3):
            for what in "water", "lava":
                self.rcon("fill -12 %d -12 %d %d %d air replace %s" % (y, wide, y + 2, deep, what))
            listen(self.all, 0)  # Or they are thought to be gone.
        for c in self.all:
            self.rcon("setblock %d %d %d air" % (c.at[0], HIGH - 1, c.at[2]))
        self.rcon("kill @e[type=!player]")

    def arm(self, tools):
        """Gives everyone what goes in their first slots."""
        for _ in range(5):
            self.rcon("kill @e[type=!player]")
            listen(self.all, 2 * TICK)
            for c in self.all:  # Before it is taken away, or we would miss what someone picks up right after.
                c.slots.clear()
            self.rcon("clear @a")
            good = True
            for i, c in enumerate(self.all):
                for tool in tools(i) if callable(tools) else tools:
                    said = self.rcon("give %s %s" % (c.called, tool))
                    assert "<--[HERE]" not in said, said
            listen(self.all, 3 * TICK)
            for i, c in enumerate(self.all):  # Whoever just picked something up has it where a tool should be.
                good = good and len([s for s in c.slots.values() if s]) == len(tools(i) if callable(tools) else tools)
            if good:
                return
        print("someone always has something else too")


def listen(clients, seconds):
    """Reads for some time, and then whatever else is there, so that nobody's news is left for later."""
    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        ready = select.select([c.s for c in clients if not c.gone], [], [], max(left, 0))[0]
        for c in clients:
            if c.s in ready:
                c.read()
        if left <= 0 and not ready or left < -2:
            return


def both(sides, do):
    """Does something on both servers at once."""
    threads, bad = [], []
    def run(s):
        try:
            do(s)
        except BaseException as e:
            bad.append(e)
            raise
    for s in sides:
        threads.append(threading.Thread(target=run, args=(s,)))
        threads[-1].start()
    for t in threads:
        t.join()
    if bad:
        sys.exit(1)


def dig(what, at, number=0):
    return joined(0x24, varint(what) + spot(*at) + b"\1" + varint(number))


def hold(slot):
    return joined(0x2F, struct.pack(">h", slot))


def use(at, face=1, number=0, hand=0):
    return joined(0x38, varint(hand) + spot(*at) + varint(face) + struct.pack(">fff?", 0.5, 1.0 if face == 1 else 0.5, 0.5, False) + varint(number))


def halves(name, state):
    """What else belongs to a block that has two parts, and where that is."""
    facing = {"north": (0, 0, -1), "south": (0, 0, 1), "west": (-1, 0, 0), "east": (1, 0, 0)}
    if name.endswith("_bed"):
        by = 1 if state["part"] == "foot" else -1
        return tuple(d * by for d in facing[state["facing"]]), {**state, "part": "head" if by == 1 else "foot"}
    if state.get("half") in ("upper", "lower"):
        up = state["half"] == "lower"
        return (0, 1 if up else -1, 0), {**state, "half": "upper" if up else "lower"}


def write(name, state):
    return name + "[%s]" % ",".join("%s=%s" % p for p in state.items())


def quarry(sides, kinds, tools, rounds, r, key, seconds):
    """Breaks many blocks, all around everyone. Returns what came of each on both servers, by what `key` makes of it."""
    found = [collections.defaultdict(collections.Counter) for _ in sides]
    worn, alone, queue, end = [], set(), [], time.monotonic() + seconds
    for s in sides:
        for c in s.all:
            c.done = 0
    held, broken, spoiled = [], collections.defaultdict(list), collections.defaultdict(list)

    def compare_wear():
        """What each tool has been through since everyone was given new ones."""
        both(sides, lambda s: listen(s.all, 5 * TICK))
        for (i, slot), names in broken.items():
            a, b = ((s.all[i].slots.get(36 + slot) or (0, 0, 0))[2] for s in sides)
            if a != b and not spoiled[i, slot]:
                worn.append((held[slot], a, b, names))
        broken.clear()
        spoiled.clear()

    for turn in range(rounds):
        if time.monotonic() > end:
            break
        if turn % 12 == 0:
            compare_wear()
            r.shuffle(tools)
            held = tools[:9]
            both(sides, lambda s: s.arm([text(t) for t in held]))
        plan = []
        for i in range(len(sides[0].all)):
            slow = 0
            for by in AROUND:
                if not queue:
                    queue = list(kinds)
                    r.shuffle(queue)
                _, name, has = queue.pop()
                if name in SLOW:
                    if slow:
                        name, has = "stone", []
                    slow += 1
                plan.append((i, by, name, {k: r.choice(v) for k, v in has}, r.randrange(len(held))))
        plan.sort(key=lambda p: p[2] in SLOW)  # What takes longer comes last, since they only do one such thing at a time.
        there = [None, None]

        def go(s):
            s.clear()
            lines = []
            for i, by, name, state, _ in plan:
                x, y, z = (a + b for a, b in zip(s.all[i].at, by))
                lines.append("setblock %d %d %d %s" % (x, y - 1, z, "stone"))
                other = halves(name, state)
                if other:
                    lines.append("setblock %d %d %d %s" % (x + other[0][0], y + other[0][1], z + other[0][2], write(name, other[1])))
                lines.append("setblock %d %d %d %s" % (x, y, z, write(name, state)))
            for line in lines:
                s.rcon(line)
            listen(s.all, 12 * TICK)  # Water may run out of some, which breaks others.
            s.rcon("kill @e[type=!player]")
            s.rcon("kill @e[type=!player]")
            listen(s.all, 2 * TICK)
            there[sides.index(s)] = [s.all[i].blocks.get(tuple(a + b for a, b in zip(s.all[i].at, by))) for i, by, *_ in plan]
            for c in s.all:
                c.items, c.broke = {}, []
            for i, by, name, state, slot in plan:
                at = tuple(a + b for a, b in zip(s.all[i].at, by))
                s.all[i].send(hold(slot) + dig(0, at, turn + 1) + (dig(2, at, turn + 1) if name in SLOW else b""))
            wait(s.all, lambda: all(c.done >= turn + 1 for c in s.all))
            listen(s.all, (9 if any(p[2] in SLOW for p in plan) else 3) * TICK)

        both(sides, go)
        both(sides, lambda s: s.rcon("kill @e[type=!player]"))  # Before anyone picks them up.
        for n, s in enumerate(sides):
            lying = collections.defaultdict(list)
            for i, c in enumerate(s.all):
                for at, item in c.items.values():
                    near = min(AROUND, key=lambda by: sum(abs(a + b + 0.5 - w) for a, b, w in zip(c.at, by, at)))
                    if all(abs(a - w) < 7 for a, w in zip(c.at, at)):
                        lying[i, near].append(item)
            for (i, by, name, state, slot), *was in zip(plan, *there):
                if was[0] != was[1]:  # It broke by itself on one of them, which ours don't all do yet.
                    alone.add(name)
                    continue
                at = tuple(a + b for a, b in zip(s.all[i].at, by))
                c = s.all[i]
                heard = sorted(what for _, what, where, _ in {b[1:]: b for d in s.all if d is not c for b in d.broke}.values() if where == at) if len(s.all) > 1 else []
                result = tuple(sorted((ITEMS[it[1]], it[0], it[2] and repr(it[2])) if it != "more" and it else ("?",) for it in lying[i, by])), c.blocks.get(at), tuple(heard)
                found[n][key(name, state, held[slot])][result] += 1
        for (i, _, name, _, slot), *was in zip(plan, *there):
            (broken if was[0] == was[1] else spoiled)[i, slot].append(name)
    compare_wear()
    if alone:
        print("broke by themselves on one of them: " + " ".join(sorted(alone)))
    return found, worn


def differs(a, b):
    """How unlikely it is that two counts of outcomes come from the same odds, in standard deviations."""
    n, m = sum(a.values()), sum(b.values())
    total, free = 0, -1
    rare = [0, 0]
    bins = []
    for what in set(a) | set(b):
        if a[what] + b[what] < 10:
            rare[0] += a[what]
            rare[1] += b[what]
        else:
            bins.append((a[what], b[what]))
    for x, y in bins + [rare] * (sum(rare) > 0):
        for got, of in (x, n), (y, m):
            hope = (x + y) * of / (n + m)
            total += (got - hope) ** 2 / hope
        free += 1
    return 0 if free < 1 else ((total / free) ** (1 / 3) - (1 - 2 / (9 * free))) / math.sqrt(2 / (9 * free))


def drops(sides, a, r):
    kinds = [k for k in every_state() if not NOT.match(k[1]) and not re.fullmatch(LUCKY + "|tnt", k[1])]  # Some TNT goes off when it is dug.
    tools = TOOLS + MORE
    chancy = lambda name, state, tool: (name, tuple(sorted(state.items())), tool)
    found, worn = quarry(sides, kinds * 3, tools, a.rounds or 1000, r, chancy, a.seconds)
    odd = [k for k in found[0] if set(found[0][k]) != set(found[1][k])]
    if odd:  # Water that comes by and hoppers that were quicker make a difference now and then, but not twice.
        again, _ = quarry(sides, [(0, name, [(k, [v]) for k, v in state]) for name, state, _ in odd] + [(0, "stone", [])] * 8 * len(odd), sorted({k[2] for k in odd}), 48, r, chancy, 20)
        odd = [k for k in odd if k not in again[0] or set(again[0][k]) != set(again[1][k])]
    bad = collections.defaultdict(list)
    for k in odd:
        bad[k[0]].append((k, dict(found[0][k]), dict(found[1][k])))
    print("%d blocks broken on each, of %d kinds" % (sum(sum(c.values()) for c in found[0].values()), len({k[0] for k in found[0]})))
    for name, all in sorted(bad.items()):
        print("%-28s %3d of %3d  e.g. %s\n      ours    %s\n      vanilla %s" % (name, len(all), sum(k[0] == name for k in found[0]), all[0][0][1:], *all[0][1:]))
    for w in worn[:20]:
        print("worn out differently: %s by %d, and in vanilla by %d, with %s" % w)
    return len(bad) + len(worn)


def luck(sides, a, r):
    kinds = [k for k in every_state() if re.fullmatch(LUCKY, k[1]) and not NOT.match(k[1])]
    tools = ["stick", "diamond_pickaxe", "diamond_pickaxe:fortune:1", "diamond_pickaxe:fortune:3", "diamond_pickaxe:fortune:2", "shears", "diamond_hoe:fortune:4", "iron_pickaxe:unbreaking:3", "iron_pickaxe:unbreaking:1"]
    tell = {"age", "half", "berries", "layers", "south", "east"}
    found, worn = quarry(sides, kinds, tools, a.rounds or 1000, r, lambda name, state, tool: (name, tuple((k, v) for k, v in sorted(state.items()) if k in tell and k not in ("south", "east") and not (k == "age" and "vines" in name)), tool), a.seconds)
    bad, most = 0, 0
    for k in sorted(found[0]):
        x, y = (collections.Counter() for _ in range(2))
        for n, c in enumerate((x, y)):
            for (left, *_), many in found[n][k].items():
                c[left] += many
        by = differs(x, y)
        most = max(most, by)
        if by > 4.5:
            bad += 1
            print("%s\n      ours    %s\n      vanilla %s" % (k, dict(x), dict(y)))
    # Tools that last longer wear out by chance as well.
    wear = collections.defaultdict(lambda: [0, 0])
    for tool, x, y, _ in worn:
        wear[tool][0] += x
        wear[tool][1] += y
    print("%d blocks broken on each, %d kinds of outcomes, and the least likely is %.1f deviations off" % (sum(sum(c.values()) for c in found[0].values()), len(found[0]), most))
    for tool, (x, y) in wear.items():
        off = abs(x - y) / math.sqrt(max(x + y, 1))
        print("  wear of %s where it differed: %d, and %d in vanilla" % (tool, x, y))
        bad += off > 4.5 or ":unbreaking" not in tool
    return bad


def times(sides, a, r):
    kinds = [k for k in every_state() if not NOT.match(k[1])]
    bad = many = 0
    seen = collections.Counter()
    end = time.monotonic() + a.seconds
    again = []
    while time.monotonic() < end or again:
        cases = []
        for i in range(len(sides[0].all)):
            if again:
                cases.append(again.pop())
                continue
            _, name, has = r.choice(kinds)
            material = r.choice(("wooden", "stone", "iron", "golden", "diamond", "netherite"))
            tool = r.choice([material + "_" + r.choice(("pickaxe", "pickaxe", "shovel", "axe", "hoe", "sword"))] * 5 + ["shears", "stick", None])
            magic = {k: r.choice(v) for k, v in (("efficiency", (1, 2, 3, 4, 5)), ("haste", ())) if v and tool and r.random() < 0.5}
            damage = r.random() < 0.15 and tool and "_" in tool
            cases.append(dict(name=name, state={k: r.choice(v) for k, v in has}, tool=tool and text(":".join([tool] + [str(x) for m in magic.items() for x in m]), "max_damage=100,damage=99" if damage else None),
                              wet=r.random() < 0.3, air=r.random() < 0.25, helmet=r.random() < 0.3, how=r.choice(("late", "late", "late", "watch", "quit")), tries=0))
        result, there = [None, None], [None, None]

        def go(s):
            s.clear()
            s.rcon("clear @a")
            for c, k in zip(s.all, cases):
                x, y, z = c.at
                if k["tool"]:
                    s.rcon("give %s %s" % (c.called, k["tool"]))
                if k["helmet"]:
                    c.send(b"")
                    s.rcon("give %s turtle_helmet[enchantments={levels:{aqua_affinity:1}}]" % c.called)
                if k["wet"]:
                    for dy in 0, 1, 2:
                        for dx, dz in (1, 0), (-1, 0), (0, 1), (0, -1):
                            s.rcon("setblock %d %d %d glass" % (x + dx, y + dy, z + dz))
                    for dy in 0, 1, 2:
                        s.rcon("setblock %d %d %d water" % (x, y + dy, z))
                at = x, y, z + FAR
                s.rcon("setblock %d %d %d stone" % (x, y - 1, z + FAR))
                other = halves(k["name"], k["state"])
                if other:
                    s.rcon("setblock %d %d %d %s" % (at[0] + other[0][0], at[1] + other[0][1], at[2] + other[0][2], write(k["name"], other[1])))
                s.rcon("setblock %d %d %d %s" % (*at, write(k["name"], k["state"])))
                if k["air"]:
                    s.rcon("setblock %d %d %d air" % (x, y - 1, z))
                c.send(hold(0) + (joined(0x0E, b"\0" + varint(0) + struct.pack(">hb", 36 if not k["tool"] else 37, 0) + varint(1) + b"\0\0") if k["helmet"] else b""))  # Puts it on.
            listen(s.all, 6 * TICK)
            s.rcon("kill @e[type=!player]")
            listen(s.all, 2 * TICK)
            for c in s.all:
                c.items, c.broke, c.cracks, c.events = {}, [], [], []
            there[sides.index(s)] = [c.blocks.get((c.at[0], c.at[1], c.at[2] + FAR)) for c in s.all]
            for c, k in zip(s.all, cases):
                at = c.at[0], c.at[1], c.at[2] + FAR
                k.setdefault("began", {})[s] = time.monotonic()
                c.send(dig(0, at) + (dig(2, at) if k["how"] == "late" else b""))
            listen(s.all, a.longest)
            for c, k in zip(s.all, cases):
                if k["how"] != "late":
                    c.send(dig(1 if k["how"] == "quit" else 2, (c.at[0], c.at[1], c.at[2] + FAR)))
            listen(s.all, 3 * TICK)
            out = []
            for i, (c, k) in enumerate(zip(s.all, cases)):
                at, t = (c.at[0], c.at[1], c.at[2] + FAR), k["began"][s]
                beside = s.all[i ^ 1]
                cracks = [(round((when - t) / TICK, 1), stage) for when, who, where, stage in beside.cracks if who == c.number and where == at]
                own = [1 for _, who, *_ in c.cracks if who == c.number]
                broke = [round((when - t) / TICK, 1) for when, what, where, _ in beside.broke if where == at and what == 2001]
                events = [e for _, who, e in beside.events if who == c.number]
                left = sorted((ITEMS[it[1]], it[0]) if it and it != "more" else "?" for w, it in c.items.values() if all(abs(p + 0.5 - q) < 3 for p, q in zip(at, w)))
                out.append((cracks, len(own), broke, events, (c.slots.get(36) or (0, 0, 0))[1:], left))
            result[sides.index(s)] = out

        both(sides, go)
        for k, x, y, v, w in zip(cases, *result, *there):
            if v != w:  # It broke by itself on one of them, which ours don't all do yet.
                continue
            many += 1
            seen[k["how"]] += 1
            seen["breaks"] += bool(x[2])
            near = lambda p, q: len(p) == len(q) and all(abs(v - w) <= 1.6 for v, w in zip(p, q))
            # A crack that came just before the end was cut off may be missing on one of them.
            n = min(len(x[0]), len(y[0]))
            cut = lambda z: [c for c in z if k["how"] == "late" or c[0] < a.longest / TICK - 2 or c[1] < 0]
            cx, cy = cut(x[0]), cut(y[0])
            good = [s for _, s in cx] == [s for _, s in cy] and near([t for t, _ in cx], [t for t, _ in cy]) and x[1] == y[1] and x[3:5] == y[3:5]
            late = x[2] + y[2]
            good = good and (near(x[2], y[2]) or (late and min(late) > a.longest / TICK - 2))
            if not good:
                if k["tries"] < 1:
                    k["tries"] += 1
                    k["first"] = x, y
                    again.append({q: v for q, v in k.items() if q != "began"})
                    continue
                bad += 1
                print("%s\n      ours    %s\n      vanilla %s" % ({q: v for q, v in k.items() if q not in ("began", "first", "tries")}, x, y))
    print("%d broken or tried on each: %s" % (many, dict(seen)))
    return bad


def uses(sides, a, r):
    """Each is an item, what it is used on, and what else is to be seen of it."""
    places = "stone oak_log oak_slab dirt torch redstone oak_sign oak_door white_bed chest hopper string rail oak_fence sand glass candle snow lantern ladder redstone_ore deepslate_redstone_ore".split()
    cases = [("survival", i, r.choice(("stone", "grass_block", "oak_planks")), "use") for i in places]
    cases += [("survival", "flint_and_steel", "tnt", "use"), ("survival", "flint_and_steel[damage=63]", "tnt", "use"), ("survival", "fire_charge 5", "tnt", "use"), ("survival", "flint_and_steel[enchantments={levels:{unbreaking:255}}]", "tnt", "use"),
              ("survival", "red_dye 3", "oak_sign", "use"), ("survival", "glow_ink_sac 3", "oak_sign", "use"), ("survival", "honeycomb 3", "oak_sign", "use"), ("survival", "candle 3", "cake", "use"), ("adventure", "candle 3", "cake", "use"),
              ("survival", "stone 3", "redstone_ore[lit=false]", "use"), ("survival", "stick", "redstone_ore[lit=false]", "use"), ("survival", "stick", "redstone_ore[lit=false]", "dig"), ("adventure", "stick", "deepslate_redstone_ore[lit=false]", "dig"),
              ("survival", "stick", "tnt[unstable=true]", "dig"), ("creative", "stick", "tnt[unstable=true]", "dig"), ("survival", "shears", "note_block", "touch"), ("adventure", "shears", "note_block", "touch"), ("survival", "shears", "tripwire", "dig")]
    for mode in "adventure", "survival", "creative":
        for can in "can_break={blocks:dirt}", "can_break={blocks:\"#minecraft:dirt\"}", "can_break={blocks:[stone,grass_block],show_in_tooltip:false}", "can_break={blocks:grass_block,state:{snowy:\"false\"}}", "can_break={blocks:grass_block,state:{snowy:\"true\"}}", "can_break={predicates:[{blocks:sand},{state:{snowy:\"false\"}}]}", "can_break={blocks:sand}":
            cases.append((mode, "iron_shovel[%s]" % can, "grass_block", "break"))
            cases.append((mode, "stone[%s] 9" % can.replace("break", "place_on"), "grass_block", "use"))
    for tool in "diamond_sword", "trident", "mace", "debug_stick", "iron_axe":
        for mode in "survival", "creative":
            cases.append((mode, tool, r.choice(("torch", "redstone_wire", "dandelion")), "dig"))
    for name in "ice", "packed_ice", "frosted_ice":
        for tool in "iron_pickaxe", "iron_pickaxe[enchantments={levels:{silk_touch:1}}]":
            cases.append(("survival", tool, name, "break"))
    bad = 0
    for start in range(0, len(cases), len(sides[0].all)):
        now = cases[start:start + len(sides[0].all)]
        result = [None, None]

        def go(s):
            s.clear()
            s.rcon("clear @a")
            s.rcon("gamerule doTileDrops true")
            for c, (mode, item, on, how) in zip(s.all, now):
                x, y, z = c.at
                for dx in range(-1, 2):
                    s.rcon("setblock %d %d %d stone" % (x + dx, y - 1, z + FAR))
                s.rcon("setblock %d %d %d %s" % (x, y, z + FAR, on))
                s.rcon("gamemode %s %s" % (mode, c.called))
                s.rcon("give %s %s" % (c.called, item))
                c.send(hold(0))
            listen(s.all, 4 * TICK)
            s.rcon("kill @e[type=!player]")
            listen(s.all, 2 * TICK)
            for c in s.all:
                c.items, c.events, c.broke = {}, [], []
            for c, (mode, item, on, how) in zip(s.all, now):
                at = c.at[0], c.at[1], c.at[2] + FAR
                c.send(use(at, number=1) if how == "use" else dig(0, at, 1) + (dig(2, at, 2) if how == "break" else b""))
            listen(s.all, (30 if any(n[3] == "break" for n in now) else 5) * TICK)
            result[sides.index(s)] = [({by: b for at, b in c.blocks.items() if b and max(map(abs, by := tuple(p - q for p, q in zip(at, (c.at[0], c.at[1] + 1, c.at[2] + FAR))))) < 2}, c.slots.get(36), sorted((ITEMS[it[1]], it[0]) if it and it != "more" else "?" for w, it in c.items.values() if all(abs(p + 0.5 - q) < 3 for p, q in zip((c.at[0], c.at[1], c.at[2] + FAR), w))),
                                       sorted(e for _, who, e in s.all[i ^ 1].events if who == c.number), sorted({(b[1], b[3]) for b in s.all[i ^ 1].broke if b[2][2] == c.at[2] + FAR and abs(b[2][0] - c.at[0]) < 3})) for i, c in enumerate(s.all[:len(now)])]
            s.rcon("gamemode survival @a")
            for c in s.all:
                c.blocks = {}

        both(sides, go)
        for k, x, y in zip(now, *result):
            if x != y:
                bad += 1
                print("%s\n      ours    %s\n      vanilla %s" % (k, x, y))
    print("%d things tried on each" % len(cases))
    return bad


# What doesn't stay as it was put there, or does something by itself. Some of it is fine to aim at, but not to compare.
RESTLESS = re.compile("(.*air|water|lava|bubble_column|moving_piston|piston_head|.*fire|.*portal|end_gateway|.*command_block|jigsaw|structure_.*|dragon_egg|.*anvil|sand|red_sand|gravel|.*concrete_powder|suspicious_.*|spawner|trial_spawner|vault|tnt"
                      "|observer|.*piston|.*sculk.*|.*spawn.*|.*coral.*|frosted_ice|sponge|crafter|bell|.*vines.*|kelp.*|end_portal_frame|detector_rail|.*_leaves|.*_bed|.*_door)$")
# What ours doesn't break by itself yet when nothing holds it, or what doesn't flow or change as it would. It is aimed at on its own, and what becomes of it isn't compared.
UNFIT = re.compile("(sugar_cane|chorus_.*|bamboo|bamboo_sapling|scaffolding|pointed_dripstone|lava|.*_sapling|sweet_berry_bush|big_dripleaf.*|brewing_stand|lightning_rod|.*_head|.*_skull|mangrove_propagule|cactus|tall_seagrass|.*banner|dirt_path|farmland|carrots|potatoes|wheat|beetroots|nether_wart|cocoa|(attached_)?(melon|pumpkin)_stem|(pitcher|torchflower)_crop|vine|lily_pad)$")
# Clicking on these does something that ours doesn't do yet.
ASKS = re.compile("(light|potted_.*|cave_vines.*|sweet_berry_bush|flower_pot|decorated_pot|.*cauldron|cartography_table|.*anvil|grindstone|stonecutter|loom|smithing_table|enchanting_table|beacon|brewing_stand|lectern|bell|crafter|composter|.*command_block)$")
POURS = {210, 214, 216, 219, 220, 245, 577}  # Sounds of buckets, and of candles and fires that go out.
SHELF = [(x, y, z) for x in range(-2, 3) for y in range(0, 4) for z in range(-2, 3) if (x, z) != (0, 0) or y == 3]


def buckets(sides, a, r):
    """Half of them do it, and the others stand near to hear it."""
    kinds = [k for k in every_state() if not RESTLESS.match(k[1])]
    wet = [k for k in kinds if "waterlogged" in dict(k[2])]
    plants = [k for k in kinds if re.match("(.*grass|fern|.*tulip|poppy|dandelion|bamboo.*|kelp.*|.*flower|.*vines.*|pointed_dripstone|mangrove_propagule|.*rose|scaffolding|powder_snow|light|barrier|.*shulker_box|hopper|cauldron|composter|snow)$", k[1])]
    for s in sides:
        s.rcon("gamerule randomTickSpeed 0")
        for c, d in zip(s.all[::2], s.all[1::2]):
            d.at = c.at[0] + 9, c.at[1], c.at[2]
    both(sides, lambda s: s.stand())
    unfit = {n for first, name, has in every_state() if UNFIT.match(name) for n in range(first, first + math.prod(len(v) for _, v in has))}
    bad, tried, worked, end, again, turn = [], 0, 0, time.monotonic() + a.seconds, [], 0

    def scene():
        some = []
        few = r.choice((1, 1, 3, 8, 20))
        for by in r.sample(SHELF, few):
            kind = r.random()
            if kind < 0.25:
                some.append((by, "lava" if few == 1 and r.random() < 0.3 else "water"))
                continue
            _, name, has = r.choice([k for k in (wet if kind < 0.5 else plants if kind < 0.75 else kinds) if few == 1 or not UNFIT.match(k[1])])
            some.append((by, write(name, {k: r.choice(v) for k, v in has}) if has else name))
        at = r.choice(some)[0] if r.random() < 0.85 else r.choice(SHELF)
        x, y, z = (b + r.uniform(0.02, 0.98) - e for b, e in zip(at, (0.5, 1.62, 0.5)))
        where = r.uniform(-0.19, 0.19), r.uniform(-0.19, 0.19)
        x, z = x - where[0], z - where[1]
        mode = r.choice(("survival", "survival", "survival", "creative", "creative", "adventure"))
        item = r.choice(("bucket", "bucket", "bucket 3", "water_bucket", "water_bucket", "water_bucket", "powder_snow_bucket"))
        if mode == "adventure" and r.random() < 0.7:
            name, *many = item.split()
            item = " ".join(["%s[can_place_on={blocks:[%s]}]" % (name, ",".join(sorted({n.split("[")[0] for _, n in some})))] + many)
        return some, where, -math.degrees(math.atan2(x, z)), -math.degrees(math.atan2(y, math.hypot(x, z))), mode, item, r.random() < 0.1, r.randrange(6), r.choice([by for by, n in some if not ASKS.match(n.split("[")[0])] or [(0, -1, 2)])

    while time.monotonic() < end or again:
        actors = len(sides[0].all) // 2
        now = [again.pop() if again else (scene(), False) for _ in range(actors)]
        turn += 1
        result = [None, None]

        def go(s):
            s.rcon("gamerule doTileDrops false")
            for c in s.all[::2]:  # Clicking with powder snow may have opened something.
                c.send(joined(0x0F, b"\0"))
            lines, last = [], ["kill @e[type=!player]"] * 2 + ["clear @a"]
            for c, ((_, where, yaw, pitch, mode, item, full, _, _), _) in zip(s.all[::2], now):
                x, y, z = c.at
                lines += ["fill %d %d %d %d %d %d air" % (x - 6, y - 4, z - 6, x + 6, y + 8, z + 6)] * 2 + ["fill %d %d %d %d %d %d stone" % (x - 2, y - 1, z - 2, x + 2, y - 1, z + 2)]
                lines += ["gamemode %s %s" % (mode, c.called), "tp %s %r %d %r %r %r" % (c.called, x + 0.5 + where[0], y, z + 0.5 + where[1], yaw, pitch)]
                last += ["give %s %s" % (c.called, item)] + ["give %s stick 2240" % c.called] * full
            for line in lines + last:
                s.rcon(line)
            listen(s.all, 3 * TICK)
            for c in s.all:
                c.send(b"".join(c.confirm) + hold(0))
                c.confirm = []
            s.rcon("gamerule doTileDrops true")
            listen(s.all, 1 * TICK)
            for c in s.all:
                c.items, c.broke, c.noises = {}, [], []
            out = []
            # A few at a time, and quickly: once water flows, it depends on the time what is still there.
            few = list(zip(s.all[::2], s.all[1::2], now))
            for start in range(0, len(few), 4):
                for c, d, ((some, *_), _) in few[start:start + 4]:
                    for by, name in some:
                        s.rcon("setblock %d %d %d %s" % (*(p + q for p, q in zip(c.at, by)), name))
                for c, d, ((_, _, yaw, pitch, _, item, _, face, on), _) in few[start:start + 4]:
                    d.noises = []
                    c.send(use(tuple(p + q for p, q in zip(c.at, on)), face, turn) if item.startswith("powder") else joined(0x39, varint(0) + varint(turn) + struct.pack(">ff", yaw, pitch)))
                listen(s.all, 2.5 * TICK)
                for c, d, ((some, *_), _) in few[start:start + 4]:
                    left = {by for by, name in some if UNFIT.match(name.split("[")[0])}
                    near = lambda at: max(abs(at[0] - c.at[0]), abs(at[2] - c.at[2])) < 4 and -1 <= at[1] - c.at[1] < 6
                    out.append(({tuple(p - q for p, q in zip(at, c.at)): b for at, b in c.blocks.items() if b and near(at) and not 81 <= b <= 95 and not 97 <= b <= 111 and tuple(p - q for p, q in zip(at, c.at)) not in left},
                                sorted((k, v) for k, v in c.slots.items() if v and 9 <= k <= 45),
                                sorted((ITEMS[it[1]], it[0]) for at, it in c.items.values() if it and it != "more" and ITEMS[it[1]] not in ("wheat_seeds", "stick") and near(at) and not UNFIT.match(ITEMS[it[1]])),
                                sorted((n, v, x / 8 - c.at[0], y / 8 - c.at[1], z / 8 - c.at[2], round(l, 3), round(p, 3)) for n, v, x, y, z, l, p in d.noises if n in POURS and near((x / 8, y / 8, z / 8))),
                                sorted((b[1], b[3]) for b in d.broke if near(b[2]) and b[1] == 2001 and b[3] not in unfit)))
            result[sides.index(s)] = out

        both(sides, go)
        for (what, twice), x, y in zip(now, *result):
            tried += not twice
            worked += not twice and bool(y[3])
            if x != y:
                if twice:
                    bad.append(what)
                    print("%s\n      ours    %s\n      vanilla %s" % (what, *([{at: b for at, b in m[0].items() if n[0].get(at) != b}] + [p if p != q else "the same" for p, q in zip(m[1:], n[1:])] for m, n in ((x, y), (y, x)))))
                else:
                    again.append((what, True))
    for s in sides:
        for c in s.all:
            c.blocks = {}
    print("%d clicks with a bucket on each, and %d of them did something" % (tried, worked))
    return len(bad)


def main():
    p = argparse.ArgumentParser()
    for n in "port", "rcon", "vanilla", "vanilla_rcon":
        p.add_argument(n, type=int)
    p.add_argument("password")
    p.add_argument("--part", default="drops", choices=("drops", "luck", "times", "uses", "buckets"))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--rounds", type=int, default=0)
    p.add_argument("--seconds", type=float, default=50)
    p.add_argument("--longest", type=float, default=4.5, help="how long to wait for a block to break")
    p.add_argument("--players", type=int, default=8)
    a = p.parse_args()
    sides, threads = [None, None], []
    for i, ports in enumerate(((a.port, a.rcon), (a.vanilla, a.vanilla_rcon))):
        def start(i=i, ports=ports):
            sides[i] = Side(*ports, a.password, a.players)
        threads.append(threading.Thread(target=start))
        threads[-1].start()
    for t in threads:
        t.join()
    assert all(sides)
    bad = {"drops": drops, "luck": luck, "times": times, "uses": uses, "buckets": buckets}[a.part](sides, a, random.Random(a.seed))
    both(sides, lambda s: s.leave())
    for s in sides:
        s.rcon("gamerule doTileDrops false")
        assert not any(c.gone for c in s.all), "someone was thrown out"
    print("No differences" if not bad else "%d differences" % bad)
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
