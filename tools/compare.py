#!/usr/bin/env python3
"""Plays the same game on Bloodcraft and on a real vanilla 1.21 server, and compares every answer.

usage: python3 tools/compare.py OURS_PORT VANILLA_PORT RCON_PORT RCON_PASSWORD [--game walk|fly|build|rail|sign|use|redstone|string|flow|grass|light|meet|clutter|leave]
           [--players N] [--steps N] [--seed N] [--saves OURS_WORLD VANILLA_WORLD]

Start ours with --online no.

walk moves around in adventure mode, so ours must run with --mode adventure. fly does the same in creative
mode, and build breaks and places blocks. rail does that with rails only, and sign with signs, which players also write on
and color. use does it with doors, switches, beds and cake, which players mostly click on. redstone builds circuits at random, and does
things to them. In string they put up tripwires, walk through those and cut them. flow does that by the shore while water
flows and sand falls, and meet compares what players know about each other. Both servers
must then have the same view distance, so run ours with --view 6 if vanilla's is 6. Grass spreads at random, so run
ours with --random-ticks 0 in every game but grass, which compares how fast it does and needs --random-ticks 60.

clutter plays nothing. It strews slabs, fences, slime and the like over vanilla's world and saves it. Give ours a copy of
that world's folder, and walk then runs into all of them, on both alike. leave needs such a world too, with ours in creative
mode. Players land on those blocks, jump, slide or float, and leave at some point. How fast they were is something
servers only tell in what they save, so it compares that.

Both servers must be on this machine. docs/ticking.md says how to set up the vanilla one. Its world is
overwritten around the origin, so give it one of its own.
"""
import argparse, collections, gzip, json, math, os, random, re, select, socket, struct, sys, time, zlib

from ping import BRAND, CLIENT_INFO, hello, joined, known_packs, login_start, offline_id, unpack, varint

NAMES = {1: "stone", 9: "grass_block", 10: "dirt", 79: "bedrock", 80: "water", 112: "sand", 24905: "deepslate"}
PISTONS = 1098, 1099, 1396  # How packets count the sounds of pistons, and of string that comes off, which are as high as they like.
REACH = 2  # Chunks copied each way from the origin.
LOW, HIGH = 8 - REACH * 16, 8 + REACH * 16  # Players turn back here, a safe way from where the copy ends.
TICK = 0.05
# What players like to do, as the kinds in `Pair.step`. Some do anything at all, some mostly walk and
# sneak, some hang in the air until they are thrown out, and some dive.
MOODS = (range(16), (0, 1, 2, 3, 4, 5, 6, 7, 8, 12), (0, 1, 2, 14), (0, 1, 2, 5, 6, 6, 7, 9, 12, 12, 13))


