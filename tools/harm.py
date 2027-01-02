#!/usr/bin/env python3
"""Hurts, feeds and kills the same players on Bloodcraft and on a real vanilla 1.21 server, and compares all that they see of it.

usage: python3 tools/harm.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--part PART] [--seed N] [--seconds N]

--part falls   falling from all heights onto all kinds of blocks, with all sorts of boots
--part harms   /damage with everything there is, several times in a row, with armor and magic
--part blocks  cactus, magma, campfires, being buried, under water, and below the world
--part deaths  dying and coming back: at a bed, at the spawn point, with and without keepInventory, and what is left behind
--part meals   everything that can be eaten, and what is put on with a click; hunger, healing and starving
--part fights  two players with all sorts of weapons, armor and shields
--part blasts  TNT next to someone, lit by someone or by nobody
--part wisdom  experience: commands, blocks that have some, and what mending does with it

Players come in pairs, far from the others: one it happens to, and one who watches or does it. Both servers must be on this machine, with --online no
and RCON turned on. docs/ticking.md says how to set up the vanilla one.
"""
import argparse, collections, difflib, math, os, random, re, struct, sys, threading, time, zlib

from bags import NAMES, read_item
from compare import Client, Fields, Rcon, every_state, read_nbt, spot, spot_of, wait
from mine import both, dig, hold, listen, use, write
from ping import joined, varint

ITEMS = re.findall(r'"([^"]+)"', NAMES)
HIGH = 180
TICK = 0.05
WIDE = 48
PAIRS = 8
HEARS = {0x02, 0x03, 0x17, 0x1A, 0x1F, 0x20, 0x22, 0x24, 0x29, 0x38, 0x3A, 0x3B, 0x3C, 0x42, 0x47, 0x58, 0x5A, 0x5B, 0x5C, 0x5D, 0x67, 0x68, 0x6C, 0x6F, 0x01, 0x75, 0x15, 0x13, 0x40}
EATING = {576, 575}  # Louder or not, by chance.
LOOKS = {0: "flags", 1: "air", 6: "pose", 8: "using", 9: "health", 15: "extra", 16: "score"}


def float_of(p):
    return round(struct.unpack(">f", p.recv(4))[0], 3)


def words(nbt):
    """A message without what only the mouse shows, apart from what that is about."""
    if isinstance(nbt, str):
        return nbt
    out = nbt.get("translate") or nbt.get("text", nbt.get("", None))
    if out is None:
        out = "<%s>" % " ".join(sorted("%s:%s" % (k, v) for k, v in nbt.items() if k not in ("extra", "hoverEvent")))
    if "with" in nbt:
        out += "(%s)" % ", ".join(words(w) for w in nbt["with"])
    if "hoverEvent" in nbt:
        out += "{%s}" % nbt["hoverEvent"].get("action", "?")
    return out + "".join(words(e) for e in nbt.get("extra", []))


