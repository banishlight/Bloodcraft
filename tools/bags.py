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
OWN = 0x12, 0x13, 0x15, 0x33, 0x53
TAKEN = 0x6F
OTHERS = 0x01, 0x08, 0x1F, 0x42, 0x58, 0x5B, 0x68, 0x6F, 0x75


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
        self.slots, self.state, self.crafts, self.window, self.top = {}, 0, (), 0, 45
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
            if window == 0:
                self.crafts, all[0] = all[0], ()
            self.slots, self.top = dict(enumerate(all)), len(all) - 1
            self.own.append(("everything", window, self.state, all, read_item(p)))
        elif kind == 0x15:
            window, state, slot = struct.unpack(">b", p.recv(1))[0], p.varint(), struct.unpack(">h", p.recv(2))[0]
            it = read_item(p)
            if window == 0 and slot == 0:
                self.crafts, it = it, ()  # Ours knows no recipes yet.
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
    if kind in (2, 5) and slot < 0 or p.crafts and slot == 0 and not p.window:
        slot = 9  # Vanilla fails at the first, and no client sends them. The other takes what ours can't craft.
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
    a = a.parse_args()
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
    counts, bad, crafted = collections.Counter(), 0, 0
    for step in range(a.steps):
        for i, p in enumerate(pairs):
            if not p.both or a.stores and step % 2 != i % 2:  # Two never touch the same chest in the same tick, when either may be first.
                continue
            what = act(p.r, p.both[1], p.mode, p.store)
            p.log.append(what)
            counts[what.split()[0] if isinstance(what, str) else hex(what[2])] += 1
            if isinstance(what, str):
                if what.startswith("gamemode"):
                    p.mode = what.split()[1]
                both(what % p.name)
            else:
                for c in p.both:
                    c.send(what)
        pump(clients, time.monotonic() + 4 * TICK)  # What players are able to do is told every other tick, and that after they changed.
        for p in pairs:
            if not p.both:
                continue
            ours, vanilla = p.both
            if vanilla.crafts:  # Ours knows no recipes yet, and has nothing to tell of them.
                p.both, crafted = [], crafted + 1
                continue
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
    print("%d of %d players were told something else. They did %s" % (bad, len(pairs), dict(counts)) + " and %d crafted something." % crafted)
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
