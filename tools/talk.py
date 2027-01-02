#!/usr/bin/env python3
"""Has players say the same things and give the same commands on Bloodcraft and on a real vanilla 1.21 server, and compares what everyone sees.

usage: python3 tools/talk.py ./bloodcraft VANILLA_FOLDER VANILLA_JAR [--part everyone|Ann|Rcon|Bob|out|random] [--steps N] [--seed N] [--port N]

Starts both itself, each with new worlds and lists of players in a folder of its own. VANILLA_FOLDER is a server set up as docs/ticking.md
says. Only its settings are used, and what its jar has unpacked there. It may be running.

Each part is a list of steps of its own, and they can run at the same time on different ports, which take four numbers each. In
`everyone`, each player tries a bit of everything. In `Ann`, `Rcon` and `Bob`, someone of level 4, the remote console and someone of level 2 go
through all commands. In `out`, players are thrown out. `random` is a mix of commands, many of them wrong. All packets that have
to do with them are compared, and so are answers to the remote console, what both servers log, and their lists of players in the end.
"""
import argparse, collections, json, os, random, re, shutil, struct, subprocess, sys, tempfile, time

import compare, saving
from compare import Client, Fields, Rcon, read_nbt, spot_of
from ping import joined, offline_id, text, varint

NAMES = {"Ann": 4, "Bob": 2, "Cid": 0, "Dot": 3}
PASSWORD = "only for this"
LACKS = {"tick": ("query", "rate", "sprint"), "step": ("time",)}  # What we don't have of a command, by what comes before it.
OURS = re.findall(r'(?:t\.command|t\.about)\("([\w-]+)"', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/orders.blood")).read()) + ["tell", "w"]
BLOCKS = """stone oak_stairs[facing=east,half=top] oak_fence glass_pane torch wall_torch[facing=north] oak_door[half=lower] oak_door[half=upper,open=true]
red_bed[part=head] sunflower oak_sign[rotation=3] rail powered_rail[shape=ascending_east] lever[face=ceiling,powered=true] redstone_block snow[layers=3] oak_slab[type=double]
oak_slab glow_lichen[down=true] ladder lantern[hanging=true] cobblestone_wall[up=false] oak_leaves[distance=3] brown_mushroom_block[north=false] end_rod candle[candles=3,lit=true]
flower_pot minecraft:glass air grass_block dirt dandelion oak_fence_gate[in_wall=true] oak_trapdoor[open=true] white_carpet""".split()
NO_BLOCKS = "foo stone[ stone[] stone[a=b] oak_stairs[facing=up] oak_stairs[facing=east,facing=west] oak_stairs[facing oak_stairs[facing= oak_stairs[facing=east minecraft: #nothing Stone snow[layers=9] stone]".split()
CLIENTS = re.compile(r"@[aps]|^(Ann|Bob|Cid|Dot|east|north|half|facing|top|bottom)\b|[~^=]|minecraft:|^d s t$|(^| )[\[{,\]}!]")
ITEMS = "stone diamond_sword minecraft:oak_sign nether_star egg air foo dragon_head Stone ender_pearl enchanted_golden_apple elytra".split()
WHO = "Ann Bob Cid Dot @a @s @p @a[name=Ann] @a[name=!Bob] @a[limit=2,sort=nearest] @a[distance=..50] @a[x=0,y=150,z=0,dx=9,dy=9,dz=9] @e @e[type=player] @a[gamemode=creative] @a[gamemode=!survival] @p[name=Dot] @a[y_rotation=0..90] @a[x_rotation=-90..0] @n Eve ann @a[level=0]".split()
NO_WHO = "@ @x @a[ @a[] @a[foo=1] @a[limit=0] @a[limit=1,limit=2] @a[distance=-1] @a[distance=5..2] @a[sort=up] @a[name=] @a[gamemode=x] @s[limit=1] @a[name=Ann @a[name @a[name=Ann, 1-2-3-4-5 @a[type=pig] @a[level=-1] @a[x_rotation=a]".split()
PLACES = ["~ ~ ~", "3 150 4", "~1 ~-1 ~", "0 150 0", "^ ^ ^2", "~ 152 ~", "4.5 151 3", "10 149 10", "-3 150 -2"]
NO_PLACES = ["1 2", "a b c", "~a ~ ~", "^ ~ ^", "1 ^ 2", "5000 100 5000", "0 5000 0", "0 -65 0", "40000000 100 0", "1. 2 3", ".5 100 .5", "~.5 150 ~-.5", "1.5 150.5 2.5", "", "1e3 2 3"]
WORDS = ["hi", "hello  there", " x ", "@a hi", "I see @s", "@p", "\"quoted\"", "@", "@a[name=Ann] and @a[name=Cid]!", "\u00e9\U0001F600", "a@b.c", "@a[", "@foo", "%s"]
NUMBERS = ["0", "1", "5", "64", "-1", "100", "2147483647", "2147483648", "1.5", "a", "", "007", "99999999999", "-"]


def script(part):
    """What everybody does, in order: who, how and what."""
    for name in NAMES if part == "everyone" else ():
        for said in "hi", "it's \u00e9 & <b>", "100% %s":
            yield name, "say", said
    for name in NAMES if part == "everyone" else ():
        yield name, "run", "list"
        yield name, "run", "list uuids"
        yield name, "run", "gamemode adventure"
        yield name, "run", "gamemode creative"
        yield name, "run", "seedx"
        yield name, "run", "help gamemode"
        yield name, "run", "help time set"
        yield name, "run", "help foo"
        yield name, "run", "msg Ann hello there"
        yield name, "run", "tell @a[limit=1] all of you"
        yield name, "run", "me waves at @p"
        yield name, "run", "say I am @s, he is @p"
        yield name, "run", "op Cid"
        yield name, "run", "deop Cid"
        for begun in "/", "/g", "/gamemode ", "/gamemode c", "/gamerule do", "/gamerule doFireTick ", "/difficulty ", "/op ", "/deop ", "/time set ", "/time query d", "/pardon ", "/whitelist ", "/whitelist add ", "/whitelist remove ", "/tp Ann 0 0 0 facing ", "/tp Ann 0 0 0 facing entity Bob ", "/", "/foo", "/list u", "/setblock 0 0 0 stone ", "/save", "/ban-ip ", "/pardon-ip ", "gamemode ", "", "/GAME", "/time set  ", "/banlist p", "/recipe ", "/recipe give Cid ", "/recipe give Cid sti", "/recipe take Cid minecraft:oak_b":
            yield name, "ask", begun
    for name in [part] if part in ("Ann", "Rcon", "Bob") else []:
        for line in """gamemode spectator Cid|gamemode creative Cid|gamemode creative Cid|gamemode survival @a|gamemode creative @a|defaultgamemode adventure|defaultgamemode creative
difficulty|difficulty hard|difficulty hard|difficulty peaceful|gamerule doFireTick|gamerule doFireTick false|gamerule doFireTick true|gamerule reducedDebugInfo true|gamerule reducedDebugInfo false
gamerule doImmediateRespawn true|gamerule doImmediateRespawn false|gamerule doLimitedCrafting true|gamerule doLimitedCrafting false|gamerule randomTickSpeed -5|gamerule randomTickSpeed 0
gamerule spawnRadius -1|gamerule sendCommandFeedback false|gamemode adventure Cid|gamemode creative Cid|time set 5|gamerule sendCommandFeedback true
time set day|time query day|time query daytime|time add 1d|time query day|time query daytime|time add 2.5s|time set 13t|time set -1|time set 1x|time query daytime|time set noon|time set midnight
give Cid stone|give Cid diamond_sword 3|give @a nether_star 65|give Bob stone 6401|give Bob egg 1601|clear Cid stone 0|clear Cid stone 1|clear Cid|clear Cid|clear @a egg|clear @a|clear @a|clear|give Cid air|give Cid dragon_head|clear Cid minecraft:dragon_head|give Cid stone 2300|clear Cid|give Cid diamond_sword[damage=5,enchantments={sharpness:3}] 2|give Cid stone[max_stack_size=5] 501|give Cid stone[custom_name='"Rock"',rarity=epic]|give Cid stone[]|give Cid stone[nothing=1]|give Cid stone[damage|give Cid stone[damage=1,damage=2]|give Cid stone[damage=1|clear Cid
recipe give Cid stick|recipe give Cid stick|recipe give Cid minecraft:bow|recipe give @a *|recipe give @a *|recipe take Cid bow|recipe take Cid bow|recipe take @a *|recipe take Cid *|recipe give Cid nonsense|recipe give Cid foo:stick|recipe give Cid repair_item|recipe give Cid|recipe give @a minecraft:stick|recipe take @a stick|recipe give Eve *|recipe give Cid Stick!|recipe
setblock 0 150 0 stone|setblock 0 150 0 stone|setblock 0 150 0 glass keep|setblock 0 150 0 glass destroy|setblock 0 150 0 air destroy|setblock 1 150 1 torch|setblock 0 149 0 dirt|setblock 0 150 0 torch|setblock 0 149 0 air
fill 0 150 0 6 154 6 stone hollow|fill 0 150 0 6 154 6 glass keep|fill 0 150 0 6 154 6 oak_fence outline|fill 0 150 0 6 154 6 air destroy|fill 0 150 0 6 154 6 air|fill 0 150 0 5 150 5 oak_fence|fill 0 150 0 5 150 5 stone replace oak_fence|fill 0 100 0 50 160 50 stone|fill 0 150 0 6 154 6 air
setworldspawn 3 150 3|setworldspawn 0 150 0 90|setworldspawn ~ ~ ~ ~|spawnpoint Cid|spawnpoint Cid 1 150 1|spawnpoint Cid 1 150 1 45.5|spawnpoint @a 0 150 0|setworldspawn 0 150 0
tp Cid 1 150 1|tp Cid ~1 ~ ~|tp Cid Bob|tp @a Cid|tp Cid 1.5 150 1.5 90 10|tp Cid ~ ~ ~ ~10 ~-5|tp Cid 2 150 2 facing 0 150 0|tp Cid 3 150 2 facing entity Ann|tp Cid 3 150 2 facing entity Ann eyes|tp Cid 3 150 2 facing entity Cid feet|tp 0 0 0|tp 1 150 2|tp Ann|tp Cid ^1 ^2 ^3|tp Cid 0 30000000 0|tp Cid 30000001 0 0|tp Eve 0 0 0|tp Cid 5 150 5 400 100|tp @a 2 150 2|tp @a[name=Nobody] 1 1 1|tp
op Cid|op Cid|deop Cid|deop Cid|op nobody!|op|ban|ban-ip foo|ban-ip|pardon Cid|pardon-ip 1.2.3|pardon-ip 1.2.3.4|ban-ip 1.2.3.4 for being it|ban-ip 1.2.3.4|banlist|banlist ips|banlist players|pardon-ip 1.2.3.4|banlist
whitelist|whitelist list|whitelist add Bob|whitelist add Bob|whitelist add Ann|whitelist list|whitelist remove Bob|whitelist remove Bob|whitelist on|whitelist on|whitelist off|whitelist off|whitelist reload|whitelist remove Ann
save-all|save-off|save-off|save-on|save-on|setidletimeout 5|setidletimeout 0|setidletimeout -1
xp add Cid 5|xp query Cid points|xp query Cid levels|xp add Cid 3 levels|xp add @a 1|xp set Cid 2 points|xp set Cid 1000 points|xp set Cid -1|xp add Cid -3 points|xp set @a 0 levels|experience query Cid levels|xp query @a levels|xp add Cid|xp|xp add Cid x|xp add Eve 5
gamerule doMobLoot false|summon cow 1 150 1 {NoAI:1b,UUID:[I;1,2,3,4],CustomName:'{"text":"Bess","color":"red"}'}|summon cow 1 150 1 {UUID:[I;1,2,3,4]}|say @e[type=cow]|tp @e[type=cow] 2 150 1|tp @e[type=cow] Cid|tp 00000001-0000-0002-0000-000300000004 3 151 3 90 0|tp Cid @e[type=cow,limit=1]|tp Cid @e[type=cow]|damage @e[type=cow,limit=1] 1|damage @e[type=cow,limit=1] 1 fall|damage Cid 0 cactus by @e[type=cow,limit=1]|gamemode creative @e[type=cow]|give @e[type=cow] stone|kill @e[type=cow,name=Bess]|kill @e[type=cow]
summon|summon cow 1 150|summon pigx|summon player|summon minecraft:fishing_bobber|summon cow 1 30000001 1|summon cow 1 150 1 {|summon cow 1 150 1 {NoAI|summon cow 1 150 1 {NoAI:1b|summon cow 1 150 1 [1]|summon cow 1 150 1 {NoAI:1b} more|summon Cow!|summon item 1 150 1 {Item:{id:"minecraft:stone",count:3},UUID:[I;5,6,7,8],Age:5900s}|say @e[type=item,limit=1]|kill @e[type=!player]|summon tnt 5 200 5 {fuse:3s,UUID:[I;5,6,7,8]}|summon cow 1 150 1 {NoAI:1b,UUID:[I;9,2,3,4]}|say @e[type=cow]|kill @e[type=cow]|summon experience_orb 5 200 5 {Value:3s,UUID:[I;7,2,3,4]}|kill @e[type=!player]
damage Cid 1|damage Cid 1 fall|damage Cid 1 out_of_world|damage Cid 0.5 minecraft:out_of_world at 1 150 1|damage Cid 1 out_of_world by Ann|damage Cid 1 out_of_world by Ann from Bob|damage Cid -1|damage Cid 1 nonsense|damage Cid|damage @a 1|damage Eve 1|damage Cid 1 fall at|damage
kill Eve|kill @e[type=pig]|kill @e[type=item]|kill @e[type=nonsense]|kill @e[type=!player]|kill @a[name=Nobody]
say hi @a|say|me|me is @s|msg Bob hi|msg @a hey @p|msg Eve hi|msg""".replace("\n", "|").split("|"):
            if line != "tp 0 0 0":
                yield name, "run", line
    if part != "out":
        return
    # Whoever is thrown out comes back.
    for name in "Ann", "Rcon":
        for line in "kick Cid", "kick Cid for @p and fun", "ban Cid", "ban Cid", "banlist", "pardon Cid", "ban Cid being too loud", "banlist players", "pardon Cid", "ban eve!", "op eve!":
            yield name, "run", line
            yield "Cid", "back", ""
    yield "Dot", "run", "gamemode spectator"
    yield "Ann", "run", "gamemode creative Dot"
    yield "Cid", "say", "bad \u00a7 one"
    yield "Cid", "back", ""


def chance(r):
    """Something random."""
    name = r.choice(["Ann", "Ann", "Bob", "Bob", "Dot", "Dot", "Rcon", "Rcon", "Cid"])
    def one(good, bad=(), odds=0.15):
        return r.choice(bad) if bad and r.random() < odds else r.choice(good)
    who, place, block = lambda: one(WHO, NO_WHO), lambda: one(PLACES, NO_PLACES), lambda: one(BLOCKS, NO_BLOCKS)
    number = lambda: r.choice(NUMBERS)
    mode = lambda: one(["survival", "creative", "adventure", "spectator"], ["x", "1", "Creative", ""])
    line = r.choice([
        lambda: "gamemode %s %s" % (mode(), who()), lambda: "gamemode " + mode(),
        lambda: "setblock %s %s %s" % (place(), block(), one(["", "keep", "destroy", "replace"], ["x"])),
        lambda: "setblock %s %s" % (place(), block()),
        lambda: "fill %s %s %s %s" % (place(), place(), block(), one(["", "keep", "destroy", "replace", "hollow", "outline", "replace " + block()], ["x"])),
        lambda: "tp %s %s" % (who(), place()), lambda: "tp %s %s" % (who(), who()), lambda: "tp " + place(),
        lambda: "tp %s %s %s %s" % (who(), place(), one(["0", "~", "90", "~5.5", "-300.25"], ["^", "a"]), one(["0", "~", "45", "-91"], ["^", ""])),
        lambda: "tp %s %s facing %s" % (who(), place(), place()), lambda: "tp %s %s facing entity %s %s" % (who(), place(), who(), one(["", "eyes", "feet"], ["x"])),
        lambda: "give %s %s %s" % (who(), one(ITEMS), number()), lambda: "clear %s %s %s" % (who(), one(ITEMS), number()), lambda: "clear " + who(),
        lambda: "time add " + number() + r.choice(["", "s", "t", "d", "x"]), lambda: "time set " + number(), lambda: "time query " + one(["day", "daytime"], ["x"]),
        lambda: "spawnpoint %s %s %s" % (who(), place(), one(["", "90", "~", "~5"], ["^", "a"])),
        lambda: "msg %s %s" % (who(), r.choice(WORDS)), lambda: "say " + r.choice(WORDS), lambda: "me " + r.choice(WORDS),
        lambda: "gamerule %s %s" % (one(["doFireTick", "keepInventory", "snowAccumulationHeight", "playersSleepingPercentage"], ["x", "dofiretick"]), one(["true", "false", "", "5"], ["TRUE", "x", "1"])),
        lambda: "difficulty " + one(["peaceful", "easy", "normal", "hard"], ["x", ""]), lambda: "help " + one([n for n in OURS if n not in ("help", "ban", "clear", "difficulty")], ["x", "tp Ann"]),
        lambda: "xp %s %s %s %s" % (one(["add", "set"], ["x", ""]), who(), number(), one(["", "points", "levels"], ["x"])), lambda: "xp query %s %s" % (who(), one(["points", "levels"], ["x", ""])),
        lambda: "damage %s %s %s" % (who(), one(["0", "0.1", "-1", "1e3"][:2], ["-1", "a", ""]), one(["", "fall", "minecraft:cactus", "fall at 0 150 0", "magic by " + who()], ["x", "fall at", "fall by"])),
        lambda: "spawnpoint", lambda: "list", lambda: "banlist", lambda: "whitelist list"])()
    if r.random() < 0.15:  # Something goes wrong while typing.
        at = r.randrange(len(line) + 1)
        line = r.choice([line[:at], line + " ", line[:at] + " " + line[at:], line[:at] + r.choice("x@[\"~^.,=]!") + line[at:], line + " more"])
    if name != "Rcon" and r.random() < 0.25:
        return name, "ask", "/" + line[:r.randrange(len(line) + 1)].split("[")[0]
    return name, "run", line


def plain(t):
    """A text with everything written the same way: there are several for the same thing."""
    if isinstance(t, dict):
        if set(t) == {""}:
            return plain(t[""])
        t = {k: plain(v) for k, v in t.items()}
        return t["text"] if set(t) == {"text"} else t
    if isinstance(t, list):
        return [plain(v) for v in t]
    return t.hex() if isinstance(t, bytes) else t


class Talker(Client):
    """A client that notes everything that has to do with chat and commands."""

    def __init__(self, port, name, bodies):
        self.name, self.bodies_by_number = name, bodies
        self.noted, self.blocks, self.answered, self.kinds_of_chat = [], [], 0, []
        super().__init__(port, name)

    def take(self, data):
        if self.phase in ("login", "configuration"):
            p = Fields(data)
            if self.packed:
                p = unpacked(data)
                if self.phase == "configuration" and p.varint() == 7 and self.word(p) == "minecraft:chat_type":
                    for _ in range(p.varint()):
                        self.kinds_of_chat.append(self.word(p))
                        if p.recv(1)[0]:
                            read_nbt(p)
            elif p.varint() == 0:
                self.noted.append(("refused", self.word(p)))
                self.gone = True
                return
            return super().take(data)
        p = unpacked(data)
        kind = p.varint()
        if kind == 0x10:
            number = p.varint()
            if number >= 1000:
                self.answered = number
                return
            start, size = p.varint(), p.varint()
            words = []
            for _ in range(p.varint()):
                words.append(self.word(p))
                if p.recv(1)[0]:
                    read_nbt(p)
            self.noted.append(("suggests", start, size, words))
            return
        note = getattr(self, "on_%02x" % kind, None)
        if note:
            note(p)
        if kind == 0x2B:
            super().take(data)
            self.bodies_by_number[self.number] = self.name
        elif kind in (0x26, 0x0C, 0x40):
            super().take(data)
            if kind == 0x40:  # Vanilla ignores whoever hasn't said yes.
                self.send(self.confirm.pop())
        elif kind == 0x1D:
            self.gone = True

    def word(self, p):
        return p.recv(p.varint()).decode()

    def body(self, number):
        return self.bodies_by_number.get(number, "something")

    def kind_of_chat(self, p):
        kind = p.varint()
        return self.kinds_of_chat[kind - 1] if kind else "own", plain(read_nbt(p)), plain(read_nbt(p)) if p.recv(1)[0] else None

    def on_6c(self, p):
        self.noted.append(("system", plain(read_nbt(p)), p.recv(1)[0]))

    def on_1e(self, p):
        self.noted.append(("disguised", plain(read_nbt(p)), self.kind_of_chat(p)))

    def on_39(self, p):
        who, index, signed = p.recv(16).hex(), p.varint(), p.recv(1)[0]
        assert not signed
        said = self.word(p)
        p.recv(16)
        seen = p.varint()
        more = plain(read_nbt(p)) if p.recv(1)[0] else None
        self.noted.append(("said", who, index, said, seen, more, p.varint(), self.kind_of_chat(p)))

    def on_1d(self, p):
        self.noted.append(("kick", plain(read_nbt(p))))

    def on_1f(self, p):
        self.noted.append(("event", self.body(struct.unpack(">i", p.recv(4))[0]), p.recv(1)[0]))

    def on_22(self, p):
        self.noted.append(("game event", p.recv(5).hex()))

    def on_38(self, p):
        self.noted.append(("abilities", p.recv(9).hex()))

    def on_0b(self, p):
        self.noted.append(("difficulty", p.recv(2).hex()))

    def on_56(self, p):
        self.noted.append(("spawn", spot_of(p.recv(8)), p.recv(4).hex()))

    def on_3e(self, p):
        what = p.recv(1)[0]
        if what == 4:
            self.noted.append(("modes", sorted((p.recv(16).hex(), p.varint()) for _ in range(p.varint()))))

    def on_3f(self, p):
        self.noted.append(("look at", p.varint(), struct.unpack(">ddd", p.recv(24)), (self.body(p.varint()), p.varint()) if p.recv(1)[0] else None))

    def on_40(self, p):
        *at, yaw, pitch = struct.unpack(">dddff", p.recv(32))
        self.noted.append(("go", *at, yaw, pitch, p.recv(1)[0]))

    def on_15(self, p):
        window = p.recv(1)[0]
        p.varint()
        self.noted.append(("slot", window, p.data[p.at:].hex()))

    def on_09(self, p):
        self.blocks.append((spot_of(p.recv(8)), p.varint()))

    def on_49(self, p):
        at = int.from_bytes(p.recv(8), "big")
        x, z, y = at >> 42, at >> 20 & 0x3FFFFF, at & 0xFFFFF
        x, z, y = x - (1 << 22 if x >> 21 else 0), z - (1 << 22 if z >> 21 else 0), y - (1 << 20 if y >> 19 else 0)
        for _ in range(p.varint()):
            n = p.varint()
            self.blocks.append(((x * 16 + (n >> 8 & 15), y * 16 + (n & 15), z * 16 + (n >> 4 & 15)), n >> 12))

    def on_28(self, p):
        self.blocks.append(("event", p.data[p.at:].hex()))

    def on_68(self, p):
        what, kind, (*at, loud) = p.varint(), p.varint(), struct.unpack(">iiif", p.recv(16))  # Pitch is random.
        if (kind != 7 or what == 763) and what != 366:  # Of what players sound like, we only have picking things up. Cows moo when they like.
            self.noted.append(("sound", what, kind, at, loud))

    def on_11(self, p):
        nodes = []
        for _ in range(p.varint()):
            flags = p.recv(1)[0]
            next_ = [p.varint() for _ in range(p.varint())]
            into = p.varint() if flags & 8 else None
            name = self.word(p) if flags & 3 else ""
            what = None
            if flags & 3 == 2:
                what = p.varint()
                if what in (1, 2, 3, 4):
                    more = p.recv(1)[0]
                    size = {1: 4, 2: 8, 3: 4, 4: 8}[what]
                    what = what, more, p.recv(size * bin(more).count("1")).hex()
                elif what == 5:
                    what = what, p.varint()
                elif what in (6, 30):
                    what = what, p.recv(1)[0]
                elif what == 42:
                    what = what, p.recv(4).hex()
                elif what in (43, 44, 45, 46):
                    what = what, self.word(p)
            asks = self.word(p) if flags & 16 else None
            nodes.append((name, flags & 4, what, asks, into, next_))
        assert p.varint() == 0 and p.at == len(p.data), "couldn't read the commands"
        def tell(n):
            name, runs, what, asks, into, next_ = nodes[n]
            return name, runs, what, asks, nodes[into][0] if into is not None else None, [tell(k) for k in next_ if nodes[k][0] not in LACKS.get(name, ())]
        self.noted.append(("commands", [tell(n) for n in nodes[0][5] if nodes[n][0] in OURS]))


def unpacked(data):
    p = Fields(data)
    size = p.varint()
    return Fields(compare.zlib.decompress(data[p.at:]) if size else data[p.at:])


class Side:
    """One of the two servers, with everyone on it."""

    def __init__(self, server, port, console):
        self.server, self.port = server, port
        self.rcon, self.players, self.bodies = Rcon(console, PASSWORD), {}, {}
        self.number = 1000

    def join(self, name):
        self.players[name] = Talker(self.port, name, self.bodies)

    def act(self, name, how, what):
        """Sends it. `settle` waits until it was seen to."""
        if name == "Rcon":
            self.reply = self.rcon(what)
            return
        c = self.players[name]
        if how == "say":
            c.send(joined(0x06, text(what) + struct.pack(">qq", int(time.time() * 1000), 0) + b"\0" + varint(0) + bytes(3)))
        elif how == "run":
            c.send(joined(0x04, text(what)))
        elif how == "ask":
            c.send(joined(0x0B, varint(7) + text(what)))

    def poke(self):
        self.number += 1
        for c in self.players.values():
            c.send(joined(0x0B, varint(self.number) + text("/zz")))

    def quiet(self):
        return all(c.gone or c.answered == self.number for c in self.players.values())

    def results(self):
        out = {}
        for name, c in self.players.items():
            # Clients know for themselves how these go on, so we leave them out. Nor do we have all commands.
            c.noted = [n if n[0] != "suggests" or not CLIENTS.search(" ".join(n[3])) else ("suggests", 0, 0, []) for n in c.noted]
            c.noted = [(*n[:3], [w for w in n[3] if n[1] > 1 or w in OURS]) if n[0] == "suggests" else n for n in c.noted]
            c.noted = [n if n[0] != "suggests" or n[3] else ("suggests", 0, 0, []) for n in c.noted]
            out[name] = c.noted, sorted(c.blocks, key=repr)
            c.noted, c.blocks = [], []
        out["Rcon"] = self.__dict__.pop("reply", None)
        return out


def wait(clients, until, limit=20):
    """Like `compare.wait`, but looks at once. There are many short waits here."""
    end = time.monotonic() + limit
    watched = {c.s: c for c in clients}
    while not until():
        assert time.monotonic() < end, "nothing came"
        for s in compare.select.select([s for s, c in watched.items() if not c.gone], [], [], 0.05)[0]:
            watched[s].read()


def settle(sides, ticks):
    """Waits until everything has been seen to, and `ticks` more have passed."""
    everyone = [c for s in sides for c in s.players.values()]
    for last in False, True:  # Once isn't enough: someone may be answered before someone else is heard.
        for s in sides:
            s.poke()
        wait([c for c in everyone if not c.gone], lambda: all(s.quiet() for s in sides))
        if ticks and not last:
            compare.pump([c for c in everyone if not c.gone], time.monotonic() + ticks * 0.05)


def start(folder, binary, home, jar, port):
    """Both servers, each in its own folder with the same operators."""
    ops = [{"uuid": uuid_of(n), "name": n, "level": level, "bypassesPlayerLimit": False} for n, level in NAMES.items() if level]
    own = "online-mode=false\nview-distance=6\nsimulation-distance=6\nserver-ip=127.0.0.1\nenable-rcon=true\nrcon.password=%s\nbroadcast-rcon-to-ops=true\ngamemode=creative\nforce-gamemode=true\nspawn-protection=0\nmax-players=20\ndifficulty=peaceful\n" % PASSWORD
    sides = []
    for i, name in enumerate(("ours", "vanilla")):
        at = os.path.join(folder, name)
        os.mkdir(at)
        said = own + "server-port=%d\nrcon.port=%d\n" % (port + i * 2, port + i * 2 + 1)
        if name == "vanilla":
            said += "".join(line for line in open(home + "/server.properties") if re.match("level-type|generator-settings|enforce-secure-profile|sync-chunk-writes", line))
            open(at + "/eula.txt", "w").write(open(home + "/eula.txt").read())
            for made in "libraries", "versions":
                os.symlink(os.path.abspath(os.path.join(home, made)), os.path.join(at, made))
        open(at + "/server.properties", "w").write(said)
        json.dump(ops, open(at + "/ops.json", "w"))
        command = [binary, "--random-ticks", "0"] if name == "ours" else ["java", "-Xmx1G", "-jar", os.path.abspath(jar), "--nogui"]
        sides.append(saving.Server(command, "taking commands" if name == "ours" else "RCON running", cwd=at))
    return [Side(s, port + i * 2, port + i * 2 + 1) for i, s in enumerate(sides)]


def uuid_of(name):
    h = offline_id(name).hex()
    return "-".join((h[:8], h[8:12], h[12:16], h[16:20], h[20:]))


def logged(side, since):
    """What a server logged, without what they are known to word differently."""
    lines = []
    for line in side.server.said().split("\n")[since:]:
        m = re.match(r"\[[\d:]+\] \[(?:Server thread|Async Chat Thread - #\d+)/INFO\]: (.*)", line)
        if m and not re.match(r"Saving chunks|ThreadedAnvil|com\.mojang|UUID of|/|Named entity|Thread RCON|\[Not Secure\] \[Not", m[1]):
            lines.append(re.sub(r"/127\.0\.0\.1:\d+|entity id \d+|at \([^)]*\)", "...", m[1]))
    return lines


def main():
    args = argparse.ArgumentParser()
    for name in "binary", "home", "jar":
        args.add_argument(name)
    for name, usual in ("steps", 300), ("seed", 1), ("port", 25671):
        args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--part", choices=("everyone", "Ann", "Rcon", "Bob", "out", "random"), default="random")
    args = args.parse_args()
    folder = tempfile.mkdtemp(prefix="bloodcraft-")
    try:
        sys.exit(play(args, folder))
    finally:
        for s in saving.Server.all:
            if s.process.poll() is None:
                s.stop(saving.signal.SIGKILL)
        shutil.rmtree(folder)


def play(args, folder):
    sides = start(folder, os.path.abspath(args.binary), args.home, args.jar, args.port)
    for s in sides:
        for line in "setworldspawn 0 150 0", "gamerule doDaylightCycle false", "gamerule doMobSpawning false", "gamerule announceAdvancements false", "gamerule randomTickSpeed 0", "gamerule doTileDrops false", "gamerule doWeatherCycle false", "gamerule spawnRadius 0", "time set 0":
            s.rcon(line)
    for name in NAMES:
        for s in sides:
            s.join(name)
            wait([s.players[name]], lambda: s.players[name].number is not None and s.players[name].place)
    settle(sides, 4)
    for s in sides:
        s.rcon("tp @a 2 150 2 0 0")
    settle(sides, 4)
    first = [s.results() for s in sides]
    r = random.Random(args.seed)
    steps = [chance(r) for _ in range(args.steps)] if args.part == "random" else list(script(args.part))
    since = [len(s.server.said().split("\n")) - 1 for s in sides]
    if os.environ.get("PLAY"):  # Steps from such a file instead.
        steps = [eval(line) for line in open(os.environ["PLAY"])]
    if os.environ.get("STEPS"):  # To find out what led to a difference.
        with open(os.environ["STEPS"], "w") as f:
            print(*steps, sep="\n", file=f)
    odd, counts, patience, before = [], collections.Counter(), 0, time.monotonic()
    def check(step, got):
        for name in sorted(set(got[0]) | set(got[1])):
            a, b = got[0].get(name), got[1].get(name)
            if a != b:
                odd.append((step, name, a, b))
    # Only what is about them, and once everyone is there the order hardly matters.
    for name in NAMES:
        for i in 0, 1:
            first[i][name] = [n for n in first[i][name][0] if n[0] in ("commands", "event", "difficulty", "abilities")], []
    check(("everyone", "joins", ""), first)
    for step in steps:
        name, how, what = step
        if name in NAMES and not NAMES[name] and how in ("say", "run"):  # Or they would be thrown out for spam.
            now = time.monotonic()
            patience = max(0, patience - (now - before) * 20) + 20
            before = now
            if patience > 150:
                settle(sides, patience - 100)
        if how == "back":
            for s in sides:
                if s.players[name].gone:
                    s.join(name)
                    c = s.players[name]
                    wait([c], lambda: c.gone or c.number is not None and c.place)
                    if not c.gone:
                        s.rcon("tp %s 2 150 2 0 0" % name)
            settle(sides, 4)
            for s in sides:
                got = s.results()
            # How they come in was looked at above. Now only whether they do.
            check(step, [{name: s.players[name].gone} for s in sides])
            continue
        for s in sides:
            s.act(name, how, what)
        counts[how] += 1
        settle(sides, 0 if how == "ask" else 1.5 if how == "say" or re.match("(msg|say|me|tell) ", what) else 0 if re.match("(list|help|time|gamerule|save|banlist|whitelist l)", what) else 2.5)
        got = [s.results() for s in sides]
        if os.environ.get("SPOT"):  # What becomes of one block.
            for i in 0, 1:
                for b in got[i]["Ann"][1]:
                    if str(b[0]) == os.environ["SPOT"]:
                        print("ours" if i == 0 else "vanilla", step, b)
        if re.match("kick|ban", what):  # Vanilla says that they left once their connection has closed, which may be before or after the rest.
            for g in got:
                for name in NAMES:
                    g[name] = sorted(g[name][0], key=repr), g[name][1]
        check(step, got)
    logs = [logged(s, n) for s, n in zip(sides, since)]
    for s in sides:
        s.act("Rcon", "run", "stop")
        s.server.process.wait(60)
    lists = []
    for name in "ops", "whitelist", "banned-players", "banned-ips":
        pair = [json.load(open("%s/%s/%s.json" % (folder, side, name))) for side in ("ours", "vanilla")]
        for l in pair:
            for one in l:
                one.pop("created", None)
        # Java keeps them in the order of its hash tables, and nobody looks at that.
        pair = [sorted(json.dumps(one, sort_keys=True) for one in l) for l in pair]
        if pair[0] != pair[1]:
            lists.append((name, pair))
    print("%d steps:" % sum(counts.values()), dict(counts))
    shown = 0
    for step, name, a, b in odd:
        shown += 1
        if shown > int(os.environ.get("SHOW", 12)):
            break
        print("\n%s %s %r, as %s sees it:" % (*step, name))
        print("  ours   ", short(a, b))
        print("  vanilla", short(b, a))
    for name, pair in lists:
        print(name, "differs:", *pair)
    logs = [sorted(l) if args.part == "out" else l for l in logs]
    different = [(i, a, b) for i, (a, b) in enumerate(zip(*logs)) if a != b][:3]
    if different or len(logs[0]) != len(logs[1]):
        print("the logs differ:", len(logs[0]), len(logs[1]), *different, sep="\n  ")
    print("\n%d things were seen differently, and %d lists; %d lines logged" % (len(odd), len(lists), len(logs[0])))
    return bool(odd or lists or different or len(logs[0]) != len(logs[1]))


def apart(a, b):
    """Where two command trees differ."""
    for one, other in zip(a, b):
        if one != other:
            return apart(one, other) if isinstance(one, list) and isinstance(other, list) or isinstance(one, tuple) and one[0] == other[0] and len(one) == len(other) == 6 and one[:5] == other[:5] else (one, other)
    return a, b


def short(a, b):
    """Only what differs, if there is much of it."""
    if isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b) == 2:
        trees = [next((v[1] for v in x[0] if v[0] == "commands"), None) for x in (a, b)]
        if all(trees) and trees[0] != trees[1]:
            return "commands, where they differ: %r" % (apart(*trees)[0],)
        return "; ".join(repr([v for v in x if v not in y] or ("the same" if x == y else ["in another order"] + [str(v)[:110] for v in x] if len(x) == len(y) else "%d of the same" % len(x)))[:900] for x, y in zip(a, b))
    return repr(a)[:900]


if __name__ == "__main__":
    main()
