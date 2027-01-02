#!/usr/bin/env python3
"""Does the same to the same cows or zombies on Bloodcraft and on a real vanilla 1.21 server, and compares all that players are told of them.

usage: python3 tools/herd.py OURS_PORT OURS_RCON_PORT VANILLA_PORT VANILLA_RCON_PORT RCON_PASSWORD [--part PART] [--seed N] [--seconds N]

--part orders  /summon with all sorts of data, /tp, /damage and /kill
--part hands   what players do to them: hit them with all sorts of weapons, feed them, milk them, name them, and use eggs on them

Most of these cows can't move by themselves (NoAI), since where one goes is a matter of luck. What they do by themselves is for tools/mobs.py, which compares
that with vanilla's own code to the last bit. Setting up both servers is as for tools/harm.py.
"""
import argparse, random, struct, sys, threading

import harm
from compare import Fields, read_nbt
from harm import TICK, magic, words
from mine import hold
from ping import joined, varint

ZOMBIE = 124
KIND = "cow"
NUMBERS = dict(cow=22, zombie=ZOMBIE)
# What comes out of a zombie's egg goes after them, whenever it likes.
EGGS = dict(cow=("cow_spawn_egg 2", "cow_spawn_egg[custom_name='\"Calf\"']", "zombie_spawn_egg"), zombie=("pig_spawn_egg",))
SAYS = 366, 1586  # What they say by themselves, whenever they like.
harm.HEARS |= {0x2E, 0x2F, 0x30, 0x48, 0x70}
LEFT = "leather", "beef", "cooked_beef", "rotten_flesh", "iron_ingot", "carrot", "potato", "baked_potato"
KINDS = {0: "byte", 1: "int", 3: "float", 6: "text", 8: "bool", 21: "pose"}


def text(nbt):
    return "".join(text(e) for e in nbt) if isinstance(nbt, list) else words(nbt)


class Keeper(harm.Fighter):
    """Also writes down what is said of the cows near them."""

    def __init__(self, *what):
        super().__init__(*what)
        self.cows, self.came = {}, []

    def hear(self, kind, p, data):
        at, number = p.at, None
        if kind in (0x01, 0x1A, 0x58, 0x5A, 0x75, 0x2E, 0x2F, 0x30, 0x48, 0x70):
            number = p.varint()
        elif kind == 0x1F:
            number = struct.unpack(">i", p.recv(4))[0]
        if kind == 0x01:
            id, what = p.recv(16), p.varint()
            where = struct.unpack(">ddd", p.recv(24))
            if what in NUMBERS.values() and self.begun is not None and self.near(*where):
                self.cows[number] = "%s %d" % ("cow" if what != ZOMBIE else "zombie", len(self.came) + 1)
                self.came.append(number)
                self.names[number] = self.cows[number]
                self.note(self.cows[number], "comes", tuple(round(w, 3) for w in where), *p.recv(3), p.varint(), struct.unpack(">hhh", p.recv(6)))
                return
        who = self.cows.get(number)
        if who is None or kind in (0x01, 0x1A, 0x42):
            if kind in (0x2E, 0x2F, 0x30, 0x48, 0x70):
                return
            p.at = at
            if kind == 0x68:
                if p.varint() in SAYS:
                    return
                p.at = at
            return super().hear(kind, p, data)
        if kind == 0x1F:
            self.note(who, "event", p.recv(1)[0])
        elif kind == 0x58:
            while (what := p.recv(1)[0]) != 255:
                how = p.varint()
                value = p.recv(1)[0] if how in (0, 8) else p.varint() if how in (1, 21) else harm.float_of(p) if how == 3 else (text(read_nbt(p)) if p.recv(1)[0] else None) if how == 6 else "?"
                self.note(who, "looks", what, KINDS.get(how, how), value)
                assert value != "?", how
        elif kind == 0x5A:
            self.note(who, "flies", *struct.unpack(">hhh", p.recv(6)))
        elif kind == 0x75:
            for _ in range(p.varint()):
                self.note(who, "can", p.varint(), *struct.unpack(">d", p.recv(8)), sorted((p.recv(p.varint()).decode(), struct.unpack(">d", p.recv(8))[0], p.recv(1)[0]) for _ in range(p.varint())))
        elif kind == 0x70:
            self.note(who, "is at", *(round(w, 3) for w in struct.unpack(">ddd", p.recv(24))), *p.recv(3))
        else:
            self.note(who, {0x2E: "steps", 0x2F: "steps and turns", 0x30: "turns", 0x48: "turns its head"}[kind], p.data[p.at:].hex())


def renew(self, rules, usual=harm.Side.renew):
    usual(self, rules)
    for c in self.all:
        c.cows, c.came = {}, []


def touch(c, how):
    """Hits the last cow that came, or uses what is in a hand on it."""
    if not c.came:
        return
    c.send(joined(0x16, varint(c.came[-1]) + (varint(1) if how == "hit" else varint(0) + varint(how)) + b"\0") + joined(0x36, varint(0)))