class Fighter(Client):
    """Writes down what it is told that has to do with the two of them."""

    def __init__(self, port, name, seat):
        super().__init__(port, name)
        self.called, self.seat = name, seat
        self.log, self.begun, self.names, self.orbs, self.kinds_of, self.food = [], None, {}, {}, {}, (20.0, 20, 5.0)
        self.slots, self.dead, self.back = {}, False, 0
        self.at = self.home = (seat // 2 % 4 * WIDE + 8 + seat % 2 * 3, HIGH, seat // 8 * WIDE + 8)
        self.number = None

    def who(self, number):
        if number == self.number:
            return "me"
        if number == self.mate.number:
            return "mate"
        return self.names.get(number, "someone")

    def near(self, x, y, z):
        return abs(x - self.home[0]) < 20 and abs(z - self.home[2]) < 20

    def note(self, *what):
        if self.begun is not None:
            self.log.append((round((time.monotonic() - self.begun) / TICK, 1), what))

    def take(self, data):
        if self.phase != "play":
            return super().take(data)
        p = Fields(data)
        size = p.varint()
        if size > 20000:
            self.count += 1
            return
        if size:
            p = Fields(zlib.decompress(data[p.at:]))
        kind = p.varint()
        if kind not in HEARS:
            return super().take(data)
        self.hear(kind, p, data)

    def hear(self, kind, p, data):
        if kind == 0x01:
            number, _, what = p.varint(), p.recv(16), p.varint()
            where = struct.unpack(">ddd", p.recv(24))
            if self.near(*where):
                self.kinds_of[number] = what
                if what == 106:
                    self.names[number] = "tnt"
                    self.note("tnt comes")
                elif what == 128:
                    self.note("comes", self.who(number), *(round(w, 2) for w in where))
        elif kind == 0x02:
            number, where, much = p.varint(), struct.unpack(">ddd", p.recv(24)), struct.unpack(">h", p.recv(2))[0]
            if self.near(*where):
                self.orbs[number] = much
                self.note("orb", much)
        elif kind == 0x03:
            who, how = self.who(p.varint()), p.recv(1)[0]
            if who != "someone":
                self.note("does", who, how)
        elif kind == 0x17:
            self.note("waits", ITEMS[p.varint()], p.varint())
        elif kind == 0x1A:
            who, how, cause, direct = self.who(p.varint()), p.varint(), p.varint(), p.varint()
            place = struct.unpack(">ddd", p.recv(24)) if p.recv(1)[0] else None
            if who != "someone":
                self.note("aches", who, how, cause and self.who(cause - 1), direct and self.who(direct - 1), place)
        elif kind == 0x1F:
            who, what = self.who(struct.unpack(">i", p.recv(4))[0]), p.recv(1)[0]
            if who in ("me", "mate"):
                self.note("event", who, what)
        elif kind == 0x20:
            where = struct.unpack(">ddd", p.recv(24))
            if self.near(*where):
                self.note("bang", tuple(round(v, 1) for v in where))
        elif kind == 0x22:
            self.note("game", p.recv(1)[0], float_of(p))
        elif kind == 0x24:
            who = self.who(p.varint())
            if who != "someone":
                self.note("turns", who, round(float_of(p), 1))
        elif kind == 0x29:
            p.recv(1)
            where = struct.unpack(">ddd", p.recv(24))
            if self.near(*where):
                spread, many = struct.unpack(">ffff", p.recv(16)), struct.unpack(">i", p.recv(4))[0]
                kind = p.data[p.at:].hex()
                if kind in ("03", "40"):  # Bubbles pop anywhere in a block.
                    where = [math.floor(w) for w in where]
                self.note("sparks", tuple(round(w, 1) for w in where), tuple(round(s, 3) for s in spread), many, kind)
        elif kind == 0x38:
            self.note("able", p.data[p.at:].hex())
        elif kind == 0x3A:
            self.note("fight ends", p.varint())
        elif kind == 0x3B:
            self.note("fight begins")
        elif kind == 0x3C:
            self.note("dies", self.who(p.varint()), words(read_nbt(p)))
            self.dead = True
        elif kind == 0x42:
            for _ in range(p.varint()):
                number = p.varint()
                if self.who(number) != "someone":
                    self.note("goes", self.who(number))
                self.orbs.pop(number, None)
        elif kind == 0x47:
            self.back += 1
            self.dead = False
            # Without what the seed is, and whether the world is flat.
            self.note("back", (p.data[p.at:p.at + 21] + p.data[p.at + 29:p.at + 32] + p.data[p.at + 33:]).hex())
        elif kind == 0x58:
            number = p.varint()
            who = self.who(number)
            if self.kinds_of.get(number) == 58 and p.recv(1)[0] == 8 and p.varint() == 7:
                try:
                    it = read_item(p)
                    self.note("lies", it and (ITEMS[it[1]], it[0], repr(it[2])))
                except ValueError:
                    self.note("lies", "something")
            elif who in ("me", "mate"):
                while (what := p.recv(1)[0]) != 255:
                    how = p.varint()
                    if how not in (0, 1, 3, 8, 21):
                        self.note("looks", who, what, "?")
                        break
                    value = float_of(p) if how == 3 else p.recv(1)[0] if how in (0, 8) else p.varint()
                    self.note("looks", who, LOOKS.get(what, what), value)
        elif kind == 0x5A:
            who, speed = self.who(p.varint()), struct.unpack(">hhh", p.recv(6))
            if who in ("me", "mate"):
                self.note("flies", who, *speed)
        elif kind == 0x5B:
            who = self.who(p.varint())
            if who == "mate":
                more = True
                while more:
                    slot = p.recv(1)[0]
                    more = slot > 127
                    try:
                        it = read_item(p)
                    except ValueError:
                        self.note("wears", slot & 127, "something")
                        break
                    self.note("wears", slot & 127, it and (ITEMS[it[1]], it[0], repr(it[2])))
        elif kind == 0x5C:
            part, level, total = float_of(p), p.varint(), p.varint()
            self.note("knows", level, round(part, 2), total)
        elif kind == 0x5D:
            self.food = float_of(p), p.varint(), float_of(p)
            self.dead = self.dead or self.food[0] <= 0  # They may have left like that the last time.
            self.note("has", *self.food)
        elif kind == 0x67:
            self.note("sound of something", p.data[p.at:-8].hex())
        elif kind == 0x68:
            sound, group = p.varint(), p.varint()
            x, y, z, loud, pitch = struct.unpack(">iiiff", p.recv(20))
            if self.near(x / 8, y / 8, z / 8):
                if round(loud, 2) == 0.15 and group == 7:  # Footsteps, which ours doesn't have yet.
                    return
                if sound in EATING:
                    loud = 0
                self.note("sound", sound, group, (round(x / 8), round(y / 8), round(z / 8)), round(loud, 2), 0)
        elif kind == 0x6C:
            text = words(read_nbt(p))
            if re.search(r"\b(%s|%s)\b" % (self.called, self.mate.called), text):
                self.note("reads", text)
        elif kind == 0x6F:
            what, who, many = p.varint(), self.who(p.varint()), p.varint()
            if who != "someone":
                self.note("takes", who, "orb" if what in self.orbs else "something", many)
        elif kind == 0x75:
            number = p.varint()
            if self.who(number) in ("me", "mate"):
                for _ in range(p.varint()):
                    what, usual = p.varint(), round(struct.unpack(">d", p.recv(8))[0], 4)
                    self.note("can", self.who(number), what, usual, sorted((p.recv(p.varint()).decode(), round(struct.unpack(">d", p.recv(8))[0], 4), p.recv(1)[0]) for _ in range(p.varint())))
        elif kind in (0x13, 0x15):
            p.recv(1), p.varint()
            places = range(p.varint()) if kind == 0x13 else [struct.unpack(">h", p.recv(2))[0]]
            for slot in places:
                try:
                    it = read_item(p)
                except ValueError:
                    it = "something"
                    self.slots[slot] = it
                    break
                it = it and (ITEMS[it[1]], it[0], repr(it[2]))
                if self.slots.get(slot, ()) != it:
                    self.note("gets", slot, it)
                self.slots[slot] = it
        elif kind == 0x40:
            where = struct.unpack(">dddffb", p.recv(33))
            self.heard.append(("go",) + where)
            old = self.at
            self.at = tuple(w + o if where[5] >> i & 1 else w for i, (w, o) in enumerate(zip(where[:3], old)))
            self.place = self.at
            self.note("put", *(round(w, 2) for w in where[:5]), where[5])
            self.send(joined(0, varint(p.varint())) + self.stay(True))
            if self.begun is None:  # Those who come back where a command said are a bit above the ground, and would float.
                self.at = self.at[0], float(HIGH), self.at[2]

    def stay(self, ground):
        return joined(0x1B, struct.pack(">dddff?", *self.at, 0, 0, ground))

    def go(self, x, y, z, ground):
        self.at = x, y, z
        self.send(joined(0x1A, struct.pack(">ddd?", x, y, z, ground)))


class Side:
    def __init__(self, port, rcon_port, password):
        self.rcon, self.name = Rcon(rcon_port, password), "the server at %d" % port
        for line in ("gamerule doTileDrops true", "gamerule randomTickSpeed 0", "gamerule doMobSpawning false", "gamerule announceAdvancements false", "gamerule sendCommandFeedback false", "gamerule spawnRadius 0", "gamerule keepInventory true",
                     "gamerule doImmediateRespawn false", "gamerule naturalRegeneration true", "gamerule showDeathMessages true", "time set 6000", "gamerule doDaylightCycle false", "gamerule fallDamage true", "gamerule drowningDamage true", "gamerule fireDamage true", "gamerule freezeDamage true", "gamerule doEntityDrops true", "gamerule tntExplosionDropDecay false", "gamerule blockExplosionDropDecay true", "difficulty normal", "kill @e[type=!player]",
                     "fill -1 %d -1 1 %d 1 stone" % (HIGH - 1, HIGH - 1), "setworldspawn 0 %d 0" % HIGH):
            self.rcon(line)
        self.all = []
        for i in range(PAIRS * 2):
            c = Fighter(port, "F%d" % i, i)
            self.all.append(c)
            if i % 2:
                c.mate, c.mate.mate = self.all[i - 1], c
            else:
                c.mate = c
            wait(self.all, lambda: c.phase == "play" and c.place)
        for c in self.all:
            self.rcon("gamemode creative " + c.called)
            self.floor(c)
            self.rcon("tp %s %.1f %d %.1f" % (c.called, c.home[0] + 0.5, HIGH, c.home[2] + 0.5))
        for _ in range(10):
            listen(self.all, 0.2)
            for c in self.all:
                c.send(c.stay(True))

    def floor(self, c):
        x, y, z = c.home
        if c.seat % 2 == 0:
            self.rcon("fill %d %d %d %d %d %d air" % (x - 5, y - 3, z - 5, x + 8, y + 12, z + 5))
            self.rcon("fill %d %d %d %d %d %d air" % (x - 5, y + 13, z - 5, x + 8, y + 30, z + 5))
            self.rcon("fill %d %d %d %d %d %d air" % (x - 5, y + 31, z - 5, x + 8, y + 46, z + 5))
            self.rcon("fill %d %d %d %d %d %d stone" % (x - 5, y - 1, z - 5, x + 8, y - 1, z + 5))

    def until(self, done):
        end = time.monotonic() + 10
        while not all(done(c) for c in self.all):
            listen(self.all, TICK)
            assert time.monotonic() < end, "%s waits for %s" % (self.name, [(c.called, c.gone, c.dead, c.food, c.heard[-2:], c.log[-3:]) for c in self.all if not done(c)])

    def renew(self, rules):
        """Everyone dies and comes back, which makes them as good as new."""
        for c in self.all:
            c.begun = None
        # Otherwise they keep their score, which vanilla even saves.
        self.rcon("gamerule keepInventory false")
        self.rcon("gamerule doTileDrops false")
        self.rcon("gamemode survival @a")
        for c in self.all:
            self.floor(c)
            self.rcon("spawnpoint %s %d %d %d" % (c.called, *c.home))
        self.rcon("gamerule doTileDrops true")
        self.rcon("clear @a")
        self.rcon("xp set @a 0")
        self.rcon("xp set @a 0 levels")
        self.rcon("kill @a")
        self.rcon("kill @e[type=!player]")
        self.until(lambda c: c.dead)
        was = {c: c.back for c in self.all}
        for c in self.all:
            c.send(joined(9, varint(0)))
        self.until(lambda c: c.back > was[c])
        self.rcon("gamerule keepInventory true")
        for line in rules:
            self.rcon(line)
        listen(self.all, 2 * TICK)


def fall_path(height):
    """How a client falls, tick by tick."""
    y, v, out = 0.0, 0.0, []
    while y > -height:
        v = (v - 0.08) * 0.9800000190734863
        y += v
        out.append(y)
    return out[:-1] + [-height]


def play(sides, cases, rules, ticks):
    """Has each pair go through one case on both servers. Returns what both of them heard."""
    result = {}

    def go(s):
        s.renew(rules)
        for c, k in zip(s.all[::2], cases):
            for line in k["first"]:
                said = s.rcon(fit(line, c))
                if "<--[HERE]" in said or said.startswith(("Unknown", "Incorrect", "Invalid")):
                    print("refused: %s: %s" % (fit(line, c), said))
        for c in s.all:
            c.send(hold(0))
        # In the middle of its ticks, or it would be a matter of luck in which of two something happens. What goes on by itself, like hunger,
        # is as far on both of them by then, since everything before it also comes after the same number of ticks.
        hops = [k.get("hops", 0) for k in cases]
        clock = s.all[0].ticks
        del clock[:]
        wait(s.all, lambda: clock)
        begun = clock[0] + 1.5 * TICK
        for t in range(0, 80, 2):  # Until they can be hurt.
            listen(s.all, max(begun + t * TICK - time.monotonic(), 0))
            for c in s.all:
                c.send(c.stay(True))
            for i, c in enumerate(s.all[:len(cases) * 2:2]):
                act(s, c, c, "hops", [min(hops[i], 40)])
                hops[i] -= min(hops[i], 40)
        del clock[:]
        wait(s.all, lambda: clock)
        start = clock[0] + 1.5 * TICK
        for c in s.all:
            c.log, c.begun = [], start
        listen(s.all, start - time.monotonic())
        plans = [collections.defaultdict(list) for _ in cases]
        for plan, k in zip(plans, cases):
            for when, *what in k["then"]:
                plan[when].append(what)
        for t in range(ticks):
            for c, plan in zip(s.all[::2], plans):
                for who, what, *more in plan.get(t, ()):
                    act(s, c if who == "me" else c.mate, c, what, more)
            listen(s.all, max(start + (t + 1) * TICK - time.monotonic(), 0))
        for c in s.all:
            c.begun = None
        result[s] = [(c.log, c.mate.log) for c in s.all[::2]]

    both(sides, go)
    return [result[s] for s in sides]


def fit(line, c):
    """Puts in names, and places such as {x+1}."""
    line = line.replace("{me}", c.called).replace("{mate}", c.mate.called)
    return re.sub(r"\{([xyz])([+-]\d+)?\}", lambda m: str(c.home["xyz".index(m[1])] + int(m[2] or 0)), line)


def on_self(slot):
    """Uses what is in a slot."""
    return hold(slot) + joined(0x39, varint(0) + varint(1) + struct.pack(">ff", 0, 0))


def act(s, c, first, what, more):
    if what == "says":
        said = s.rcon(fit(more[0], first))
        if "<--[HERE]" in said:
            print("refused: %s: %s" % (fit(more[0], first), said))
    elif what == "sends":
        c.send(more[0])
    elif what == "goes":  # To somewhere from where they are by now.
        x, y, z, ground = more
        c.go(c.at[0] + x, c.at[1] + y, c.at[2] + z, ground)
    elif what == "starts":  # To somewhere from their own place.
        x, y, z, ground = more
        c.go(c.home[0] + 0.5 + x, c.home[1] + y, c.home[2] + 0.5 + z, ground)
    elif what == "hits":
        c.send(joined(0x16, varint(c.mate.number) + varint(1) + b"\0") + joined(0x36, varint(0)))
    elif what == "uses":
        c.send(joined(0x39, varint(more[0]) + varint(1) + struct.pack(">ff", more[1] if len(more) > 1 else 0, 0)))
    elif what == "lets go":
        c.send(joined(0x24, varint(5) + spot(0, 0, 0) + b"\0" + varint(0)))
    elif what == "looks":
        c.send(joined(0x1C, struct.pack(">ff?", *more, True)))
    elif what == "does":
        c.send(joined(0x25, varint(c.number) + varint(more[0]) + varint(0)))
    elif what == "stays":
        c.send(c.stay(True))
    elif what == "rises":
        c.send(joined(9, varint(0)))
    elif what == "hops" and more[0]:  # Runs and jumps, over and over, which makes hungry.
        x, y, z = c.at
        c.send(joined(0x25, varint(c.number) + varint(3) + varint(0)) + (joined(0x1A, struct.pack(">ddd?", x, y + 0.01, z, False)) + joined(0x1A, struct.pack(">ddd?", x, y, z, True))) * more[0] + joined(0x25, varint(c.number) + varint(4) + varint(0)))
    elif what == "clicks":
        c.send(use([h + m for h, m in zip(first.home, more)]))
    elif what == "digs":
        at = [h + m for h, m in zip(first.home, more)]
        c.send(dig(0, at, 1) + dig(2, at, 2))


def same(a, b, loose, anyhow=False):
    """Whether two things heard are as good as the same. With `anyhow` someone may be pushed in any direction, which is a matter of luck if what hurt
    them was nowhere in particular."""
    if a == b:
        return True
    if len(a) != len(b) or a[0] != b[0]:
        return False
    for v, w in zip(a, b):
        if v == w:
            continue
        if a[0] == "flies" and anyhow and abs((a[2] ** 2 + a[4] ** 2) ** 0.5 - (b[2] ** 2 + b[4] ** 2) ** 0.5) < 90 and a[3] == b[3]:
            return True
        if isinstance(v, tuple) and isinstance(w, tuple) and same(("x",) + v, ("x",) + w, loose):
            continue
        if not isinstance(v, (int, float)) or not isinstance(w, (int, float)):
            return False
        if abs(v - w) > max(loose * max(abs(v), abs(w)), 0.011):
            return False
    return True


def differ(a, b, k):
    """What one heard that the other didn't."""
    skip = k.get("skip", ())
    # Chat comes at the end of a tick in ours, since it goes to everyone. That makes no difference to anybody.
    keep = lambda all: sorted([(t, w) for t, w in all if w[0] not in skip and w[:1] + w[2:3] not in skip], key=lambda e: e[1][0] == "reads")
    a, b = keep(a), keep(b)
    # Vanilla tells them what they know again whenever they learn a recipe.
    again = lambda all: [e for i, e in enumerate(all) if e[1][0] != "knows" or e[1] != next((w for _, w in reversed(all[:i]) if w[0] in ("knows", "back")), None)]
    a, b = again(a), again(b)
    if k.get("last"):  # Only how it ended.
        last = lambda all: list({w[:1] if w[0] == "knows" else w[:2] + w[2:3] * isinstance(w[2:3] and w[2], str): (0, w) for _, w in all}.values())
        a, b = last(a), last(b)
    if k.get("sort"):
        a.sort(key=lambda e: repr(e[1]))
        b.sort(key=lambda e: repr(e[1]))
    out, late = [], k.get("late", 2.6)
    if len(a) == len(b) and all(same(v, w, k.get("loose", 0), k.get("anyhow")) for (_, v), (_, w) in zip(a, b)):
        return ["%s at %s, and in vanilla at %s" % (w, s, t) for (s, v), (t, w) in zip(a, b) if abs(s - t) > late and not k.get("sort")]
    m = difflib.SequenceMatcher(None, [repr(w) for _, w in a], [repr(w) for _, w in b], False)
    for how, i, j, x, y in m.get_opcodes():
        if how != "equal":
            if j - i == y - x and all(same(v[1], w[1], k.get("loose", 0), k.get("anyhow")) for v, w in zip(a[i:j], b[x:y])):
                continue
            out += ["ours     %s" % (e,) for e in a[i:j]] + ["vanilla  %s" % (e,) for e in b[x:y]]
    return out


def run(sides, a, r, cases, rules, ticks):
    """Plays cases from `cases(r)` as long as there is time, and those that differ once more."""
    end, many, bad = time.monotonic() + a.seconds, 0, 0
    again, kinds = [], collections.Counter()
    while time.monotonic() < end or again:
        if again and (len(again) >= PAIRS or time.monotonic() >= end):
            way = again[0]["rules"]
            now = [k for k in again if k["rules"] == way][:PAIRS]
            again = [k for k in again if not any(k is n for n in now)]
        else:
            way = rules(r)
            now = [dict(cases(r, i), rules=way) for i in range(PAIRS)]
            many += len(now)
        heard = play(sides, now, way, ticks)
        for k, ours, theirs in zip(now, *heard):
            kinds[k["name"].split()[0]] += 1
            found = [("the one", d) for d in differ(ours[0], theirs[0], k)] + [("the other", d) for d in differ(ours[1], theirs[1], k)]
            if not found:
                continue
            if not k.get("tried"):
                again.append(dict(k, tried=True))
                continue
            bad += 1
            if bad <= a.show:
                print("%s\n  first %s\n  then %s\n  with %s" % (k["name"], k["first"], [t if len(repr(t)) < 200 else t[:3] for t in k["then"]], k["rules"]))
                if a.full:
                    for n, name in enumerate(("the one", "the other")):
                        for side, log in ("ours", ours), ("vanilla", theirs):
                            print("    all that %s heard in %s:" % (name, side))
                            for e in log[n]:
                                print("      %s" % (e,))
                for who, d in found[:a.lines]:
                    print("    %-9s %s" % (who, d))
    print("%d cases on each, %d of them different twice" % (many, bad))
    return bad


MATERIALS = ("leather", "chainmail", "iron", "golden", "diamond", "netherite")
PLACES = (("feet", "boots"), ("legs", "leggings"), ("chest", "chestplate"), ("head", "helmet"))
DIFFICULTIES = ("easy", "normal", "hard")


def magic(all):
    return "[enchantments={levels:{%s}}]" % ",".join("%s:%d" % e for e in all.items()) if all else ""


def dressed(r, chance, guards=("protection", "fire_protection", "blast_protection", "projectile_protection")):
    """What to put on: first in the bag, then by clicking with it."""
    out = []
    for slot, piece in PLACES:
        if r.random() < chance:
            has = {}
            if r.random() < 0.5:
                has[r.choice(guards)] = r.randint(1, 4)
            if piece == "boots" and r.random() < 0.4:
                has["feather_falling"] = r.randint(1, 4)
            out.append("%s_%s%s" % (r.choice(MATERIALS), piece, magic(has)))
    return out


def put_on(who, things, then=()):
    """Commands that give someone things, and clicks that put those on. What they hold in the end is `then`."""
    first = ["give {%s} %s" % (who, t) for t in things + list(then)]
    return first, [(0 if i == 0 else i * 2, who, "sends", on_self(i)) for i in range(len(things))], len(things) * 2


def falls(r, _):
    k = FLOORS[r.randrange(len(FLOORS))]
    name, has = k[1], {n: r.choice(v) for n, v in k[2]}
    height = r.choice((2.5, 3, 3.01, 3.5, 4, 5, 6, 7.5, 9, 12, 15, 20, 23, 24, 30, 40))
    worn = dressed(r, 0.25)
    first, then, t = put_on("me", worn)
    t += 4
    then += [(t, "me", "says", "tp {me} {x}.5 %.2f {z}.5" % (HIGH + height)), (t + 1, "me", "says", "setblock {x} {y-2} {z} stone"), (t + 1, "me", "says", "setblock {x} {y-1} {z} " + (write(name, has) if has else name))]
    path = fall_path(height)
    then += [(t + 3 + i, "me", "starts", 0, height + y, 0, i == len(path) - 1) for i, y in enumerate(path)]
    then.append((t + len(path) + 24, "me", "starts", 1, 0, 1, True))  # Nobody may stand on a flower for long.
    if r.random() < 0.15:
        then.append((t + 2, "me", "does", 0))  # Crouches.
    return dict(name="falls %s onto %s in %s" % (height, name, worn), first=first, then=then, skip=("put", "gets", "can", "wears"))


FLOORS = []


def harms(r, _):
    worn = dressed(r, 0.6)
    first, then, t = put_on("me", worn)
    t += 15  # What they put on counts from the next tick, and its sound is in the way.
    kinds = []
    for _ in range(r.randint(1, 4)):
        kind = r.choice(HARMS)
        much = r.choice((0, 0.5, 1, 2, 3, 4, 5.5, 7, 9, 12, 19, 20, 25))
        by = r.choice(("", "", "", " by {mate}", " at {x+1} {y} {z}", " by {me}"))
        then.append((t, "me", "says", "damage {me} %s %s%s" % (much, kind, by)))
        kinds.append("%s %s%s" % (much, kind, by))
        t += r.choice((1, 2, 5, 9, 10, 11, 20))
    return dict(name="harm " + ", ".join(kinds) + " in %s" % worn, first=first, then=then, anyhow=True, skip=("put", "can", "wears"))


HARMS = []


def blocks(r, i):
    what = ("cactus", "magma", "buried", "drowning", "void", "campfire", "berries", "bubbles")[i % 8]
    then, first, things, t, kind = [], [], [], 0, dict(skip=("put", "gets", "can", "wears"))
    if r.random() < 0.5:
        level = r.randint(1, 3)
        things = {"drowning": ["iron_helmet" + magic({"respiration": level})], "magma": ["iron_boots" + magic({"frost_walker": 1})], "campfire": ["iron_boots" + magic({"frost_walker": 1, "fire_protection": 2})]}.get(what, dressed(r, 0.5))
        first, then, t = put_on("me", things)
        t += 12
    still = lambda many, x=0, y=0, z=0: [(t + 2 + n, "me", "starts", x, y, z + 0.02 * (n % 3), True) for n in range(many)]
    if what == "cactus":
        first += ["setblock {x+1} {y-2} {z} stone", "setblock {x+1} {y-1} {z} sand", "setblock {x+1} {y} {z} cactus"]
        then += still(60, 0.35)
    elif what == "magma":
        first += ["setblock {x} {y-1} {z} magma_block"]
        then += [(t, "me", "does", 0)] * (r.random() < 0.3) + still(60)
    elif what == "campfire":
        first += ["setblock {x} {y} {z} " + r.choice(("campfire", "soul_campfire", "campfire[lit=false]"))]
        then += still(60, 0, 0.4375)
    elif what == "berries":
        first += ["setblock {x} {y-1} {z} dirt", "setblock {x} {y} {z} sweet_berry_bush[age=%d]" % r.randint(0, 3)]
        then += still(60)
    elif what == "buried":
        then += [(t, "me", "says", "setblock {x} {y+1} {z} " + r.choice(("stone", "glass", "sand", "oak_slab[type=top]", "obsidian", "slime_block", "farmland", "soul_sand", "oak_leaves", "chest", "ice")))]
    elif what in ("drowning", "bubbles"):
        first += ["fill {x-1} {y} {z-1} {x+1} {y+2} {z+1} glass", "fill {x} {y} {z} {x} {y+2} {z} water"] + ["setblock {x} {y-1} {z} soul_sand"] * (what == "bubbles")
        then += [(t + 2 + n, "me", "starts", 0, 0, 0, True) for n in range(0, 380, 5)]
        if things and what == "drowning":  # How long they last is a matter of luck.
            kind.update(late=400, loose=0)
            kind["skip"] += (("looks", "air"),)
    elif what == "void":
        then += [(t, "me", "says", "tp {me} {x}.5 %s {z}.5" % r.choice((-127, -128.5, -129, -140))), (t + 70, "me", "says", "tp {me} {x} {y} {z}")]
    # Not any sooner, or they get hurt as soon as they can be.
    then += [(t, "me", "says", line) for line in first if not line.startswith("give")]
    return dict(kind, name=what + " in %s" % things, first=[line for line in first if line.startswith("give")], then=sorted(then, key=lambda e: e[0]))


def deaths(r, _):
    bag = [r.choice(("stone 64", "stone 5", "diamond_sword", "iron_sword" + magic({"vanishing_curse": 1}), "apple 3", "iron_helmet" + magic({"vanishing_curse": 1}), "egg 16", "bundle", "bow", "golden_boots[damage=5]")) for _ in range(r.randint(0, 6))]
    worn = dressed(r, 0.3)
    first, then, t = put_on("me", worn, bag)
    level = r.choice((0, 0, 1, 3, 7, 14, 15, 30, 40))
    first.append("xp add {me} %d levels" % level)
    how = r.choice(("bed", "bed", "blocked", "gone", "forced", "forced"))
    if how != "forced":
        way, dx, dz = r.choice((("north", 0, -1), ("south", 0, 1), ("west", -1, 0), ("east", 1, 0)))
        then += [(t + 1, "me", "says", "setblock {x%+d} {y} {z%+d} white_bed[facing=%s,part=%s]" % (-3 + d * dx, 3 + d * dz, way, part)) for d, part in ((0, "foot"), (1, "head"))]
        then += [(t + 2, "me", "starts", -1.5, 0, 2, True), (t + 4, "me", "clicks", -3 + dx, 0, 3 + dz)]
        if how == "gone":
            then.append((t + 7, "me", "says", "setblock {x-3} {y} {z+3} air"))
        if how == "blocked":
            then += [(t + 7, "me", "says", "fill {x-5} {y+1} {z+1} {x-1} {y+1} {z+5} stone")]
    t += 10
    by = r.choice(("kill {me}", "damage {me} 100 fall", "damage {me} 100 player_attack by {mate}", "damage {me} 100 explosion by {mate}", "damage {me} 100 drown", "damage {me} 3000 generic_kill", "damage {me} 100 cactus by {mate}", "damage {me} 100 magic by {me}"))
    mode = r.choice(("survival", "survival", "survival", "adventure", "creative"))
    if mode != "survival":
        first.append("gamemode %s {me}" % mode)
    if r.random() < 0.3:
        then.append((t, "me", "says", "damage {me} 1 player_attack by {mate}"))
    then.append((t + 1, "me", "says", by))
    soon = r.choice((1, 10, 19, 22, 30))
    # What they leave behind flies anywhere, so who picks it up is a matter of luck.
    then += [(t + 1 + (soon if kind == "item" else 1), "me", "says", "kill @e[type=%s,x={x},y={y},z={z},distance=..20]" % kind) for kind in ("item", "experience_orb")]
    # Vanilla shows them nobody until they move, and clients always do.
    then += [(t + 2 + soon, "me", "rises")] + [(t + 4 + soon + n, "me", "stays") for n in range(14)]
    first.append("give {mate} %s" % r.choice(("stone", "iron_sword[custom_name='\"Ann\"']", "stick[custom_name='\"Ouch\"']")))
    return dict(name="dies %s by %s, rises %d ticks later, %s" % (mode, by, soon, how), first=first, then=then, sort=True, skip=("flies", "sparks", "takes", "can", "gets", "put"))


def meals(r, _):
    which = r.random()
    first, then, t = [], [], 2
    if which < 0.15:
        # Armor by a click, with something worn already now and then.
        things = [r.choice(MATERIALS) + "_" + r.choice(PLACES)[1] + r.choice(("", "", magic({"binding_curse": 1}))) for _ in range(4)] + [r.choice(("elytra", "carved_pumpkin", "shield", "turtle_helmet"))]
        first = ["give {me} " + x for x in things]
        then = [(i * 8 + 1, "me", "sends", on_self(i)) for i in range(5)]
        return dict(name="puts on %s" % things, first=first, then=then)
    hops = r.choice((0, 30, 90, 120, 200, 400, 800, 950, 1100, 1200))
    if which < 0.45:
        hurt = r.choice((0, 3, 12, 18))
        if hurt:
            then.append((t, "me", "says", "damage {me} %d magic" % hurt))
        return dict(name="waits after %d hops with %d hurt" % (hops, hurt), first=first, then=then, hops=hops)
    food = r.choice(FOODS)
    first.append("give {me} %s %d" % (food, 1 if "bottle" in food or "stew" in food or "soup" in food or "bucket" in food else r.choice((1, 3))))
    how = r.choice(("whole", "whole", "whole", "quits", "again", "switches", "other"))
    hand = 0
    if how == "other":
        then.append((t, "me", "sends", joined(0x24, varint(6) + spot(0, 0, 0) + b"\0" + varint(0))))
        hand = 1
    then.append((t + 1, "me", "uses", hand))
    if how == "quits":
        then.append((t + r.choice((4, 20, 29)), "me", "lets go"))
    if how == "switches":
        then.append((t + 9, "me", "sends", hold(3)))
    if how == "again":
        then.append((t + 40, "me", "uses", hand))
    return dict(name="eats %s, %s, after %d hops" % (food, how, hops), hops=hops, first=first, then=then, skip=("sparks",))


FOODS = []
WEAPONS = ("wooden_sword stone_sword iron_sword golden_sword diamond_sword netherite_sword wooden_axe stone_axe iron_axe golden_axe diamond_axe netherite_axe iron_pickaxe diamond_shovel stone_hoe trident stick").split()


def fights(r, _):
    weapon = r.choice(WEAPONS + ["diamond_sword", "iron_axe"])
    has = {}
    for name in "sharpness", "knockback", "sweeping_edge", "smite":
        if r.random() < 0.25:
            has[name] = r.randint(1, 3)
    worn = dressed(r, 0.3)
    shield = r.random() < 0.3
    first, then, t = put_on("me", worn, [])
    if shield:
        first.insert(0, "give {me} shield")
        then = [(i * 2, "me", "sends", on_self(i + 1)) for i in range(len(worn))]
        then.append((t + 2, "me", "sends", joined(0x1C, struct.pack(">ff?", r.choice((-90, -90, 0, 90)), 0, True)) + on_self(0)))
        t += 6
    first.append("give {mate} %s%s" % (weapon, magic(has)))
    t += 16
    then.append((1, "mate", "starts", -1.0, 0, 0, True))
    turn = r.choice((90, 90, 45, 0))
    then.append((2, "mate", "looks", turn, 0))
    how = r.choice(("stands", "stands", "stands", "runs", "jumps", "flees"))
    for n in range(r.randint(1, 4)):
        if how == "runs":
            then.append((t - 1, "mate", "does", 3))
        if how == "jumps":
            then += [(t - 3, "mate", "goes", 0, 0.5, 0, False), (t - 2, "mate", "goes", 0, 0.2, 0, False), (t - 1, "mate", "goes", 0, -0.3, 0, False)]
        then.append((t, "mate", "hits"))
        if how == "jumps":
            then.append((t + 1, "mate", "goes", 0, -0.4, 0, True))
        t += r.choice((3, 6, 10, 11, 13, 20, 26))
    return dict(name="%s with %s%s, against %s%s" % (how, weapon, magic(has), worn, " and a shield" * shield), first=first, then=then, sort=True, skip=("put", "can", "wears"))


def blasts(r, _):
    worn = dressed(r, 0.4)
    first, then, t = put_on("me", worn)
    lighter = r.choice(("nobody", "mate", "me"))
    far = r.choice((1.5, 2, 3, 4, 5, 6, 8))
    then += [(t + 2, "me", "starts", -far, 0, 0, True)] if far <= 5 else [(t + 2, "me", "starts", -5, 0, 0, True)]
    if r.random() < 0.3:
        then.append((t + 3, "me", "says", "setblock {x-1} {y} {z} " + r.choice(("obsidian", "stone_slab", "glass"))))
    if lighter == "nobody":
        then += [(t + 5, "me", "says", "setblock {x} {y} {z} tnt"), (t + 6, "me", "says", "setblock {x} {y+1} {z} redstone_block")]
    else:
        first.append("give {%s} flint_and_steel" % lighter)
        then += [(t + 4, "me", "says", "setblock {x} {y} {z} tnt")] + [(t + 5, lighter, "sends", hold(len(worn) if lighter == "me" else 0)), (t + 6, lighter, "clicks", 0, 0, 0)]
    return dict(name="TNT %s away, lit by %s, in %s" % (far, lighter, worn), first=first, then=then, loose=0.25, sort=True, skip=("put", "can", "wears", "flies", "gets", "orb", "sparks", "lies"))


def wisdom(r, _):
    which = r.random()
    first, then = [], []
    if which < 0.4:
        t = 30  # Before that, it is too soon for a sound.
        for _ in range(4):
            then.append((t, "me", "says", "xp %s {me} %d %s" % (r.choice(("add", "add", "set")), r.choice((1, 5, 7, 9, 30, 100, 352, 1400, 8000)), r.choice(("points", "points", "levels")))))
            t += r.choice((1, 20, 50))
        return dict(name="learns " + "; ".join(x[3][3:] for x in then), first=first, then=then)
    if which < 0.7:
        block = r.choice(("sculk_sensor", "sculk_catalyst", "sculk_shrieker"))
        tool = r.choice(("diamond_hoe", "diamond_hoe" + magic({"silk_touch": 1})))
        first.append("give {me} " + tool)
        then += [(1, "me", "starts", 1.2, 0, 0, True), (2, "me", "says", "setblock {x} {y} {z} " + block), (4, "me", "digs", 0, 0, 0), (60, "me", "digs", 0, 0, 0)]
        return dict(name="digs %s with %s" % (block, tool), first=first, then=then, sort=True, skip=("flies", "lies", "gets", "sound", "takes", "knows", "has"))
    # Someone dies next to them, and their tools are mended by it.
    tool = r.choice(("diamond_pickaxe", "iron_sword", "shears", "elytra"))
    worn = r.choice((0, 1, 9, 50, 200))
    first += ["give {me} %s[damage=%d,enchantments={levels:{mending:1}}]" % (tool, worn), "xp add {mate} %d levels" % r.choice((1, 3, 5, 10))]
    then += [(1, "me", "starts", 2.0, 0, 0, True), (3, "me", "says", "damage {mate} 100 player_attack by {me}")]
    return dict(name="mends %s worn by %d" % (tool, worn), first=first, then=then, sort=True, last=True, loose=0.15, skip=("sound", "flies", "takes", "orb", "sparks"))


PARTS = dict(falls=(falls, 70), harms=(harms, 90), blocks=(blocks, 400), deaths=(deaths, 60), meals=(meals, 150), fights=(fights, 110), blasts=(blasts, 110), wisdom=(wisdom, 130))


def main():
    p = argparse.ArgumentParser()
    for n in "port", "rcon", "vanilla", "vanilla_rcon":
        p.add_argument(n, type=int)
    p.add_argument("password")
    p.add_argument("--part", default="harms", choices=list(PARTS))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--seconds", type=float, default=50)
    p.add_argument("--show", type=int, default=8, help="how many different cases to print")
    p.add_argument("--full", action="store_true", help="print all of it, not only what differs")
    p.add_argument("--lines", type=int, default=14)
    a = p.parse_args()
    HARMS.extend(h.lower() for h in re.findall(r"^pub const ([A-Z_]+): u8", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/harms.blood")).read(), re.M))
    # Not those that have effects, which ours has yet to learn.
    FOODS.extend("apple bread beef cooked_beef golden_carrot honey_bottle mushroom_stew beetroot_soup cookie dried_kelp milk_bucket sweet_berries glow_berries cake melon_slice shield tropical_fish".split())
    skip = re.compile("(.*air|water|lava|bubble_column|moving_piston|piston_head|.*fire|.*portal|end_gateway|.*command_block|jigsaw|structure_.*|light|barrier|tnt|.*_(door|bed|sign|banner|torch|button|carpet|pressure_plate|sapling|fan|head|skull|rail|coral)|tripwire.*|cave_vines.*)$")  # Vines fall off at once.
    for k in every_state():
        if not skip.match(k[1]):
            # A spike by itself is always a tip.
            FLOORS.append(k if k[1] != "pointed_dripstone" else (k[0], k[1], [(n, {"thickness": ["tip"], "vertical_direction": ["up"]}.get(n, v)) for n, v in k[2]]))
    sides, threads = [None, None], []
    for i, ports in enumerate(((a.port, a.rcon), (a.vanilla, a.vanilla_rcon))):
        def start(i=i, ports=ports):
            sides[i] = Side(*ports, a.password)
        threads.append(threading.Thread(target=start))
        threads[-1].start()
    for t in threads:
        t.join()
    assert all(sides)
    r = random.Random(a.seed)
    cases, ticks = PARTS[a.part]
    rules = lambda r: ["difficulty " + r.choice(DIFFICULTIES)] + (["gamerule keepInventory %s" % r.choice(("true", "false", "false"))] if a.part in ("deaths", "wisdom") else [])
    sys.exit(run(sides, a, r, cases, rules, ticks) > 0)


if __name__ == "__main__":
    main()