FLIES = [tuple(m) + (15, 15) for m in MOODS]
BUILDS = "build", "rail", "sign", "use", "redstone", "string", "flow", "light"  # Games in which blocks change.
EDGE = 7  # How far the light game's watchers see. Vanilla shows one chunk more than its view distance.
SHEARS = 983
FALL = [57, 60, 61] + list(range(571, 587))  # Sand, red sand, gravel and concrete powder.
LAMPS = [int(n) for n in re.findall(r"^    \((\d+), (?:5863|10724|18610|19449|26563|26566|26569|519), ", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/item.blood")).read(), re.M)]  # And glass.
KINDS, CALLED = {}, {}  # Items by what placing them does, and by name.
for n, kind, name in re.findall(r"^    \((\d+), \d+, \.(\w+), \d+\), // (\w+)", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/item.blood")).read(), re.M):
    if re.match(r"(?!dead).*_coral", name):
        continue  # Out of water it dies at a random moment.
    if name == "tnt":
        continue  # What is left of a place where that went off is up to chance. tools/blasts.py has it.
    KINDS.setdefault(kind, []).append(int(n))
    CALLED[name] = int(n)
SHAPES = "Slab", "Stairs", "Linked", "Linked", "Soaks", "Chain", "Mushroom", "Leaves", "Pillar", "Cube"
HOLD = "Upright", "Ladder", "Lantern", "Cluster", "Vein", "Few", "Petals", "Layers", "Tall", "Seagrass", "Sign", "Hanging"  # What needs something to hold on to.
SOILS = [CALLED[n] for n in "dirt grass_block podzol mycelium moss_block mud clay sand red_sand terracotta soul_soil soul_sand netherrack crimson_nylium stone packed_ice glass oak_leaves".split()]
PLANTS = [n for name, n in CALLED.items() if re.search("dandelion|poppy|orchid|allium|bluet|tulip|daisy|cornflower|lily|rose|torchflower|dead_bush|short_grass|fern|fungus|roots|sprouts|azalea$|brown_mushroom$|red_mushroom$|spore|carpet", name)]
RAILS = [CALLED[n] for n in "rail rail rail powered_rail powered_rail activator_rail detector_rail redstone_block stone".split()]
SIGNS = KINDS["Sign"] + KINDS["Hanging"] * 2 + [CALLED[n] for n in "stone oak_fence oak_slab iron_bars chain".split()] * 2 + [941, 942, 942, 1221] * 2 + list(range(944, 960)) + [0] * 8  # Ink, honeycomb and dyes too.
DOORS = KINDS["Door"] + KINDS["Trapdoor"] + KINDS["Gate"] + KINDS["Switch"] * 2 + [CALLED["lever"]] * 12 + KINDS["Bed"] + [CALLED["cake"]] * 6 + [CALLED[n] for n in "candle red_candle iron_door iron_trapdoor redstone_block stone oak_planks glass oak_slab cobblestone_wall oak_fence ladder powered_rail rail dandelion".split()] * 3 + [0] * 40
PLATES = [n for name, n in CALLED.items() if name.endswith("_pressure_plate")]
CIRCUITS = [n for name, many in (("redstone", 12), ("repeater", 5), ("comparator", 4), ("redstone_torch", 5), ("observer", 3), ("redstone_lamp", 2), ("copper_bulb", 1), ("waxed_copper_bulb", 1), ("note_block", 2),
    ("target", 1), ("lever", 4), ("stone_button", 2), ("oak_button", 1), ("redstone_block", 3), ("stone", 6), ("glass", 2), ("oak_slab", 1), ("oak_stairs", 1), ("cake", 2), ("iron_door", 1), ("oak_trapdoor", 2), ("oak_fence_gate", 1),
    ("piston", 4), ("sticky_piston", 6), ("slime_block", 2), ("honey_block", 2), ("powered_rail", 1), ("rail", 1), ("sand", 1), ("dirt", 1), ("gold_block", 1), ("string", 8), ("tripwire_hook", 6)) for n in [CALLED[name]] * many] + [SHEARS] * 2 + PLATES + [0] * 12
WORDS = "", "", "", "Hello", "\u00a7cred \u00a7lbold\u00a7", "\"quoted\" \\ {}", "\u00e9\u4e2d\u2028", "\U0001F600!", "tab\tand \x01", "{\"text\":\"x\"}", "w" * 384
ITEMS = [n for name, n in CALLED.items() if name != "daylight_detector"]  # The sun only stands still in the vanilla world.


class Rcon:
    """Vanilla's remote console."""

    def __init__(self, port, password):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=30)
        self.send(3, password)
        assert self.receive()[0] != -1, "wrong rcon password"

    def send(self, kind, text):
        data = struct.pack("<ii", 7, kind) + text.encode() + b"\0\0"
        self.s.sendall(struct.pack("<i", len(data)) + data)

    def receive(self):
        size = struct.unpack("<i", self.s.recv(4, socket.MSG_WAITALL))[0]
        data = self.s.recv(size, socket.MSG_WAITALL)
        return struct.unpack("<i", data[:4])[0], data[8:-2].decode()

    def __call__(self, text):
        self.send(2, text)
        return self.receive()[1]


class Fields:
    def __init__(self, data):
        self.data, self.at = data, 0

    def recv(self, n):
        self.at += n
        return self.data[self.at - n:self.at]

    def varint(self):
        n = shift = 0
        while True:
            b = self.recv(1)[0]
            n |= (b & 127) << shift
            shift += 7
            if b < 128:
                return n


class Client:
    """One player on one server. `heard` collects what the server said about where they are."""

    def __init__(self, port, name, keep_chunks=False):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buffer = bytearray()
        self.phase, self.packed = "login", False
        self.heard, self.confirm = [], []
        self.chunks = Chunks() if keep_chunks else None
        self.light = {} if keep_chunks else None  # For each chunk, 26 sections lit by the sky and 26 lit by blocks.
        self.count, self.gone, self.updates = 0, False, 0
        self.listening, self.told = False, 0  # Whether to note what is said about blocks.
        self.place = None
        self.open = []  # Signs it was shown the screen for.
        self.falling = None  # What is in the air, by its number, if anyone wants to know.
        self.blasts = None  # What tools/blasts.py wants to know: everything about TNT, and when it came.
        self.first = dict.fromkeys(("fell first", "blocks first"), 0)
        self.ticks = []  # When some of the server's ticks began.
        self.bodies = None  # What it knows about players, by their number, if anyone wants to know.
        self.number, self.news = None, []
        self.lost, self.blinks = {}, 0  # When it lost sight of someone, and how many came back in the same tick.
        self.kinds = dict.fromkeys(sorted(PEOPLE), 0)  # How many of each packet about players came.
        self.s.sendall(hello(2) + login_start(name))

    def send(self, data):
        if not self.gone:
            try:
                self.s.sendall(data)
            except OSError:
                self.gone = True

    def read(self):
        """Takes in what has arrived."""
        try:
            data = self.s.recv(1 << 20)
        except OSError:
            data = b""
        if not data:
            self.gone = True
        self.buffer += data
        at = 0
        while True:
            size = shift = 0
            start = at
            while start < len(self.buffer):
                b = self.buffer[start]
                size |= (b & 127) << shift
                shift += 7
                start += 1
                if b < 128:
                    break
            else:
                break
            if start + size > len(self.buffer):
                break
            self.take(bytes(self.buffer[start:start + size]))
            at = start + size
        del self.buffer[:at]

    def take(self, data):
        p = Fields(data)
        if self.packed:
            size = p.varint()
            if size > 2000 and self.phase == "play" and self.chunks is None and self.light is None and self.blasts is None:
                self.count += 1  # Only chunks are this big, and unpacking them takes too long.
                return
            p = Fields(zlib.decompress(data[p.at:]) if size else data[p.at:])
        kind = p.varint()
        if self.phase == "login":
            if kind == 3:
                self.packed = True
            else:
                assert kind == 2, "login refused"
                self.phase = "configuration"
                self.send(joined(3) + CLIENT_INFO + BRAND)
        elif self.phase == "configuration":
            if kind == 0x0E:
                self.send(known_packs("1.21"))
            elif kind == 4:
                self.send(joined(4, p.recv(8)))
            elif kind == 3:
                self.phase = "play"
                self.send(joined(3))
        elif kind == 0x26:
            self.send(joined(0x18, p.recv(8)))
        elif kind == 0x0C:
            self.send(joined(8, struct.pack(">f", 64.0)))
        elif kind == 0x64:
            self.ticks.append(time.monotonic())
        elif kind == 0x27:
            self.count += 1
            if self.chunks is not None:
                read_blocks(p, self.chunks, self.light)
            elif self.light is not None:
                read_blocks(p, None, self.light)
        elif kind == 0x2A and self.light is not None:
            self.updates += 1
            read_light(p, self.light.setdefault((signed(p.varint()), signed(p.varint())), [None] * 52))
        elif kind == 0x2B:
            self.number = struct.unpack(">i", p.recv(4))[0]
        elif self.blasts is not None and kind in (0x01, 0x20, 0x2E, 0x42, 0x58, 0x5A, 0x70):
            self.blasts.append((time.monotonic(), kind, p.data[p.at:]))
        elif self.bodies is not None and kind in PEOPLE:
            self.hear_people(kind, p)
        elif self.falling is not None and kind in (0x01, 0x2E, 0x42, 0x58, 0x5A, 0x70):
            self.hear_falling(kind, p)
        elif self.listening and kind in (0x03, 0x05, 0x07, 0x08, 0x09, 0x28, 0x34, 0x49, 0x68, 0x6C):
            self.hear_blocks(kind, p)
        elif kind == 0x1D:
            data = p.data[p.at:]
            at = data.find(b"multiplayer.")
            self.heard.append(("kick", data[at:].split(b"\0")[0].decode() if at >= 0 else repr(data)))
            self.gone = True
        elif kind == 0x40:
            where = struct.unpack(">dddffb", p.recv(33))
            self.heard.append(("go",) + where)
            self.place = where[:3]
            self.confirm.append(joined(0, varint(p.varint())))


    def hear_people(self, kind, p):
        """Keeps up with how other players look, the way a client does."""
        self.kinds[kind] += 1
        if kind == 0x42:
            for _ in range(p.varint()):
                who = p.varint()
                self.bodies.pop(who, None)
                self.lost[who] = time.monotonic()
            return
        if kind == 0x3D:
            for _ in range(p.varint()):
                self.news.append(("off the list", p.recv(16).hex()))
            return
        if kind == 0x6C:
            self.news.append(("chat", p.data[p.at:].hex()))
            return
        who = struct.unpack(">i", p.recv(4))[0] if kind == 0x1F else p.varint()
        if kind == 0x01:
            self.blinks += time.monotonic() - self.lost.get(who, 0) < TICK / 2
            b = self.bodies[who] = Someone(p.recv(16).hex())
            assert p.varint() == 128, "not a player"
            b.place = list(struct.unpack(">ddd", p.recv(24)))
            b.pitch, b.yaw, b.head = p.recv(3)
            p.varint()
            b.speeds.append(struct.unpack(">hhh", p.recv(6)))
            return
        if who not in self.bodies:
            assert who == self.number, "news of somebody never seen: 0x%02X" % kind
            self.bodies[who] = Someone("self")
        b = self.bodies[who]
        if kind in (0x2E, 0x2F):  # Steps, in 4096ths of a block.
            for i, by in enumerate(struct.unpack(">hhh", p.recv(6))):
                if by:
                    b.place[i] = (math.floor(b.place[i] * 4096 + 0.5) + by) / 4096
        if kind == 0x70:
            b.place = list(struct.unpack(">ddd", p.recv(24)))
        if kind in (0x2F, 0x30, 0x70):
            b.yaw, b.pitch = p.recv(2)
        if kind in (0x2E, 0x2F, 0x30, 0x70):
            b.grounds.add(p.recv(1)[0])
        elif kind == 0x48:
            b.head = p.recv(1)[0]
        elif kind == 0x5A:
            b.speeds.append(struct.unpack(">hhh", p.recv(6)))
        elif kind == 0x03:
            b.did.append(p.recv(1)[0])
        elif kind == 0x1F:
            b.did.append("event %d" % p.recv(1)[0])
            if b.did[-1] == "event 55":
                b.hands[0], b.hands[1] = b.hands[1], b.hands[0]
        elif kind == 0x5B:
            more = True
            while more:
                slot = p.recv(1)[0]
                more, slot = slot > 127, slot & 127
                count = p.varint()
                b.hands[slot] = (count, p.varint(), p.varint(), p.varint()) if count else (0,)
        elif kind == 0x58:
            while (what := p.recv(1)[0]) != 255:
                how = p.varint()
                b.looks[what] = struct.unpack(">f", p.recv(4))[0] if how == 3 else p.varint()
                assert how in (0, 1, 3, 8, 21), "unknown kind of metadata: %d of kind %d" % (what, how)
        elif kind == 0x75:
            for _ in range(p.varint()):
                what, usual = p.varint(), struct.unpack(">d", p.recv(8))[0]
                b.able[what] = usual, sorted((p.recv(p.varint()), struct.unpack(">d", p.recv(8))[0], p.recv(1)[0]) for _ in range(p.varint()))

    def hear_falling(self, kind, p):
        """Notes news of blocks in the air. Their numbers may differ, so each goes by where it began."""
        if kind == 0x42:
            for _ in range(p.varint()):
                if (what := self.falling.pop(p.varint(), None)):
                    self.heard.append(("gone", what))
            return
        who = p.varint()
        if kind == 0x01:
            p.recv(16)
            if p.varint() == 40:
                place, turn, state = p.recv(24), p.recv(3), p.varint()
                self.falling[who] = struct.unpack(">ddd", place) + (state,)
                self.heard.append(("falls", self.falling[who], turn.hex(), p.recv(6).hex()))
                self.first["blocks first" if any(h[0] == "blocks" for h in self.heard) else "fell first"] += 1
        elif who in self.falling:
            self.heard.append(("in the air", kind, self.falling[who], p.data[p.at:].hex()))

    def hear_blocks(self, kind, p):
        if kind == 0x05:  # Only once all news about blocks is out, so note how much came before.
            self.heard.append(("done", p.varint(), self.told))
            self.told = 0
        elif kind == 0x03:
            if p.varint() == self.number:
                self.heard.append(("swing", p.recv(1)[0]))
        elif kind == 0x07:
            self.heard.append(("sign", spot_of(p.recv(8)), p.varint(), sign_text(read_nbt(p))))
        elif kind == 0x34:
            self.open = self.open[-3:] + [spot_of(p.recv(8))]
            self.heard.append(("edit", self.open[-1], p.recv(1)[0]))
        elif kind == 0x08:
            self.heard.append(("does", spot_of(p.recv(8)), p.recv(2).hex(), p.varint()))
        elif kind == 0x09:
            self.told += 1
            self.heard.append(("block", spot_of(p.recv(8)), p.varint()))
        elif kind == 0x49:
            self.told += 1
            self.heard.append(("blocks", p.recv(8).hex(), tuple(sorted(p.varint() for _ in range(p.varint())))))
        elif kind == 0x28:
            self.heard.append(("broke", p.recv(4).hex(), spot_of(p.recv(8)), p.recv(5).hex()))
        elif kind == 0x68:
            sound, group = p.varint(), p.varint()
            if group in (2, 4):  # Notes and blocks. The last eight bytes are random.
                *where, loud, pitch = struct.unpack(">iiiff", p.recv(20))
                if loud in (0.5, 1) and 0.9 <= pitch < 1:  # Doors, chests and the like, which sound a bit different every time.
                    pitch = "about 0.95"
                self.heard.append(("sound", sound, (*where, loud, 0 if sound in PISTONS else pitch)))
        elif p.data[-1] == 1 or b"set_spawn" in p.data:
            self.heard.append(("bar", p.data[p.at:]))


PEOPLE = {0x01, 0x03, 0x1F, 0x2E, 0x2F, 0x30, 0x3D, 0x42, 0x48, 0x58, 0x5A, 0x5B, 0x6C, 0x70, 0x75}


class Someone:
    """What one player knows about another, or about themselves."""

    def __init__(self, who):
        self.who, self.new = who, True  # New: they weren't in sight for the whole round.
        self.doubt = False  # Whether they swapped hands just as they came into sight.
        self.place, self.yaw, self.pitch, self.head = None, 0, 0, 0
        self.hands, self.able = {0: (0,), 1: (0,)}, {}
        self.looks = {0: 0, 6: 0, 9: 20.0, 17: 0, 18: 1}
        self.grounds, self.did, self.speeds = set(), [], []

    def unlike(self, other):
        """What differs from what the other server said."""
        out = []
        if self.place and max(abs(a - b) for a, b in zip(self.place, other.place)) > 2.5 / 4096:
            out.append(("place", self.place, other.place))
        for what in "yaw", "pitch", "head":  # Which way they are rounded depends on how they were told.
            a, b = getattr(self, what), getattr(other, what)
            if (a - b + 1) % 256 > 2:
                out.append((what, a, b))
        for what in ("hands", "able", "looks") + (() if self.new or other.new else ("did", "speeds")):
            a, b = getattr(self, what), getattr(other, what)
            if what in ("looks", "able"):  # Ours have no lungs yet, and a weapon doesn't change their attack speed.
                a, b = ({k: v for k, v in d.items() if k != {"looks": 1, "able": 4}[what]} for d in (a, b))
            if what == "hands":
                # Someone who swaps hands in the tick they come into sight may be shown the wrong way round.
                # Vanilla does this too, but not for the same ones, since we look for them once a tick.
                self.doubt = a != b and (self.new or other.new or self.doubt)
                if self.doubt:
                    continue
            if a != b:
                out.append((what, repr(a), repr(b)))  # As they are now.
        return out


def spot(x, y, z):
    return struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF)


def spot_of(data):
    n = struct.unpack(">q", data)[0]
    return n >> 38, (n & 0xFFF ^ 0x800) - 0x800, (n >> 12 & 0x3FFFFFF ^ 0x2000000) - 0x2000000


def outcome(heard):
    """What a player knows in the end, however the news was split over ticks."""
    blocks, done, rest = {}, 0, []

    def block(at, state):
        blocks[at] = state
        if state not in SIGN_STATES and not 1688 <= state < 1944:  # Nor a bed.
            blocks.pop(("sign", at), None)

    for what, *more in heard:
        if what == "block":
            block(*more)
        elif what == "sign":
            blocks["sign", more[0]] = more[1:]
        elif what == "blocks":
            n = int(more[0], 16)
            x, z, y = ((n >> at & (1 << wide) - 1 ^ 1 << wide - 1) - (1 << wide - 1) for at, wide in ((42, 22), (20, 22), (0, 20)))
            for b in more[1]:
                block((x * 16 + (b >> 8 & 15), y * 16 + (b & 15), z * 16 + (b >> 4 & 15)), b >> 12)
        elif what == "done":
            done = max(done, more[0])
        else:
            rest.append((what, *more))
    return blocks, done, sorted(rest, key=str)


def signed(n):
    return n - (1 << 32) if n >> 31 else n


def read_nbt(p, kind=None):
    """Reads NBT without a name, as packets have it."""
    kind = p.recv(1)[0] if kind is None else kind
    if kind == 0:  # Nothing at all.
        return {}
    if kind in (1, 2, 3, 4, 5, 6):
        form = ">" + " bhiqfd"[kind]
        return struct.unpack(form, p.recv(struct.calcsize(form)))[0]
    if kind == 8:  # Java writes the halves of long characters on their own.
        return p.recv(struct.unpack(">H", p.recv(2))[0]).decode("utf-8", "surrogatepass").encode("utf-16", "surrogatepass").decode("utf-16")
    if kind == 9:
        kind = p.recv(1)[0]
        return [read_nbt(p, kind) for _ in range(struct.unpack(">i", p.recv(4))[0])]
    if kind == 10:
        out = {}
        while (kind := p.recv(1)[0]) != 0:
            name = read_nbt(p, 8)
            out[name] = read_nbt(p, kind)
        return out
    width = {7: 1, 11: 4, 12: 8}[kind]
    return p.recv(width * struct.unpack(">i", p.recv(4))[0])


def sign_text(of):
    """What is on a sign, in a fixed order. There are several ways to write the same line."""
    if not of:
        return "nothing"
    for side in "front_text", "back_text":
        of[side]["messages"] = [json.loads(line) for line in of[side]["messages"]]
    return json.dumps(of, sort_keys=True)


class Chunks(dict):
    """The blocks of chunks, how far down rain falls in them, and what is on signs."""

    def __init__(self):
        self.rain, self.signs = {}, {}


def read_blocks(p, chunks, light):
    """Reads a chunk. Without `chunks`, only the light in it."""
    x, z = struct.unpack(">ii", p.recv(8))
    if chunks is not None and max(abs(x), abs(z)) > REACH:
        return
    assert p.recv(2) == b"\x0a\x0c"  # Heightmaps: up to three long arrays.
    p.at -= 1
    while (tag := p.recv(1)[0]) != 0:
        assert tag == 12
        name = p.recv(struct.unpack(">H", p.recv(2))[0])
        tops = p.recv(8 * struct.unpack(">i", p.recv(4))[0])
        if chunks is not None and name == b"MOTION_BLOCKING":
            chunks.rain[x, z] = tops
    size = p.varint()
    end = p.at + size
    if chunks is not None:
        blocks = []
        for _ in range(24):
            p.recv(2)
            blocks += unpack(p, 4096, 8)
            unpack(p, 64, 3)
        chunks[x, z] = blocks
    p.at = end
    for _ in range(p.varint()):
        at, y, kind = p.recv(1)[0], struct.unpack(">h", p.recv(2))[0], p.varint()
        what = read_nbt(p)
        if chunks is not None and kind in (7, 8, 24):
            chunks.signs[x * 16 + (at >> 4), y, z * 16 + (at & 15)] = kind, sign_text(what)
    light[x, z] = [None] * 52
    read_light(p, light[x, z])


def read_light(p, light):
    masks = []
    for _ in range(4):
        masks.append(sum(struct.unpack(">Q", p.recv(8))[0] << 64 * i for i in range(p.varint())))
    for kind in 0, 1:
        for i in range(26):
            if masks[kind + 2] >> i & 1:
                light[kind * 26 + i] = bytes(2048)
        lit = [i for i in range(26) if masks[kind] >> i & 1]
        assert p.varint() == len(lit)
        for i in lit:
            assert p.varint() == 2048
            light[kind * 26 + i] = p.recv(2048)


def wait(clients, until, limit=20):
    end = time.monotonic() + limit
    while not until():
        assert time.monotonic() < end, "gave up waiting"
        pump(clients, time.monotonic() + 0.05)


def pump(clients, until):
    """Reads whatever arrives until a moment."""
    watched = {c.s: c for c in clients if not c.gone}
    while (left := until - time.monotonic()) > 0:
        for s in select.select(list(watched), [], [], left)[0]:
            if time.monotonic() > until:
                return
            watched[s].read()
            if watched[s].gone:
                del watched[s]
        if not watched:
            time.sleep(max(0, until - time.monotonic()))


class Beat:
    """Moments that are well inside a tick on both servers, one for each tick. Whatever is sent then
    meets the same number of ticks on both, so they can be compared exactly."""

    def __init__(self, pairs):
        clients = [c for p in pairs for c in p.both]
        for c in clients:
            c.ticks = []
        wait(clients, lambda: all(len(c.ticks) >= 3 for p in pairs[:4] for c in p.both))
        ours, vanilla = (self.phase([p.both[i] for p in pairs[:4]]) for i in (0, 1))
        apart = (vanilla - ours + TICK / 2) % TICK - TICK / 2
        self.due = ours + apart / 2 + TICK / 2
        if abs(apart) > TICK * 0.4:  # The middle is too close to both: use the other side.
            self.due += TICK / 2
        self.due += (time.monotonic() - self.due) // TICK * TICK  # Measuring took a few seconds.
        self.missed = 0

    @staticmethod
    def phase(clients):
        """When ticks begin. Late readings only ever look later, so the earliest is right."""
        first = clients[0].ticks[0]
        return first + min((t - first + TICK / 2) % TICK - TICK / 2 for c in clients for t in c.ticks)

    def step(self, clients, pairs, late=False):
        """Sends what `pairs` planned at the next moment, and compares the answers. Ticks that are
        already over are skipped, on both alike. `late` compares what came since the last moment instead,
        for answers that only come with the next tick."""
        self.due += TICK
        pump(clients, self.due)
        while time.monotonic() > self.due + 0.003:  # Reading took too long: the moment has passed.
            self.due += TICK
            self.missed += 1
            pump(clients, self.due)
        if late:
            for p in pairs:
                p.check()
        for p in pairs:
            if p.log[-1] == "leave":
                for c in p.both:
                    c.s.shutdown(socket.SHUT_RDWR)
                    c.gone = True
                continue
            p.send()
        if late:
            return
        pump(clients, time.monotonic() + 0.02)
        if any(heard[0] == "kick" for p in pairs for c in p.both for heard in c.heard):
            # Vanilla stops for a moment to save whoever it kicks, so everyone waits for it. Its ticks
            # catch up, so both servers still run as many.
            pump(clients, time.monotonic() + 8 * TICK)
            self.due += 10 * TICK
        for p in pairs:
            p.check()


def look_around(port):
    """Joins and returns the blocks near the origin, and where the player stands."""
    c = Client(port, "Copier%d" % os.getpid(), keep_chunks=True)
    c.listening = True
    wait([c], lambda: len(c.chunks) == (REACH * 2 + 1) ** 2 and c.place)
    pump([c], time.monotonic() + 0.5)  # They may be standing on a pressure plate.
    for (x, y, z), state in ((at, state) for at, state in outcome(c.heard)[0].items() if at[0] != "sign"):
        if (x >> 4, z >> 4) in c.chunks:
            c.chunks[x >> 4, z >> 4][(y + 64) << 8 | (z & 15) << 4 | x & 15] = state
    c.s.close()
    return c.chunks, c.place


def look_at_light(port):
    """Joins and returns the light near the origin, leaving out the outermost chunks. What is next to those differs."""
    c = Client(port, "Lighter%d" % (time.time() % 1e6))
    c.light = {}
    want = [(x, z) for x in range(1 - REACH, REACH) for z in range(1 - REACH, REACH)]
    wait([c], lambda: all(at in c.light for at in want))
    c.s.close()
    return {at: c.light[at] for at in want}


def unlike(ours, vanilla):
    """In how many sections and blocks light differs, and an example."""
    sections, blocks, example = 0, 0, None
    for at in ours:
        for i, (a, b) in enumerate(zip(ours[at], vanilla[at])):
            if a == b:
                continue
            sections += 1
            if a is None or b is None:
                example = example or (at, i, "only one has it", a and set(a), b and set(b))
                continue
            for k in range(4096):
                m, n = a[k >> 1] >> (k & 1) * 4 & 15, b[k >> 1] >> (k & 1) * 4 & 15
                if m != n:
                    blocks += 1
                    example = example or ("blocks" if i >= 26 else "sky", at[0] * 16 + k % 16, (i % 26 - 5) * 16 + (k >> 8), at[1] * 16 + (k >> 4) % 16, "%d, but vanilla has %d" % (m, n))
    return sections, blocks, example


def every_state():
    """All blocks by name: the first state, and what each property may be. The last one changes fastest."""
    text = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src/names.blood")).read()
    for first, _, name, has in re.findall(r'^    \((\d+), (\d+), "(\w+)", "(.*)"\),', text, re.M):
        yield int(first), name, [(p.split("=")[0], p.split("=")[1].split(",")) for p in has.split(";") if p]


SIGN_STATES = {s for first, name, has in every_state() if name.endswith("_sign") for s in range(first, first + math.prod(len(v) for _, v in has))}
# What `clutter` strews, by what the name ends in.
CLUTTER = "_slab", "_stairs", "_fence", "_fence_gate", "_wall", "_pane", "_carpet", "iron_bars", "chain", "slime_block", "honey_block", "ice", "soul_sand", "magma_block", "mud", "_grate", "_leaves", "glass", "ladder", "ladder", "vine", "vines_plant", "_bed", "_bed", "_door", "_trapdoor", "_button", "cake"


def clutter(rcon, chunks, seed):
    """Strews blocks over the ground, up to four high, and into the water."""
    r = random.Random(seed)
    def put(x, y, z, name, state):
        rcon("setblock %d %d %d %s[%s]" % (x, y, z, name, ",".join("%s=%s" % p for p in state)))

    kinds = {end: [(name, has) for _, name, has in every_state() if name.endswith(end) and not name.startswith("infested")] for end in CLUTTER}
    rcon("tick unfreeze")
    for (cx, cz), blocks in chunks.items():
        for i in range(256):
            x, z = cx * 16 + (i & 15), cz * 16 + (i >> 4)
            y = max(y for y in range(384) if blocks[y << 8 | i] not in (0, 80)) - 64
            if not (LOW < x < HIGH and LOW < z < HIGH) or r.random() < 0.35:
                continue
            if max(abs(x), abs(z)) < 3:  # Whoever arrives in the air falls before we know when each server's ticks are.
                continue
            wet = blocks[(y + 65) << 8 | i] == 80
            for up in range(r.choice((0, 0, 1)), r.choice((1, 2, 2, 3, 5))):
                name, has = r.choice(kinds[r.choice(("soul_sand", "magma_block") if wet and up == 0 else CLUTTER)])
                state = [(k, r.choice(v)) for k, v in has if k != "waterlogged"] + [("waterlogged", "true" if wet and r.random() < 0.7 else "false") for k, _ in has if k == "waterlogged"]
                put(x, y + up, z, name, state)
                facing = dict(state).get("facing")
                if name.endswith("_bed"):  # Both parts, or half a bed breaks as soon as anything moves.
                    part = dict(state)["part"]
                    ahead = 1 if part == "foot" else -1
                    dx, dz = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[facing]
                    put(x + dx * ahead, y + up, z + dz * ahead, name, [(k, v if k != "part" else "head" if part == "foot" else "foot") for k, v in state])
                elif name.endswith("_door"):
                    half = dict(state)["half"]
                    put(x, y + up + (1 if half == "lower" else -1), z, name, [(k, v if k != "half" else "upper" if half == "lower" else "lower") for k, v in state])
                elif name == "ladder" and r.random() < 0.7:  # Open trapdoors are like more of the ladder below, if they face the same way.
                    facing = facing if r.random() < 0.7 else r.choice(("north", "south", "west", "east"))
                    put(x, y + up + 1, z, "oak_trapdoor", [("facing", facing), ("half", r.choice(("top", "bottom"))), ("open", r.choice(("true", "true", "false"))), ("powered", "false"), ("waterlogged", "false")])


def boxes(blocks):
    """Splits one chunk's blocks into boxes of one kind each. Air is left out."""
    done = bytearray(len(blocks))
    for i, kind in enumerate(blocks):
        if done[i] or kind == 0:
            continue
        x, z, y = i & 15, i >> 4 & 15, i >> 8

        def free(xs, zs, ys):
            return all(blocks[b << 8 | c << 4 | a] == kind and not done[b << 8 | c << 4 | a] for b in ys for c in zs for a in xs)

        x2, z2, y2 = x + 1, z + 1, y + 1
        while x2 < 16 and free((x2,), (z,), (y,)):
            x2 += 1
        while z2 < 16 and free(range(x, x2), (z2,), (y,)):
            z2 += 1
        while y2 < len(blocks) // 256 and free(range(x, x2), range(z, z2), (y2,)):
            y2 += 1
        for b in range(y, y2):
            for c in range(z, z2):
                for a in range(x, x2):
                    done[b << 8 | c << 4 | a] = 1
        yield x, y - 64, z, x2 - 1, y2 - 65, z2 - 1, kind


def copy(rcon, chunks):
    """Makes the same blocks in the vanilla world."""
    side = REACH * 16
    for rule in ("randomTickSpeed 0", "doMobSpawning false", "doDaylightCycle false", "doWeatherCycle false", "spawnRadius 0", "fallDamage false", "drowningDamage false"):
        rcon("gamerule " + rule)
    rcon("tick freeze")  # Water and sand wait until everything around them is there.
    rcon("forceload add %d %d %d %d" % (-side - 16, -side - 16, side + 31, side + 31))
    time.sleep(1)
    for a in (-side - 1, side + 16):  # Holds the sea in.
        rcon("fill %d -64 %d %d 100 %d stone" % (a, -side - 1, a, side + 16))
        rcon("fill %d -64 %d %d 100 %d stone" % (-side - 1, a, side + 16, a))
    for cx, cz in chunks:  # Hooks go first, since string between them comes back when it is cleared away.
        for y in range(-64, 320, 96):
            rcon("fill %d %d %d %d %d %d air replace tripwire_hook" % (cx * 16, y, cz * 16, cx * 16 + 15, y + 95, cz * 16 + 15))
    for (cx, cz), blocks in chunks.items():
        for y in range(-64, 320, 96):
            rcon("fill %d %d %d %d %d %d air" % (cx * 16, y, cz * 16, cx * 16 + 15, y + 95, cz * 16 + 15))
        for x, y, z, x2, y2, z2, kind in boxes(blocks):
            rcon("fill %d %d %d %d %d %d %s" % (cx * 16 + x, y, cz * 16 + z, cx * 16 + x2, y2, cz * 16 + z2, NAMES[kind]))


# What `leave` goes to look for.
BUBBLES = range(12960, 12962)
LIKED = [[(4654, 4661), (5961, 6024), (6837, 6868), (18637, 18637), (18664, 18664), (24821, 24822)]] * 3 + [[(12960, 12961)]] * 2 + [[(10364, 10364)], [(19445, 19445)], [(5850, 5850)], [(5780, 5780), (10746, 10746), (12941, 12941)], [(1688, 1943)], [(1688, 1943)], [(5961, 6024)]] * 2 + [[(1, 26683)]]


class Pair:
    """The same player on both servers, doing the same things."""

    def __init__(self, number, seed, ports, game):
        self.number = number
        self.name = "P%d_%d" % (seed, time.time() % 1e6)  # Vanilla remembers old names.
        self.random = random.Random(seed)
        self.game = game
        self.mood = (FLIES if game == "fly" else MOODS)[seed % len(MOODS)]
        self.home, self.done = None, 0
        self.behind, self.split = 0, 0  # Steps since both agreed, and how often a tick came late.
        # What fits together only shows with few kinds of block, so everyone has their favorites.
        self.likes = [n for kind in self.random.sample(SHAPES, 4) for n in self.random.choices(KINDS[kind], k=2)]
        if self.random.random() < 0.6:  # And what stands or hangs needs the right thing to do so.
            self.likes = self.random.choices(SOILS, k=4) + self.random.choices(PLANTS, k=4) + [self.random.choice(KINDS[kind]) for kind in self.random.sample(HOLD, 4)] + self.likes[:2]
        if game == "rail":
            self.likes = RAILS
        if game == "sign":
            self.likes = SIGNS
        if game == "use":
            self.likes = DOORS
            if seed % 3 == 0:  # Which side a door opens on depends on what is beside both its halves.
                self.likes = self.random.sample(KINDS["Door"], 3) * 2 + [CALLED[n] for n in "stone oak_planks glass stone_slab redstone_block lever".split()] * 2
        if game == "redstone":  # A few things at a time, or hardly any would fit together.
            self.likes = self.random.sample(CIRCUITS, 8) + [CALLED["redstone"], CALLED["redstone"], CALLED["lever"], 0, 0]
        if game == "string":
            self.likes = [CALLED[n] for n in "string string tripwire_hook redstone redstone_lamp sticky_piston sand stone".split()] + [SHEARS] * 3 + [0, 0]
        self.spots = []  # Where they placed something.
        self.resting, self.running = False, set()  # What still changes once nobody does anything any more.
        self.group, self.groups = 0, 1  # Pairs that share a place take turns.
        self.early = {}  # Which kinds of news reached one of us first, when the other server was late.
        self.raced = 0  # Things heard or not depending on whether this player or the builder was served first.
        self.both = [Client(port, self.name) for port in ports]
        time.sleep(0.01)  # Who came first has their turn first, and then pushes others. Vanilla sees to new connections on several threads.
        self.log = []
        self.at = None
        self.answers = 0
        self.kinds = collections.Counter()
        self.differs = None

    def ready(self):
        return all(c.place and c.count >= 169 for c in self.both)

    def begin(self, spawn):
        self.at = spawn
        self.settle()

    def settle(self):
        for c in self.both:
            c.heard = []

    def plan(self, what, data):
        self.log.append(what)
        self.next = data

    def send(self):
        for c in self.both:
            c.send(b"".join(c.confirm) + self.next)
            c.confirm = []

    def check(self):
        """Compares what the servers said since the last step."""
        ours, vanilla = heard = [c.heard for c in self.both]
        if self.resting:
            self.running |= {at for h in heard for at in outcome(h)[0]}
        if self.game in BUILDS:  # Vanilla tells of chunks in a random order.
            ours, vanilla = sorted(ours, key=str), sorted(vanilla, key=str)
        if self.game in BUILDS and ours != vanilla:
            if self.behind < 20 and outcome(heard[0]) != outcome(heard[1]):
                if not self.behind:
                    self.since = len(self.log)
                    self.start = [h for h in ours if h not in vanilla and h[0] != "done"], [h for h in vanilla if h not in ours and h[0] != "done"]
                    for i, (a, b) in enumerate(((ours, vanilla), (vanilla, ours))):
                        for kind in {h[0] for h in a if h not in b and h[0] != "done"}:
                            self.early[kind, i] = self.early.get((kind, i), 0) + 1
                self.behind += 1  # One server may be a tick or more late. Give it a second.
                return
            if self.behind < 20:
                self.split += 1
                ours = vanilla
        if ours != vanilla:
            until = self.since if self.behind else len(self.log)
            if self.game in BUILDS:
                moved = any(w[0] in ("move", "arrive") for what in self.log[:until][-4:] for w in ([what] if what[0] == "arrive" else what))
                ours, vanilla = [a for a in ours if a not in vanilla], [b for b in vanilla if b not in ours]
                (now, _, mine), (then, _, theirs) = outcome(heard[0]), outcome(heard[1])
                apart = [h for h in mine if h not in theirs] + [h for h in theirs if h not in mine]
                if moved and apart and now == then and all(self.is_edge(h) for h in apart):
                    self.raced += len(apart)
                    self.behind = 0
                    return self.settle()
                ours, vanilla = ["%s %.1f away" % (h, math.dist([c / 8 for c in h[2][:3]], self.at)) if h[0] == "sound" else h for h in ours], ["%s %.1f away" % (h, math.dist([c / 8 for c in h[2][:3]], self.at)) if h[0] == "sound" else h for h in vanilla]
            self.differs = "%s after %d steps\n  did:     %s\n  ours:    %s\n  vanilla: %s" % (self.name, until, "\n           ".join(map(str, self.log[:until][-5:])), ours, vanilla)
            if self.behind:
                self.differs += "\n  at first, ours: %s\n  and vanilla:    %s" % self.start
        self.behind = 0
        self.answers += len(ours)
        self.kinds.update("sound %d" % what[1] if what[0] == "sound" else what[1][14:-2].decode() if what[0] == "bar" else what[0] for what in ours if what[0] in ("sign", "edit", "swing") or what[0] in ("bar", "sound") and self.game in ("sign", "use", "redstone", "string"))
        for kind, *rest in ours:
            if kind == "go":
                self.at = tuple(rest[:3])
        self.settle()

    def is_edge(self, heard):
        """Whether they are about as far away as something can be heard from."""
        if heard[0] not in ("sound", "broke", "does"):
            return False
        at = [c / 8 for c in heard[2][:3]] if heard[0] == "sound" else heard[2] if heard[0] == "broke" else heard[1]
        return abs(math.dist(at, self.at) - (64 if heard[0] != "sound" else 16 * max(heard[2][3], 1))) < 3

    def plot(self, spawn, chunks):
        """Plans where `leave` takes someone, and when they leave."""
        r = self.random

        def at(x, y, z):
            blocks = chunks.get((x >> 4, z >> 4))
            return blocks[(y + 64) << 8 | (z & 15) << 4 | x & 15] if blocks else 0

        while True:
            kinds = r.choice(LIKED)
            x, z = r.randint(LOW + 1, HIGH - 2), r.randint(LOW + 1, HIGH - 2)
            found = [y for y in range(40, 90) if any(low <= at(x, y, z) <= high for low, high in kinds)]
            # Only where there is room.
            found = [y for y in found if at(x, y, z) in BUBBLES or at(x, y + 1, z) in (0, 80)]
            if found:
                break
        y = r.choice(found)
        if at(x, y, z) in BUBBLES:
            to = x + r.uniform(0, 1), y + r.uniform(0, 1), z + r.uniform(0, 1)
        elif r.random() < (0.7 if at(x, y, z) == 19445 else 0.2):  # Along its side. Honey is sticky there.
            off = r.choice((-0.3, -0.25, -0.2375, 1.2375, 1.25, 1.3)), r.random()
            off = off if r.random() < 0.5 else off[::-1]
            to = x + off[0], y + r.uniform(0.2, 0.9), z + off[1]
        else:
            to = x + r.uniform(-0.2, 1.2), y + r.choice((0.5, 0.8125, 0.875, 0.9375, 1, 1, 1, 1.5, 2, 3.5)), z + r.uniform(-0.2, 1.2)
        path = [(spawn[0], spawn[1] + 8 * i, spawn[2], False) for i in range(1, 5)]
        x, y, z, _ = path[-1]
        hops = math.ceil(math.hypot(to[0] - x, to[2] - z) / 8)
        path += [(x + (to[0] - x) * i / hops, y, z + (to[2] - z) * i / hops, False) for i in range(1, hops + 1)]
        for _ in range(6):
            path.append((to[0], max(to[1], path[-1][1] - 8), to[2], r.random() < 0.8))
        moves = [joined(0x1A, struct.pack(">ddd?", *p)) for p in path]
        yaw = r.uniform(-180, 180)
        for _ in range(r.randrange(4)):
            kind = r.randrange(6)
            if kind < 2:
                moves.append(b"")
            elif kind == 2:
                moves.append(joined(0x25, varint(1) + varint(r.choice((0, 1, 3, 3, 4))) + varint(0)))
            else:  # A jump, which pushes whoever sprints.
                x, y, z, _ = path[-1]
                path.append((x + r.uniform(-0.2, 0.2), y + r.choice((0.1, 0.42)), z + r.uniform(-0.2, 0.2), False))
                sprint = joined(0x25, varint(1) + varint(3) + varint(0)) if r.random() < 0.8 else b""
                moves.append(sprint + joined(0x1D, b"\1") + joined(0x1B, struct.pack(">dddff?", *path[-1][:3], yaw, 0, False)))
        self.moves = moves + [b""] * r.randrange(30)
        self.goal = at(math.floor(to[0]), math.floor(to[1] - 0.01), math.floor(to[2])), to

    def compare_saves(self, folders, what=("Pos", "Motion", "OnGround", "FallDistance")):
        """Whether both servers saved the same about someone who left."""
        id = offline_id(self.name).hex()
        name = "/playerdata/%s-%s-%s-%s-%s.dat" % (id[:8], id[8:12], id[12:16], id[16:20], id[20:])
        saved = []
        for folder in folders:
            until = time.monotonic() + 10
            while not os.path.exists(folder + name) and time.monotonic() < until:
                time.sleep(0.05)
            data = gzip.decompress(open(folder + name, "rb").read())
            there = {}
            for tag, kind, size in (b"Pos", 9, ">3d"), (b"Motion", 9, ">3d"), (b"OnGround", 1, ">b"), (b"FallDistance", 5, ">f"):
                start = data.index(bytes([kind, 0, len(tag)]) + tag) + 3 + len(tag) + (5 if kind == 9 else 0)
                there[tag.decode()] = struct.unpack_from(size, data, start)
            saved.append(there)
        self.answers += 1
        self.saved, self.speed = saved, saved[1]["Motion"]
        # Whoever waits in running water gets closer and closer to its speed, for as long as the others take to join.
        near = all(abs(a - b) < 1e-7 for tag in what for a, b in zip(saved[0][tag], saved[1][tag]))
        if not near and not self.differs:
            self.differs = "%s left after %d steps at %s\n  ours:    %s\n  vanilla: %s" % (self.name, len(self.log), self.goal, *saved)

    def over(self):
        return self.differs or any(c.gone for c in self.both)

    def build(self, turn):
        """Changes something near home, or stands there while the neighbour does."""
        r, packets, what = self.random, [], []
        x, y, z = self.at
        if self.game == "string":  # String looks again after 10 ticks, so nobody comes or goes about then, or a late tick would matter.
            turn, rest = divmod(turn, 15)
            if rest > 2 and rest != 6:
                return self.plan(["wait"], b"")
            turn = turn * 3 + min(rest, 2)
        if turn % 3 == 2:  # Only now, so that who hears a sound doesn't depend on who is served first.
            x, y, z = (h + r.uniform(-1.5, 1.5) for h in self.home)
            if self.game == "sign" and r.random() < 0.2:
                y = self.home[1] + r.uniform(5, 7)  # Around where they are too far away to go on writing, but under 10 blocks at once.
            if self.game == "string":  # Into it, or out of it and above.
                y = math.floor(self.home[1]) + (2 if rest == 6 else -1 + r.choice((0, 0, 0.1, 0.16, 0.2, 0.4, 0.5, 0.6)))
            yaw, pitch = r.uniform(-180, 180), r.choice((0, r.uniform(-90, 90)))
            self.at = x, y, z
            return self.plan([("move", x, y, z, yaw, pitch)], joined(0x1B, struct.pack(">dddff?", x, y, z, yaw, pitch, False)))
        if turn % 3 != self.number % 2 or turn // 3 % self.groups != self.group:
            return self.plan(["wait"], b"")
        for _ in range(r.choice((1, 1, 2, 3, 5))):
            kind = r.randrange(20)
            if self.game == "light":
                kind = r.choice((0, 9, 9, 9, 9, 9, 9, 10, 12, 12, 12, 12, 12))
            if self.game == "flow":  # More digging, or little would ever flow.
                kind = r.choice((0, 0, 3, 6, 9, 9, 9, 9, 9, 10, 12, 12, 12, 12, 12, 12))
            near = [math.floor(c) + r.randint(-4, 4) for c in (x, y, z)]
            if self.game == "rail":  # Close together, on and just above the ground.
                kind = r.choice((0, 0, 3, 7, 9, 10, 12, 12, 12, 12, 12, 12, 12, 12))
                near = [math.floor(self.home[i]) + r.randint(-2, 2) if i != 1 else math.floor(self.home[1]) - r.choice((1, 2, 2, 2, 3, 3)) for i in range(3)]
            if self.game == "sign":
                kind = r.choice((0, 0, 3, 5, 6, 7, 7, 9, 12, 12, 12, 12, 12, 12, 20, 20))
                near = [math.floor(self.home[i]) + r.randint(-2, 2) if i != 1 else math.floor(self.home[1]) + r.choice((-3, -2, -2, -1, -1, 0, 1)) for i in range(3)]
                if self.both[1].open and r.random() < 0.4:
                    near = list(r.choice(self.both[1].open))
            if self.game == "redstone":  # Mostly on the ground, and clicking on what is there.
                kind = r.choice((0, 0, 0, 3, 5, 6, 7, 7, 9, 9, 10) + (12,) * 16)
                near = [math.floor(self.home[i]) + r.randint(-2, 2) if i != 1 else math.floor(self.home[1]) + r.choice((-3, -2, -2, -2, -2, -1, -1, 0)) for i in range(3)]
                if self.spots and r.random() < 0.3:
                    near = list(r.choice(self.spots))
                if r.random() < 0.02:
                    self.likes = r.sample(CIRCUITS, 8) + [CALLED["redstone"], CALLED["redstone"], CALLED["lever"], 0, 0]
            if self.game == "use":  # A few blocks close together, and mostly clicking on those.
                kind = r.choice((0, 0, 0, 3, 5, 6, 7, 7, 9, 10) + (12,) * 12)
                near = [math.floor(self.home[i]) + r.randint(-2, 2) if i != 1 else math.floor(self.home[1]) + r.choice((-3, -2, -2, -1, -1, 0)) for i in range(3)]
                if self.spots and r.random() < 0.7:
                    near = list(r.choice(self.spots))
            if self.game == "string":
                kind = 21 if not self.spots else r.choice((0, 0, 3, 6, 7, 7, 9, 9, 10, 12, 12, 12, 21))
                near = list(r.choice(self.spots)) if self.spots and r.random() < 0.8 else [math.floor(self.home[i]) + r.randint(-3, 3) if i != 1 else math.floor(self.home[1]) + r.choice((-2, -1, 0)) for i in range(3)]
            self.done += r.choice((1, 1, 1, 0, 3))
            if kind == 21:
                packets += self.string_up()
                what.append(("string", *self.spots))
            elif kind < 3:
                slot, item = r.randint(36, 45), r.choice(FALL if self.game == "flow" and r.random() < 0.4 else LAMPS if self.game == "light" and r.random() < 0.4 else self.likes if r.random() < (0.97 if self.game in ("rail", "sign", "use", "redstone", "string") else 0.7) else ITEMS + [0, 0, 0])
                what.append(("stock", slot, item))
                packets.append(joined(0x32, struct.pack(">h", slot) + (varint(1) + varint(item) + b"\0\0" if item else b"\0")))
            elif kind == 3:
                slot = r.randint(-1, 9)
                what.append(("hold", slot))
                packets.append(joined(0x2F, struct.pack(">h", slot)))
            elif kind == 4:
                what.append("swap")
                packets.append(joined(0x24, varint(6) + spot(0, 0, 0) + b"\0" + varint(0)))
            elif kind == 5:
                hand, yaw, pitch = r.randrange(2), r.uniform(-400, 400), r.uniform(-100, 100)
                what.append(("use", hand, yaw, pitch, self.done))
                packets.append(joined(0x39, varint(hand) + varint(self.done) + struct.pack(">ff", yaw, pitch)))
            elif kind == 6 and r.random() < 0.4:
                action = r.randrange(2)  # Sneak, or stop that.
                what.append("command %d" % action)
                packets.append(joined(0x25, varint(1) + varint(action) + varint(0)))
            elif kind < 9:
                x, y, z = (c + r.uniform(-0.05, 0.05) for c in (x, y, z))
                yaw, pitch = r.uniform(-180, 180), r.choice((0, r.uniform(-90, 90)))
                what.append(("move", x, y, z, yaw, pitch))
                packets.append(joined(0x1B, struct.pack(">dddff?", x, y, z, yaw, pitch, False)))
            elif kind == 20:
                if self.both[1].open and r.random() < 0.8:
                    near = list(self.both[1].open[-1])
                front, lines = r.random() < 0.7, [r.choice(WORDS) for _ in range(4)]
                what.append(("write", near, front, [line[:20] for line in lines]))
                lines = [line.encode() for line in lines]
                packets.append(joined(0x35, spot(*near) + bytes([front]) + b"".join(varint(len(line)) + line for line in lines)))
            elif kind < 12:
                state = r.choice((0, 0, 0, 0, 1))
                what.append(("dig", near, state, self.done))
                packets.append(joined(0x24, varint(state) + spot(*near) + b"\1" + varint(self.done)))
            else:
                hand, face = r.choice((0, 0, 0, 1)), 1 if self.game in ("rail", "redstone") and r.random() < 0.8 else r.randrange(6)
                hit = [r.choice((0, 0.5, 1, 1, 1.4, 1.6 if r.random() < 0.2 else 0.25)) for _ in range(3)]
                self.spots = self.spots[-7:] + [tuple(c + (1 - face % 2 * 2) * -(axis == (1, 2, 0)[face // 2]) for axis, c in enumerate(near))] if self.game != "string" else self.spots
                what.append(("place", hand, near, face, hit, self.done))
                packets.append(joined(0x38, varint(hand) + spot(*near) + varint(face) + struct.pack(">fff?", *hit, False) + varint(self.done)))
        self.at = x, y, z
        self.plan(what, b"".join(packets))

    def string_up(self):
        """The packets that put up a tripwire near home."""
        r, packets = self.random, [joined(0x2F, struct.pack(">h", 0))]
        long, across, along = r.randint(1, 4), r.randint(-1, 1), r.choice((0, 2))
        low = [math.floor(self.home[0]) - 2, math.floor(self.home[1]) - 1, math.floor(self.home[2]) - 2]
        low[2 - along] += 2 + across
        at = lambda n: tuple(c + (n if i == along else 0) for i, c in enumerate(low))
        face = 4 if along == 0 else 2
        # A block that is clicked where there is none goes right there.
        jobs = [("stone", at(0), 1), ("stone", at(long + 3), 1), ("tripwire_hook", at(0), face + 1), ("tripwire_hook", at(long + 3), face)] + [("string", at(n), 1) for n in range(2, long + 2)]
        if r.random() < 0.3:
            jobs = jobs[:2] + jobs[4:] + jobs[2:4]
        for item, place, side in jobs:
            self.done += 1
            packets.append(joined(0x32, struct.pack(">h", 36) + varint(1) + varint(CALLED[item]) + b"\0\0"))
            packets.append(joined(0x38, varint(0) + spot(*place) + varint(side) + struct.pack(">fff?", 0.5, 0.5, 0.5, False) + varint(self.done)))
        self.spots = [at(n) for n in range(1, long + 3)]
        return packets

    def mingle(self):
        """Moves, and does what others can see. Some fly far and wide above everything, in and out of sight."""
        r, packets, what = self.random, [], []
        if self.number % 3:
            x, y, z = self.at
            speed = r.choice((0, 0.2, 3, 5, 5))  # Even three moves in one late tick aren't too fast.
            if r.random() < 0.1 or max(abs(x), abs(z)) > 170:
                self.way = math.atan2(-z, -x) + r.uniform(-1, 1)
            x, y, z = x + math.cos(self.way) * speed, min(max(y + r.uniform(-1, 1) * speed / 2, 200), 300), z + math.sin(self.way) * speed
            yaw, pitch = r.uniform(-400, 400), r.uniform(-100, 100)
            if speed:
                self.at = x, y, z
                what.append(("move and look", x, y, z, yaw, pitch))
                packets.append(joined(0x1B, struct.pack(">dddff?", x, y, z, yaw, pitch, r.random() < 0.3)))
        else:
            self.step()
            what.append(self.log.pop())
            packets.append(self.next)
        for _ in range(r.choice((0, 0, 1, 1, 2))):
            kind = r.randrange(7)
            if kind < 2:
                hand = r.randrange(2)
                what.append(("swing", hand))
                packets.append(joined(0x36, varint(hand)))
            elif kind == 2:
                slot, item, count = r.choice((36, 37, 38, 45)), r.choice(ITEMS + [0] * 80), r.randint(1, 64)
                what.append(("stock", slot, item, count))
                packets.append(joined(0x32, struct.pack(">h", slot) + (varint(count) + varint(item) + b"\0\0" if item else b"\0")))
            elif kind == 3:
                slot = r.randrange(3)
                what.append(("hold", slot))
                packets.append(joined(0x2F, struct.pack(">h", slot)))
            elif kind == 4:
                what.append("swap")
                packets.append(joined(0x24, varint(6) + spot(0, 0, 0) + b"\0" + varint(0)))
            elif kind == 5:
                action = r.choice((0, 1, 3, 4))
                what.append("command %d" % action)
                packets.append(joined(0x25, varint(1) + varint(action) + varint(0)))
            elif r.random() < 0.3:
                skin, hand = r.randrange(128), r.randrange(2)
                what.append(("dress", skin, hand))
                packets.append(joined(0x0A, b"\5en_us" + bytes([12, 0, 1, skin, hand, 0, 1])))
        self.plan(what, b"".join(packets))

    def step(self):
        """Does something random, from ordinary walking to things only a cheat would send."""
        r = self.random
        x, y, z = self.at
        packets, what = [], []
        for _ in range(r.choice((1, 1, 1, 1, 1, 2, 3, 5, 6, 7))):
            if abs(x) > 1e6:
                x = self.at[0]  # Carry on from where they really are.
            kind = r.choice(self.mood)
            if kind < 5:
                x, z = x + r.uniform(-0.3, 0.3), z + r.uniform(-0.3, 0.3)
            elif kind == 5:
                y += r.choice((0.42, 1.0, 1.2, 0.05))
            elif kind == 6:
                y -= r.choice((0.0784, 0.03125, 0.03, 0.5, 1.0, 2.5))
            elif kind == 7:
                y = float(math.floor(y))
            elif kind == 8:
                x, z = math.floor(x) + r.choice((0.3, 0.7, 0.29999, 0.70001, 0.5)), math.floor(z) + r.choice((0.3, 0.7, 0.29999, 0.70001))
            elif kind == 9:
                x, y, z = x + r.uniform(-1.5, 1.5), y + r.uniform(-1, 1), z + r.uniform(-1.5, 1.5)
            elif kind == 10:
                angle, far = r.uniform(0, 7), r.choice((3, 6, 9))
                x, y, z = x + math.cos(angle) * far, y + r.uniform(-1, 3), z + math.sin(angle) * far
            elif kind == 11 and r.random() < 0.3:
                x += r.choice((-12, 12, -10.5, 10.5, 1e9, math.inf))
            elif kind == 12:
                action = r.randrange(4) if r.random() < 0.7 else 0
                action = (0, 1, 3, 4)[action]
                packets.append(joined(0x25, varint(1) + varint(action) + varint(0)))
                what.append("command %d" % action)
                continue
            elif kind == 13:
                y -= r.uniform(0, 9)
            elif kind == 15:
                flying = r.random() < 0.7
                packets.append(joined(0x23, b"\2" if flying else b"\0"))
                what.append("fly" if flying else "stop flying")
                continue
            if abs(x) < 1e6:
                x = min(max(x, LOW), HIGH)
            z = min(max(z, LOW), HIGH)
            ground, yaw, pitch = r.random() < 0.5, r.uniform(-400, 400), r.uniform(-100, 100)
            shape = r.randrange(6)
            if shape == 0:
                packets.append(joined(0x1B, struct.pack(">dddff?", x, y, z, yaw, pitch, ground)))
                what.append(("move and look", x, y, z, yaw, pitch, ground))
            elif shape == 1 and kind < 5:
                packets.append(joined(0x1C, struct.pack(">ff?", yaw, pitch, ground)))
                what.append(("look", yaw, pitch, ground))
                x, y, z = self.at if len(packets) == 1 else (x, y, z)
            elif shape == 2 and kind < 5:
                packets.append(joined(0x1D, struct.pack(">?", ground)))
                what.append(("ground", ground))
            else:
                packets.append(joined(0x1A, struct.pack(">ddd?", x, y, z, ground)))
                what.append(("move", x, y, z, ground))
        self.at = x, y, z
        self.plan(what, b"".join(packets))


def play(ports, rcon, spawn, pools, seeds, steps, game="walk", chunks=None, watchers=()):
    """Plays each seed at the same time. Returns the pairs. `watchers` only listen."""
    pairs = [Pair(i, seed, ports, game) for i, seed in enumerate(seeds)]
    clients = [c for p in pairs for c in p.both]
    wait(clients, lambda: all(p.ready() for p in pairs) or any(c.gone for c in clients))
    assert not any(c.gone for c in clients), [c.heard for c in clients if c.gone][:1]
    for p in pairs:
        rcon("effect give %s resistance infinite 255 true" % p.name)
        rcon("tp %s %r %r %r 0 0" % ((p.name,) + spawn))
    pump(clients, time.monotonic() + 0.5)
    for p in pairs:
        p.begin(spawn)
        p.plan("confirm", b"")
        p.send()
    beat = Beat(pairs)
    clients += [c for w in watchers for c in w.both]
    if game == "leave":
        for p in pairs:
            p.plot(spawn, chunks)
        # Vanilla stops for a moment to save whoever leaves, so all do at once.
        most = max(len(p.moves) for p in pairs)
        for p in pairs:
            p.moves = [b""] * (most - len(p.moves)) + p.moves
    shore = shores(chunks) if game == "flow" else None
    # Fly to somewhere of their own first.
    paths = [settle(p, spawn, chunks) if game in ("build", "rail", "sign", "use", "redstone", "string", "light") else settle(p, spawn, chunks, len(pairs), shore) if game == "flow" else [] if game == "leave" else arrive(p, spawn, pools) for p in pairs]
    for step in range(max(len(p.moves) for p in pairs) + 1 if game == "leave" else max(map(len, paths)) + steps):
        playing = [p for p in pairs if not p.over()]
        for p in playing:
            path = paths[p.number]
            if step < len(path):
                p.at = path[step]
                p.plan(("arrive",) + p.at, joined(0x1A, struct.pack(">ddd?", *p.at, False)))
            elif game == "leave":
                p.plan("leave" if step == len(p.moves) else p.moves[step].hex(), b"" if step == len(p.moves) else p.moves[step])
            elif game in BUILDS:
                p.build(step)
            else:
                p.step()
        beat.step(clients, playing, game in BUILDS)
    for step in range(200 if game in BUILDS else 0):  # Until everything has come to rest.
        playing = [p for p in pairs if not p.over()]
        for p in playing:
            p.resting = game in ("redstone", "string") and step > 120
            p.plan("rest", b"")
        beat.step(clients, playing, True)
    if game in BUILDS:
        pump(clients, time.monotonic() + 4 * TICK)
        for p in pairs:
            if not p.over():
                p.check()
    for c in (c for p in pairs for c in p.both):
        c.s.close()
    if beat.missed > steps / 5:
        print("this computer is too busy: %d ticks missed" % beat.missed)
    return pairs


def meet(ports, rcon, spawn, seeds, rounds):
    """Players move and act for a while, then stand still until both servers must agree on what everyone
    knows about everyone. Returns how much was compared, and what differed."""
    pairs = [Pair(i, seed, ports, "meet") for i, seed in enumerate(seeds)]
    clients = [c for p in pairs for c in p.both]
    for c in clients:
        c.bodies = {}
    wait(clients, lambda: all(p.ready() for p in pairs) or any(c.gone for c in clients))
    assert not any(c.gone for c in clients), [c.heard for c in clients if c.gone][:1]
    for p in pairs:
        rcon("tp %s %r %r %r 0 0" % ((p.name,) + spawn))
    pump(clients, time.monotonic() + 0.5)
    for p in pairs:
        p.begin(spawn)
        p.way = p.random.uniform(0, 7)
        p.plan("confirm", joined(0x23, b"\2"))
        p.send()
    beat = Beat(pairs)
    paths = [[(spawn[0], spawn[1] + 8 * i, spawn[2]) for i in range(1, 18 + p.number % 7 if p.number % 3 else 5)] for p in pairs]
    ids = {offline_id(p.name).hex(): p for p in pairs}
    seen, odd, ground, doubts = 0, {}, [0, 0], 0

    def note(turn, viewer, about, bad):
        """Keeps what differed by what it was, so that two games with the same seeds can be compared."""
        for what, *how in bad:
            odd.setdefault((turn, about.number, what), []).append((viewer.name, about.name, *how))

    def everyone(say):
        for p in pairs:
            say(p)
        beat.step(clients, [p for p in pairs if not p.over()])

    def still(p):
        p.plan("still", joined(0x1A, struct.pack(">ddd?", *p.at, False)))

    for i in range(max(map(len, paths))):
        everyone(lambda p: p.plan("up", joined(0x1A, struct.pack(">ddd?", *(paths[p.number][i:] or [p.at])[0], False))) if i < len(paths[p.number]) else still(p))
        for p in pairs:
            p.at = (paths[p.number][i:] or [p.at])[0]
    for n in range(rounds + 1):
        for step in range(12 if n else 0):
            everyone(Pair.mingle)
        for step in range(28):  # Chunks may take a while. Who sees whom is only looked at when someone moves.
            everyone(still if step in (0, 12, 13) else lambda p: p.plan("wait", b""))
        for p in pairs:
            if p.over():
                continue
            ours, vanilla = ({b.who: b for b in c.bodies.values()} for c in p.both)
            for who in ours.keys() | vanilla.keys():
                other = ids.get(who, p)
                if other.over():  # They are in different places by now.
                    continue
                a, b = ours.get(who), vanilla.get(who)
                seen += 1
                bad = a.unlike(b) if a and b else [("only seen by", "ours" if a else "vanilla")]
                if n:
                    note(n, p, other, bad)
                    doubts += bool(a and b and a.doubt)
                if a and b and not a.new and not b.new:
                    ground[a.grounds != b.grounds] += 1
            for c in p.both:
                for b in c.bodies.values():
                    b.new, b.grounds, b.did, b.speeds = False, set(), [], []
    # Now every other one leaves.
    for p in pairs:
        rcon("team leave " + p.name)
        for c in p.both:
            c.news = []
    pump(clients, time.monotonic() + 0.3)
    for p in pairs[1::2]:
        for c in p.both:
            c.s.close()
            c.gone = True
        pump(clients, time.monotonic() + 0.15)
    for p in pairs[::2]:
        ours, vanilla = (c.news for c in p.both)
        seen += len(ours)
        if ours != vanilla or len(ours) != len(pairs) // 2 * 2:
            note("leaving", p, p, [("news", ours, vanilla)])
        ours, vanilla = (sorted(b.who for b in c.bodies.values()) for c in p.both)
        if ours != vanilla:
            note("leaving", p, p, [("bodies", ours, vanilla)])
    for c in clients:
        c.s.close()
    if beat.missed > rounds * 8:
        print("this computer is too busy: %d ticks missed" % beat.missed)
    print("%d players, %d rounds, %d things known about others compared, %d differed. %d had swapped hands just as they were met. Flags for the ground agreed %d times and differed %d" % ((len(pairs), rounds, seen, sum(map(len, odd.values())), doubts) + tuple(ground)))
    print("packets, ours and vanilla's:", ", ".join("%02X %d %d" % (kind, *(sum(p.both[i].kinds[kind] for p in pairs) for i in (0, 1))) for kind in sorted(PEOPLE)))
    print("vanished and came back within a tick, ours and vanilla's: %d %d" % tuple(sum(p.both[i].blinks for p in pairs) for i in (0, 1)))
    for p in pairs:
        if p.differs:
            odd["answers", p.number, "differs"] = [p.differs]
    return odd


def grass(ports, rcon, spawn, chunks, players, seconds):
    """Players dig up some grass and cover some more, on both servers. What happens then is random, so only how fast it
    grows back and withers can be compared. Returns whether that differed by more than luck explains."""
    def at(x, y, z):
        return chunks[x // 16, z // 16][y + 64 << 8 | z % 16 << 4 | x % 16]

    def top(x, z):
        return next(y for y in range(200, -64, -1) if at(x, y, z))

    places = []
    for x in range(LOW + 3, HIGH - 3, 7):
        for z in range(LOW + 3, HIGH - 3, 7):
            cells = [(x + a, top(x + a, z + b), z + b) for a in range(-3, 4) for b in range(-3, 4)]
            if all(at(*c) == 9 and at(c[0], c[1] - 1, c[2]) == 10 for c in cells) and max(c[1] for c in cells) - min(c[1] for c in cells) < 3:
                places.append((x, z, [c for c in cells if max(abs(c[0] - x), abs(c[2] - z)) < 3]))
    places = places[:players]
    assert len(places) >= 4, "too little grass"
    pairs = [Pair(i, i, ports, "grass") for i in range(len(places))]
    clients = [c for p in pairs for c in p.both]
    wait(clients, lambda: all(p.ready() for p in pairs))
    rcon("time set 1000")
    for p in pairs:
        rcon("tp %s %r %r %r 0 0" % ((p.name,) + spawn))
    pump(clients, time.monotonic() + 0.5)
    paths = []
    for p, (x, z, cells) in zip(pairs, places):
        p.begin(spawn)
        high, to = spawn[1] + 40, (x + 0.5, max(c[1] for c in cells) + 1.5, z + 0.5)
        path = [(spawn[0], spawn[1] + 8 * i, spawn[2]) for i in range(1, 6)]
        hops = math.ceil(math.hypot(x, z) / 8) + 1
        path += [(spawn[0] + (to[0] - spawn[0]) * i / hops, high, spawn[2] + (to[2] - spawn[2]) * i / hops) for i in range(1, hops + 1)]
        while path[-1][1] - to[1] > 8:
            path.append((to[0], path[-1][1] - 8, to[2]))
        paths.append(path + [to])
        p.plan("fly", joined(0x23, b"\2") + joined(0x32, struct.pack(">h", 36) + varint(1) + varint(1) + b"\0\0"))
        p.send()
    beat = Beat(pairs)
    for i in range(max(map(len, paths))):
        for p, path in zip(pairs, paths):
            p.plan("arrive", joined(0x1A, struct.pack(">ddd?", *path[min(i, len(path) - 1)], False)))
        beat.step(clients, pairs)
    for c in clients:
        c.listening, c.heard = True, []
    for p, (x, z, cells) in zip(pairs, places):  # Every other one covers grass instead, with stone.
        p.plan("work", b"".join(joined(0x24, varint(0) + spot(*c) + b"\1" + varint(i + 1)) if p.number % 2 == 0 else joined(0x38, varint(0) + spot(*c) + varint(1) + struct.pack(">fff?", 0.5, 1, 0.5, False) + varint(i + 1)) for i, c in enumerate(cells)))
        p.send()
    odd, begun = False, time.monotonic()
    for n in range(1, 9):
        pump(clients, begun + seconds * n / 8)
        for kind, says in enumerate(("grown back", "withered")):
            both = []
            for i in (0, 1):
                count = total = 0
                for p, (x, z, cells) in zip(pairs, places):
                    if p.number % 2 == kind:
                        blocks = outcome(p.both[i].heard)[0]
                        assert all((c[0], c[1] + kind, c[2]) in blocks for c in cells), "%s didn't get to work: %s" % (p.name, p.both[i].place)
                        # Where it was dug, the dirt below grows over.
                        count += sum(blocks.get((c[0], c[1] - (kind == 0), c[2])) == (10 if kind else 9) for c in cells)
                        total += len(cells)
                both.append(count)
            share = sum(both) / 2 / total
            luck = 4 * 1.5 * math.sqrt(2 * total * share * (1 - share)) + 1  # Neighbours grow together, so there is more of it.
            print("after %4.1f s, %d and vanilla's %d of %d have %s" % (seconds * n / 8, *both, total, says))
            odd |= abs(both[0] - both[1]) > luck
    for c in clients:
        c.s.close()
    return odd


def shores(chunks):
    """Places where water meets land, far enough apart that nothing flows from one to the next."""
    def at(x, y, z):
        return chunks[x // 16, z // 16][y + 64 << 8 | z % 16 << 4 | x % 16]

    places = []
    for x in range(LOW + 4, HIGH - 4):
        for z in range(LOW + 4, HIGH - 4):
            near = [at(x + a, 63, z + b) for a in (-2, 0, 2) for b in (-2, 0, 2)]
            if 80 in near and len(set(near)) > 1 and all_far(places, x, z):
                places.append((x, z))
    return places


def all_far(places, x, z):
    return all(max(abs(x - a), abs(z - b)) >= 18 for a, b in places)


def settle(pair, spawn, chunks, players=0, shore=None):
    """The way to where a pair builds. Two share each place, too far from the others to get in their way."""
    n = pair.number // 2
    x, z = n % 4 * 16 - 15.5, n // 4 % 4 * 16 - 15.5
    if pair.game == "light":  # Close to the borders of chunks, all in 3x3 of them.
        x, z = n % 3 * 16 - 32 + (0.5, 8.5, 15.5)[n // 3 % 3], n // 3 % 3 * 16 - 32 + (15.5, 0.5, 8.5)[n % 3]
    if shore:
        x, z = (c + 0.5 for c in shore[n % len(shore)])
        pair.group, pair.groups = n // len(shore), math.ceil(players / 2 / len(shore))
        top = 65
    elif n % 7 == 3 and pair.game == "build":
        top = 318  # Where the world ends.
    else:
        column = chunks[int(x // 16), int(z // 16)][int(z) % 16 << 4 | int(x) % 16::256]
        top = max(i for i, kind in enumerate(column) if kind) - 64 + 2
    pair.home = x, float(top), z
    for c in pair.both:
        c.listening = True
        c.falling = {} if shore else None
        c.send(joined(0x23, b"\2"))
    path = [(spawn[0], spawn[1] + 8 * i, spawn[2]) for i in range(1, 6)]
    hops = math.ceil(math.hypot(x, z) / 8)
    path += [(spawn[0] + (x - spawn[0]) * i / hops, path[-1][1], spawn[2] + (z - spawn[2]) * i / hops) for i in range(1, hops + 1)]
    while abs(path[-1][1] - top) > 8:
        path.append((x, path[-1][1] + math.copysign(8, top - path[-1][1]), z))
    return path + [pair.home]


def light(ports, rcon, spawn, pools, seed, players, steps, chunks):
    """Compares light as the world is, and again after players dug holes and put up roofs and lamps. Others stand where
    that is at the very edge of what they see. They must be told what they can't work out. Returns whether anything differed."""
    before = [look_at_light(port) for port in ports]
    sections, blocks, example = unlike(*before)
    print("at first: light differs in %d of %d blocks and %d sections%s" % (blocks, 2 * 26 * 4096 * len(before[0]), sections, ": %s" % (example,) if example else ""))
    odd = bool(sections)
    # Each watcher has one of the chunks between -2 and 0 at the edge, looking along x or z.
    watchers = [Pair(i, 1000 + i, ports, "light") for i in range(6)]
    clients = [c for w in watchers for c in w.both]
    for c in clients:
        c.light = {}
    wait(clients, lambda: all(w.ready() for w in watchers))
    for w in watchers:
        rcon("tp %s %r %r %r 0 0" % ((w.name,) + spawn))
    pump(clients, time.monotonic() + 0.5)
    beat, paths = None, []
    for i, w in enumerate(watchers):
        w.begin(spawn)
        w.away = EDGE - 2 + i % 3, -1
        if i > 2:
            w.away = w.away[::-1]
        x, z = (a * 16 + 8.5 for a in w.away)
        paths.append([(spawn[0], spawn[1] + 8 * n, spawn[2]) for n in range(1, 9)] + [(spawn[0] + (x - spawn[0]) * n / 20, spawn[1] + 64, spawn[2] + (z - spawn[2]) * n / 20) for n in range(1, 21)])
        w.plan("fly", joined(0x23, b"\2"))
        w.send()
    beat = Beat(watchers)
    for step in range(28):
        for w, path in zip(watchers, paths):
            w.plan("arrive", joined(0x1A, struct.pack(">ddd?", *path[step], False)))
        beat.step(clients, watchers)
    edges = {w: [(w.away[0] - EDGE, z) if i < 3 else (z, w.away[1] - EDGE) for z in range(-2, 1)] for i, w in enumerate(watchers)}
    wait(clients, lambda: all(at in c.light for w in watchers for at in edges[w] for c in w.both))
    assert not any(c.gone for c in clients) and not any(w.differs for w in watchers), "a watcher didn't arrive"
    had = [{at: list(c.light[at]) for at in edges[w]} for w in watchers for c in w.both]
    pairs = play(ports, rcon, spawn, pools, range(seed, seed + players), steps, "light", chunks, watchers)
    pump(clients, time.monotonic() + 1)
    here, there = (look_around(port)[0] for port in ports)
    changed = sum(a != b for at in chunks for a, b in zip(chunks[at], here[at]))
    wrong = sum(a != b for at in chunks for a, b in zip(here[at], there[at]))
    after = [look_at_light(port) for port in ports]
    sections, blocks, example = unlike(*after)
    dimmed = unlike(before[1], after[1])
    print("after changing %d blocks, and with them the light of %d in %d sections: light differs in %d blocks and %d sections%s. %d blocks differ" % (changed, dimmed[1], dimmed[0], blocks, sections, ": %s" % (example,) if example else "", wrong))
    odd |= bool(sections or wrong)
    for i, whose in enumerate(("ours", "vanilla")):
        stale = told = 0
        for n, w in enumerate(watchers):
            for at in edges[w]:
                know = w.both[i].light[at]
                stale += sum(a != b for a, b in zip(know, after[i][at]) if b is not None)
                told += sum(a != b for a, b in zip(know, had[2 * n + i][at]))
        print("%s: at the edge, %d updates changed %d sections for those who see them, and %d are wrong" % (whose, sum(w.both[i].updates for w in watchers), told, stale))
        odd |= bool(stale and not i) or not told
    for c in clients:
        c.s.close()
    for p in pairs:
        if p.differs:
            print(p.differs)
    return odd


def arrive(pair, spawn, pools):
    x, y, z = spawn
    path = []
    for _ in range(4):
        y += 8
        path.append((x, y, z))
    to = pair.random.uniform(LOW, HIGH), pair.random.uniform(LOW, HIGH)
    if pair.mood is MOODS[3] and pools:
        to = pair.random.choice(pools)
    hops = math.ceil(math.hypot(to[0] - x, to[1] - z) / 8)
    for i in range(1, hops + 1):
        path.append((x + (to[0] - x) * i / hops, y - 0.04 * i, z + (to[1] - z) * i / hops))
    y = path[-1][1]
    for _ in range(1 if pair.mood is MOODS[2] else 4):
        y -= pair.random.uniform(5, 9)
        path.append(to[:1] + (y,) + to[1:])
    return path


def main():
    args = argparse.ArgumentParser()
    for name in "ours", "vanilla", "console":
        args.add_argument(name, type=int)
    args.add_argument("password")
    args.add_argument("--game", choices=("walk", "fly", "build", "rail", "sign", "use", "redstone", "string", "flow", "grass", "light", "meet", "clutter", "leave"), default="walk")
    for name, usual in ("players", 24), ("steps", 300), ("seed", 1):
        args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--saves", nargs=2)
    args.add_argument("--rcon", type=int, help="our RCON port, with the same password. Games in which blocks change need it")
    args = args.parse_args()
    ours, vanilla, players, steps, seed = args.ours, args.vanilla, args.players, args.steps, args.seed
    if args.game == "light":  # Light needs more around it.
        global REACH, LOW, HIGH
        REACH = 4
        LOW, HIGH = 8 - REACH * 16, 8 + REACH * 16
    rcon = Rcon(args.console, args.password)
    rcon("defaultgamemode " + ("adventure" if args.game == "walk" else "creative"))
    rcon("kill @e[type=!player]")  # What the last game left lying around.
    rcon("time set 1000")  # Ours has just begun too. At night people would fall asleep.
    chunks, spawn = look_around(ours)
    rcon("setworldspawn 0 %d 0" % spawn[1])
    there, _ = look_around(vanilla)
    walled = "passed" in rcon("execute if block %d 0 0 stone" % (REACH * 16 + 16))
    if there != chunks or not walled:
        started = time.monotonic()
        copy(rcon, chunks)
        # Freezing also turns off vanilla's speed checks, so it mustn't stay.
        rcon("tick unfreeze")
        time.sleep(2)
        rcon("kill @e[type=!player]")  # Carpets that lost their floor.
        there, _ = look_around(vanilla)
        print("copied %d chunks in %.0f s" % (len(chunks), time.monotonic() - started))
    wrong = sum(a != b for at in chunks for a, b in zip(chunks[at], there[at]))
    assert not wrong, "%d blocks differ after copying" % wrong
    pools = [(cx * 16 + (i & 15) + 0.5, cz * 16 + (i >> 4) + 0.5) for (cx, cz), blocks in chunks.items() for i in range(256) if blocks[(63 + 64) << 8 | i] == 80]
    pools = [(x, z) for x, z in pools if LOW < x < HIGH and LOW < z < HIGH]
    if args.game == "clutter":
        clutter(rcon, chunks, seed)
        for _ in range(30):  # Until water stands still and bubbles have risen.
            time.sleep(3)
            before, (there, _) = there, look_around(vanilla)
            if before == there:
                break
        rcon("save-all flush")
        firsts = sorted(every_state())
        strewn = {b for at in chunks for a, b in zip(chunks[at], there[at]) if a != b}
        print("strewed %d blocks in %d states, of %d kinds" % (sum(a != b for at in chunks for a, b in zip(chunks[at], there[at])), len(strewn), len({max(f for f, _, _ in firsts if f <= b) for b in strewn})))
        sys.exit(0)
    if args.game == "grass":
        rcon("gamerule randomTickSpeed 60")
        odd = grass((ours, vanilla), rcon, spawn, chunks, players, 40)
        rcon("gamerule randomTickSpeed 0")
        print("Too different to be luck" if odd else "No more different than luck explains")
        sys.exit(odd)
    if args.rcon:  # As `copy` does in vanilla's world, or some of ours would die.
        each = Rcon(args.rcon, args.password)
        each("gamerule fallDamage false")
        each("gamerule drowningDamage false")
    if args.game in BUILDS:  # What lies on the ground lands somewhere else each time, and some of it on plates and string.
        if not args.rcon:
            sys.exit("this game needs --rcon")
        for each in rcon, Rcon(args.rcon, args.password):
            for rule in "doTileDrops", "doEntityDrops":
                each("gamerule %s false" % rule)
    if args.game == "light":
        sys.exit(light((ours, vanilla), rcon, spawn, pools, seed, players, steps, chunks))
    if args.game == "meet":
        rcon("gamerule announceAdvancements false")  # We have none yet.
        odd = meet((ours, vanilla), rcon, spawn, range(seed, seed + players), steps)
        if odd:  # A late tick on either server changes a few things, so again only what happens twice counts.
            again = meet((ours, vanilla), rcon, spawn, range(seed, seed + players), steps)
            print("differed once:", *sorted(odd.keys() ^ again.keys(), key=str))
            odd = {what: how for what, how in again.items() if what in odd}
            print("%d things differed twice" % len(odd))
        for what, how in list(odd.items())[:15]:
            print(*what, "for %d players:" % len(how), *how[0])
        sys.exit(bool(odd))
    if args.game == "leave":
        odd, speeds = [], []
        for start in range(seed, seed + players * steps, players):
            pairs = play((ours, vanilla), rcon, spawn, pools, range(start, start + players), 0, args.game, chunks)
            for i, p in enumerate(pairs):
                p.compare_saves(args.saves)
                if p.differs:
                    odd.append(start + i)
                speeds.append(p.speed)
        print("%d players left, at %d different speeds" % (len(speeds), len(set(speeds))))
        if odd:
            again = play((ours, vanilla), rcon, spawn, pools, odd, 0, args.game, chunks)
            for p in again:
                p.compare_saves(args.saves)
            twice = [p for p in again if p.differs]
            print("%d differed, and %d of them again" % (len(odd), len(twice)))
            for p in twice[:8]:
                print(p.differs)
            sys.exit(bool(twice))
        sys.exit(0)
    pairs = play((ours, vanilla), rcon, spawn, pools, range(seed, seed + players), steps, args.game, chunks)
    if os.environ.get("LOGS"):  # Everything each player did, to find out what led to a difference.
        with open(os.environ["LOGS"], "w") as f:
            for p in pairs:
                for i, what in enumerate(p.log):
                    print(p.name, i, what, file=f)
    print("%d players, %d steps, %d answers" % (players, sum(len(p.log) for p in pairs), sum(p.answers for p in pairs)))
    # A slow moment on either server can still split what was sent, so only what happens twice counts.
    odd = [seed + i for i, p in enumerate(pairs) if p.differs]
    if args.game in BUILDS:
        for p in [p for p in pairs if p.differs][:4]:
            print(p.differs)
        here, _ = look_around(ours)
        there, _ = look_around(vanilla)
        changed = sum(a != b for at in chunks for a, b in zip(chunks[at], here[at]))
        # Some circuits never stop. What they look like depends on when one looks.
        for at in {at for p in pairs for at in p.running if at[0] != "sign"}:
            chunk, i = (at[0] >> 4, at[2] >> 4), (at[1] + 64) << 8 | (at[2] & 15) << 4 | at[0] & 15
            if chunk in chunks:
                here[chunk][i] = there[chunk][i]
        print("%d blocks never come to rest" % len({at for p in pairs for at in p.running}))
        wrong = sum(a != b for at in chunks for a, b in zip(here[at], there[at]))
        if wrong:
            spots = [(at, i, here[at][i], there[at][i], chunks[at][i]) for at in chunks for i in range(len(chunks[at])) if here[at][i] != there[at][i]]
            for (cx, cz), i, a, b, c in spots[:8]:
                print("at %d %d %d ours is %d and vanilla's %d, at first %d" % (cx * 16 + (i & 15), (i >> 8) - 64, cz * 16 + (i >> 4 & 15), a, b, c))
        odd += [at for at in chunks if here.rain[at] != there.rain[at] and here[at] == there[at]]
        dry = sum(here.rain[at] != there.rain[at] for at in chunks)
        print("rain falls as far in all but %d chunks" % dry)
        words = [at for at in here.signs.keys() | there.signs.keys() if here.signs.get(at) != there.signs.get(at)]
        print("%d signs, %d of them written on, and %d differ" % (len(there.signs), sum("w" * 384 in s or "Hello" in s or "quoted" in s for _, s in there.signs.values()), len(words)))
        for at in words[:4]:
            print("at", *at, "ours is", here.signs.get(at), "and vanilla's", there.signs.get(at))
        print("heard:", ", ".join("%s %d" % n for n in sum((p.kinds for p in pairs), collections.Counter()).most_common(40)))
        odd += words
        if args.game == "flow":
            for i, whose in enumerate(("ours", "vanilla")):
                heard = [c.first for p in pairs for c in p.both[i:i + 1]]
                print("%s: heard of %d blocks falling before others changed and %d after" % ((whose,) + tuple(sum(h[k] for h in heard) for k in ("fell first", "blocks first"))))
        states = {there[at][i] for at in chunks for i, a in enumerate(chunks[at]) if a != there[at][i]}
        firsts = [f for f, _, _ in every_state()]
        print("%d states of %d kinds of block are there now that weren't" % (len(states), len({max(f for f in firsts if f <= s) for s in states})))
        early = {}
        for p in pairs:
            for (kind, i), n in p.early.items():
                early.setdefault(kind, [0, 0])[i] += n
        print("news that came a tick early, from ours and from vanilla:", ", ".join("%s %d %d" % (kind, *n) for kind, n in sorted(early.items())))
        print("%d blocks changed, and %d of all blocks differ. %d players differed. Late ticks split %d answers, and %d things were heard or not by someone moving" % (changed, wrong, len(odd), sum(p.split for p in pairs), sum(p.raced for p in pairs)))
        sys.exit(bool(odd or wrong))
    if odd:
        again = play((ours, vanilla), rcon, spawn, pools, odd, steps, args.game)
        odd = [p for p in again if p.differs]
        print("%d differed, and %d of them again in %d steps: %s" % (len(again), len(odd), sum(len(p.log) for p in again), " ".join(p.name for p in odd)))
        for p in odd[:4]:
            print(p.differs)
    there, _ = look_around(vanilla)
    assert there == chunks, "the vanilla world changed while playing"
    sys.exit(bool(odd))


if __name__ == "__main__":
    main()