def act(s, c, first, what, more, usual=harm.act):
    if what == "touches":
        touch(c, more[0])
    else:
        usual(s, c, first, what, more)


def thing(r, what, none):
    """Something to hold or wear, as commands write it. Now and then it is magic."""
    if r.random() < none:
        return "{}"
    name = r.choice(("iron_sword", "stick", "diamond_shovel", "shield", "stone")) if not what else "%s_%s" % (r.choice(("iron", "golden", "diamond", "netherite", "leather")), what)
    magic = ',components:{"enchantments":{levels:{"%s":%d}}}' % (r.choice(("fire_protection", "blast_protection", "depth_strider", "respiration", "thorns", "protection", "vanishing_curse", "knockback")), r.randint(1, 3)) if r.random() < 0.4 else ""
    return '{id:"%s",count:1%s}' % (name, magic)


def looks(r, calm=True):
    """What to say of a new one."""
    all = {"NoAI": "1b"} if calm else {}
    some = {"Age": r.choice(("-24000", "-100", "-3", "50", "6000")), "InLove": r.choice(("100", "600")), "Health": r.choice(("1f", "4.5f", "0.1f", "100f")), "Fire": r.choice(("25s", "100s", "-5s")), "Air": r.choice(("0s", "150s", "-10s")),
            "CustomName": r.choice(("'\"Bess\"'", "'{\"text\":\"Rosa\",\"color\":\"red\"}'", "'[\"\",{\"text\":\"a\",\"bold\":true},\"b\"]'", "'{\"translate\":\"item.minecraft.stick\"}'")), "CustomNameVisible": "1b", "Silent": "1b", "NoGravity": "1b", "Invulnerable": "1b",
            "LeftHanded": "1b", "PersistenceRequired": "1b", "TicksFrozen": r.choice(("1", "139", "200")), "Rotation": r.choice(("[90f,0f]", "[-45.5f,30f]", "[400f,-90f]")), "Motion": r.choice(("[0.1d,0d,0d]", "[0d,11d,0d]", "[-0.3d,0.2d,0.1d]")),
            "FallDistance": "3f", "HurtTime": "5s", "DeathTime": r.choice(("3s", "18s")), "OnGround": "1b"}
    if KIND == "zombie":
        for name in "Age", "InLove":
            del some[name]
        armor = lambda: [thing(r, w, 0.25) for w in ("boots", "leggings", "chestplate", "helmet")]
        some.update(IsBaby="1b", ArmorItems="[%s]" % ",".join(armor()), HandItems="[%s,%s]" % (thing(r, "", 0.2), thing(r, "", 0.7)), CanPickUpLoot="1b", DrownedConversionTime=r.choice(("5", "300")), ArmorDropChances="[0f,2f,1f,0.5f]",
                    attributes=r.choice(('[{id:"generic.max_health",base:20d,modifiers:[{id:"leader_zombie_bonus",amount:1.5d,operation:"add_multiplied_total"}]}]', '[{id:"generic.knockback_resistance",base:0d,modifiers:[{id:"random_spawn_bonus",amount:0.5d,operation:"add_value"}]}]')))
        if r.random() < 0.6:
            all["ArmorItems"] = some["ArmorItems"]
    for name in r.sample(sorted(some), r.choice((0, 1, 1, 2, 3, 5))):
        all[name] = some[name]
    return "{%s}" % ",".join("%s:%s" % e for e in all.items())


def orders(r, _):
    then = [(1, "me", "starts", -3, 0, 0, True), (4, "me", "says", "summon " + KIND + " {x}.5 {y} {z}.5 %s" % looks(r))]
    one = "@e[type=" + KIND + ",limit=1,sort=nearest,x={x},y={y},z={z},distance=..14]"
    t = 10
    for _ in range(r.randint(1, 4)):
        say = r.choice(("tp %s {x+2} {y} {z+1}" % one, "tp %s {x+2}.25 {y+2} {z-2}.75 %d %d" % (one, r.randint(-400, 400), r.randint(-100, 100)), "tp %s {x+1} {y} {z+3} facing {x} {y+4} {z}" % one, "tp %s {me}" % one,
                        "tp %s {x-2} {y} {z} facing entity {mate} eyes" % one, "tp {me} %s" % one, "tp {mate} {x+2} {y} {z} facing entity %s%s" % (one, r.choice(("", " eyes", " feet"))),
                        "damage %s %s %s" % (one, r.choice(("1", "2.5", "0", "30")), r.choice(("fall", "cactus", "drown", "magic", "generic", "explosion", "out_of_world", "in_fire", "cramming"))), "damage %s 3 player_attack by {me}" % one,
                        "damage %s 2 arrow by {mate} from {me}" % one, "damage %s 2 thrown at {x+1} {y} {z-2}" % one, "damage {me} %s mob_attack by %s" % (r.choice((3, 3, 30)), one), "kill %s" % one, "summon " + KIND + " {x+3} {y} {z} %s" % looks(r), "say %s" % one))
        # Who is hit from right where they are flies anywhere.
        if " by " in say and any(what[3] in ("tp %s {me}" % one, "tp {me} %s" % one) for what in then[1:]):
            continue
        then.append((t, "me", "says", say))
        t += r.choice((1, 3, 10, 12, 22))
    return dict(name="orders " + "; ".join(x[3] for x in then[1:]), first=["gamerule sendCommandFeedback true"], then=then, sort=True, skip=("orb", "takes", "knows", "lies", "gets", "can", "wears", "sparks"))


def hands(r, _):
    calm = r.random() < 0.85 or KIND == "zombie"
    things = ["wheat 3", "bucket 2", "name_tag[custom_name='\"Bess\"'] 2", "name_tag", *EGGS[KIND], "stick", "milk_bucket", "shears",
              "wooden_sword", "diamond_sword" + magic({r.choice(("sharpness", "knockback", "looting", "fire_aspect", "smite", "bane_of_arthropods", "sweeping_edge")): r.randint(1, 3)}), "iron_axe", "air"]
    mine = [r.choice(things) for _ in range(3)]
    first = ["give {me} %s" % e if e != "air" else "give {me} dirt" for e in mine]
    data = looks(r, calm)
    then = [(1, "me", "starts", -1, 0, 0, True), (2, "me", "looks", -90, 20), (4, "me", "says", "summon " + KIND + " {x}.5 {y} {z}.5 %s" % data)]
    if r.random() < 0.2:
        then.insert(0, (0, "me", "says", "gamemode %s {me}" % r.choice(("creative", "adventure"))))
    t = 20
    for _ in range(r.randint(1, 5)):
        slot = r.randrange(3)
        then.append((t, "me", "sends", hold(slot)))
        weapon = "sword" in mine[slot] or "axe" in mine[slot]
        then.append((t + 1, "me", "touches", "hit" if weapon or r.random() < 0.15 else r.choice((0, 0, 0, 1))))
        t += r.choice((3, 8, 13, 14, 21))
    # Where one goes that comes out of an egg is up to it, and so is what it pushes.
    calm = calm and "cow_spawn_egg" not in "".join(mine)
    # Some are in a hole, and so can only look around.
    return dict(name="hands with %s on %s" % (mine, data), first=first + ([] if calm else ["fill {x-1} {y} {z-1} {x+1} {y+1} {z+1} glass", "fill {x} {y} {z} {x} {y+1} {z} air"]), then=then, sort=True, skip=("orb", "takes", "knows", "lies", "can", "wears", "sparks") + (() if calm else ("put",)), calm=calm)


PARTS = dict(orders=(orders, 90), hands=(hands, 110))


def main():
    p = argparse.ArgumentParser()
    for n in "port", "rcon", "vanilla", "vanilla_rcon":
        p.add_argument(n, type=int)
    p.add_argument("password")
    p.add_argument("--part", default="orders", choices=list(PARTS))
    p.add_argument("--kind", default="cow", choices=list(NUMBERS))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--seconds", type=float, default=50)
    p.add_argument("--show", type=int, default=8)
    p.add_argument("--full", action="store_true")
    p.add_argument("--lines", type=int, default=14)
    a = p.parse_args()
    global KIND
    KIND = a.kind
    harm.Fighter, harm.Side.renew, harm.act = Keeper, renew, act
    usual = harm.differ

    def differ(x, y, k):
        # How much one leaves is a matter of luck.
        x, y = ([(t, e if e[0] != "gets" or e[1] < 39 else ("gets", "more", e[2])) for t, e in all if not (e[0] == "gets" and e[2] and e[2][0] in LEFT) and e[2:3] != ("score",)] for all in (x, y))
        if not k.get("calm", True):  # Where such a one looks, and how it stands in its hole, is up to it.
            keep = lambda all: [e for e in all if not (e[1][0].startswith("cow") and (e[1][1] in ("turns", "turns its head", "steps", "steps and turns", "is at", "flies") or e[1][1:3] == ("looks", 15)))]
            x, y = ([e for e in all if e[1][0] not in ("flies", "sound", "slows")] for all in (x, y))
            x, y = ([(t, e[:2]) if e[1] == "comes" else (t, e) for t, e in keep(all)] for all in (x, y))
        return usual(x, y, k)
    harm.differ = differ
    sides, threads = [None, None], []
    for i, ports in enumerate(((a.port, a.rcon), (a.vanilla, a.vanilla_rcon))):
        def start(i=i, ports=ports):
            sides[i] = harm.Side(*ports, a.password)
        threads.append(threading.Thread(target=start))
        threads[-1].start()
    for t in threads:
        t.join()
    assert all(sides)
    cases, ticks = PARTS[a.part]
    sys.exit(harm.run(sides, a, random.Random(a.seed), cases, lambda r: ["difficulty normal", "time set midnight"], ticks) > 0)


if __name__ == "__main__":
    main()
