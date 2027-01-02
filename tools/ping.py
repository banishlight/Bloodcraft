#!/usr/bin/env python3
"""Checks a running server the way the Minecraft server list does, then tries to break it.

usage: python3 tools/ping.py [host] [port]
The server must run with --online no. tools/online.py checks online mode.
Uses only the Python standard library and none of Bloodcraft's own code.
"""
import hashlib, json, os, random, select, socket, struct, sys, time, zlib
from concurrent.futures import ProcessPoolExecutor

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PORT = int(sys.argv[2]) if sys.argv[2:] and sys.argv[2].isdigit() else 25565


def varint(n):
    n &= 0xFFFFFFFF
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def packet(pid, body=b""):
    data = varint(pid) + body
    return varint(len(data)) + data


def joined(pid, body=b""):
    """A packet in the format used after Set Compression."""
    data = varint(pid) + body
    data = varint(len(data)) + zlib.compress(data) if len(data) >= 256 else b"\0" + data
    return varint(len(data)) + data


def text(s):
    return varint(len(s.encode())) + s.encode()


def hello(state, protocol=767):
    return packet(0, varint(protocol) + text(HOST) + struct.pack(">H", PORT) + varint(state))


def exact(s, n):
    data = b""
    while len(data) < n:
        got = s.recv(n - len(data))
        if not got:
            raise EOFError
        data += got
    return data


def read_varint(s):
    n = 0
    for i in range(5):
        b = exact(s, 1)[0]
        n |= (b & 127) << (7 * i)
        if b < 128:
            return n
    raise ValueError("VarInt too long")


def read_text_packet(s):
    read_varint(s)
    assert read_varint(s) == 0
    return json.loads(exact(s, read_varint(s)))


def connect():
    s = socket.create_connection((HOST, PORT), timeout=5)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # As the game does. Otherwise a small packet may wait for 40 ms.
    return s


def status(chunks=None):
    with connect() as s:
        data = hello(1) + packet(0)
        if chunks:  # deliver the bytes a few at a time
            for i in range(0, len(data), chunks):
                s.sendall(data[i:i + chunks])
                time.sleep(0.001)
        else:
            s.sendall(data)
        info = read_text_packet(s)
        stamp = os.urandom(8)
        t = time.perf_counter()
        s.sendall(packet(1, stamp))
        assert exact(s, 10) == b"\x09\x01" + stamp, "wrong pong"
        ms = (time.perf_counter() - t) * 1000
        assert s.recv(1) == b"", "server should close after the pong"
        return info, ms


class Body:
    """Reads one packet's fields, and fails if any are missing or left over."""

    def __init__(self, s, plain=False):
        self.data = exact(s, read_varint(s))
        self.at = 0
        self.wire_size = len(self.data)
        if not plain:
            size = self.varint()
            assert size == 0 or size >= 256, "compressed a packet that is too small"
            if size:
                self.data = zlib.decompress(self.data[self.at:])
                self.at = 0
                assert len(self.data) == size, "wrong size before compression"
            else:
                assert len(self.data) - self.at < 256, "should have been compressed"
        self.id = self.varint()

    def recv(self, n):
        got = self.data[self.at:self.at + n]
        self.at += len(got)
        return got

    def rest(self):
        return self.data[self.at:]

    def varint(self):
        return read_varint(self)

    def text(self):
        return exact(self, self.varint()).decode()

    def end(self):
        assert not self.rest(), "%d bytes left over in packet 0x%02X" % (len(self.rest()), self.id)


RUN = "%04x" % random.randrange(65536)


def new(name):
    """A name nobody had in an earlier run. The server remembers players."""
    return name + RUN


def login_start(name):
    return packet(0, text(name) + bytes(16))


def known_packs(version):
    return joined(7, varint(1) + text("minecraft") + text("core") + text(version))


CLIENT_INFO = joined(0, text("en_us") + bytes([12, 0, 1, 127, 1, 0, 1]))
BRAND = joined(2, text("minecraft:brand") + text("vanilla"))


def unpack(p, size, most_palette_bits):
    """Reads a paletted container and returns its values."""
    bits = exact(p, 1)[0]
    if bits == 0:
        value = p.varint()
        assert p.varint() == 0, "a single value has no longs"
        return [value] * size
    palette = [p.varint() for _ in range(p.varint())] if bits <= most_palette_bits else None
    count = p.varint()
    assert count == -(-size // (64 // bits)), "wrong number of longs"
    values = []
    for word in struct.unpack(">%dQ" % count, exact(p, count * 8)):
        for shift in range(0, 64 // bits * bits, bits):
            values.append(word >> shift & (1 << bits) - 1)
    return [palette[v] for v in values[:size]] if palette else values[:size]


def read_chunk(p):
    """Checks a whole Chunk Data packet. Returns its place and the blocks in the middle column."""
    x, z = struct.unpack(">ii", exact(p, 8))
    assert exact(p, 23) == b"\x0a\x0c\0\x0fMOTION_BLOCKING\0\0\0\x25", "wrong heightmap tag"
    exact(p, 37 * 8 + 1)
    size = p.varint()
    end = p.at + size
    column = []
    for _ in range(24):
        solid = struct.unpack(">H", exact(p, 2))[0]
        if p.data[p.at] == 0 or (x, z) == (0, 0):  # Python is too slow to unpack them all.
            blocks = unpack(p, 4096, 8)
            assert solid == sum(b != 0 for b in blocks), "wrong block count"
            column += blocks[0::256]
        else:
            bits = exact(p, 1)[0]
            if bits <= 8:
                for _ in range(p.varint()):
                    p.varint()
            exact(p, p.varint() * 8)
        assert len(set(unpack(p, 64, 3))) == 1, "expected one biome"
    assert p.at == end, "section data has the wrong length"
    assert p.varint() == 0
    masks = []
    for _ in range(4):
        masks.append(struct.unpack(">Q", exact(p, 8))[0] if p.varint() else 0)
        assert masks[-1] < 1 << 26
    sky, lamps, no_sky, no_lamps = masks
    assert not sky & no_sky and not lamps & no_lamps and sky | no_sky == lamps | no_lamps, "light masks disagree"
    for mask in masks[:2]:
        assert p.varint() == bin(mask).count("1"), "light arrays don't match their mask"
        for _ in range(bin(mask).count("1")):
            assert p.varint() == 2048
            exact(p, 2048)
    p.end()
    return (x, z), column


def log_in(s, name):
    """Logs in to a server in offline mode."""
    s.sendall(hello(2) + login_start(name))
    p = Body(s, plain=True)
    assert p.id != 1, "the server is in online mode: start it with --online no, and see tools/online.py"
    assert p.id == 3 and p.varint() == 256, "expected Set Compression"
    p.end()
    p = Body(s)
    assert p.id == 2, "expected Login Success"
    want = bytearray(hashlib.md5(b"OfflinePlayer:" + name.encode()).digest())
    want[6] = want[6] & 0x0F | 0x30
    want[8] = want[8] & 0x3F | 0x80
    assert exact(p, 16) == want, "wrong offline UUID"
    assert p.text() == name and exact(p, 2) == b"\0\0"
    p.end()


def configure(s, name, version, log_in=log_in):
    """Logs in and configures like a real client. Returns the registries."""
    log_in(s, name)
    s.sendall(joined(3) + CLIENT_INFO + BRAND)
    p = Body(s)
    assert p.id == 0x0E, "expected Known Packs"
    offered = [(p.text(), p.text(), p.text()) for _ in range(p.varint())]
    p.end()
    assert ("minecraft", "core", version) in offered
    s.sendall(known_packs(version))
    registries = {}
    while (p := Body(s)).id == 7:
        registry = p.text()
        registries[registry] = []
        for _ in range(p.varint()):
            registries[registry].append(p.text())
            assert exact(p, 1) == b"\0", "expected no contents"
        p.end()
    assert p.id == 0x0D, "expected Update Tags"
    for _ in range(p.varint()):
        p.text()
        for _ in range(p.varint()):
            p.text()
            for _ in range(p.varint()):
                p.varint()
    p.end()
    p = Body(s)
    assert p.id == 3, "expected Finish Configuration"
    p.end()
    s.sendall(joined(3))
    return registries


# What players hear of each other: bundles, arrivals, swings, events, steps, turns, the list of players,
# departures, heads, looks, speed, hands, chat and jumps. Also recipes they learn.
OTHERS = {0x00, 0x01, 0x03, 0x1F, 0x2E, 0x2F, 0x30, 0x3D, 0x3E, 0x41, 0x42, 0x48, 0x58, 0x5A, 0x5B, 0x6C, 0x70, 0x75}


arrivals = []  # Everyone who came into sight, as who saw them and what they were told.


def read_menu(p):
    """The commands that someone may use, who isn't an operator."""
    nodes = []
    for _ in range(p.varint()):
        flags = exact(p, 1)[0]
        nodes.append(([p.varint() for _ in range(p.varint())], None))
        assert not flags & 8 or p.varint() < 1000
        if flags & 3 == 1:
            nodes[-1] = nodes[-1][0], p.text()
        elif flags & 3 == 2:
            p.rest()  # What arguments take differs. talk.py compares all of it with vanilla's.
            break
    names = {n for _, n in nodes[1:]}
    assert nodes[0][1] is None and "help" in names and not names & {"stop", "give", "op"}, "wrong commands: %s" % names


def routine(s, p):
    """Deals with packets that can come at any time: Keep Alive, Update Time, how they are, and anything about players.
    False for others."""
    if p.id == 0x26:
        s.sendall(joined(0x18, p.rest()))
    elif p.id == 0x64:
        struct.unpack(">qq", p.rest())
    elif p.id == 0x01:
        arrivals.append((s, p.rest()))
    elif p.id == 0x11:
        read_menu(p)
    elif p.id == 0x5C:  # What they learned.
        assert 0 <= struct.unpack(">f", exact(p, 4))[0] < 1 and p.varint() >= 0 and p.varint() >= 0
        p.end()
    elif p.id == 0x5D:  # How well they are.
        assert 0 <= struct.unpack(">f", exact(p, 4))[0] <= 20 and 0 <= p.varint() <= 20 and 0 <= struct.unpack(">f", exact(p, 4))[0] <= 20
        p.end()
    return p.id in (0x11, 0x26, 0x5C, 0x5D, 0x64) or p.id in OTHERS


def answer(s):
    """Returns the next packet that isn't routine."""
    while routine(s, p := Body(s)):
        pass
    return p


def read_inventory(p):
    """The item and count in each slot that has any."""
    assert exact(p, 1) == b"\0"
    p.varint()
    found = {}
    for slot in range(p.varint() + 1):  # The last is on the mouse pointer.
        if count := p.varint():
            found[slot] = p.varint(), count
            assert exact(p, 2) == b"\0\0"
    p.end()
    return found


def play(s, registries, keep_alives, back=False):
    """Enters the world, checks every chunk, then answers `keep_alives` Keep Alives. With `back`, they were here before."""
    p = Body(s)
    assert p.id == 0x2B, "expected Login (play)"
    exact(p, 5)
    worlds = [p.text() for _ in range(p.varint())]
    p.varint()
    view = p.varint()
    p.varint()
    exact(p, 3)
    assert registries["minecraft:dimension_type"][p.varint()] == "minecraft:overworld"
    assert p.text() in worlds
    exact(p, 8)
    mode = exact(p, 1)[0]
    exact(p, 4)
    p.varint()
    exact(p, 1)
    p.end()
    p = Body(s)
    assert (p.id, p.rest()) == (0x0B, b"\1\0"), "expected Change Difficulty"
    p = Body(s)
    assert p.id == 0x38 and exact(p, 9)[0] & ~2 == {0: 0, 1: 13, 2: 0, 3: 5}[mode], "expected Player Abilities for mode %d" % mode
    play.mode = mode
    p = Body(s)
    assert p.id == 0x53, "expected Set Held Item"
    held = p.rest()[0]
    p = Body(s)
    assert p.id == 0x77 and p.varint() == 1290, "expected every recipe"  # tools/craft.py looks at them.
    p = Body(s)
    assert (p.id, p.varint()) == (0x41, 0), "expected which recipes they know"
    p = Body(s)
    assert p.id == 0x56, "expected Default Spawn Position"
    spawn = struct.unpack(">Q", exact(p, 8))[0]
    exact(p, 4)
    p.end()
    p = Body(s)
    assert p.id == 0x40, "expected Synchronize Player Position"
    x, y, z, _, _, relative = struct.unpack(">dddffb", exact(p, 33))
    assert relative == 0 and (back or (x, z, spawn) == (0.5, 0.5, int(y))), "spawn point and position disagree"
    s.sendall(joined(0, varint(p.varint())) + joined(0x1B, struct.pack(">dddff?", x, y, z, 0, 0, True)))
    p.end()
    p = Body(s)
    assert (p.id, p.rest()) == (0x22, b"\x0d\0\0\0\0"), "expected Game Event 13"
    p = Body(s)
    middle = int(x // 16), int(z // 16)
    assert (p.id, p.rest()) == (0x54, b"".join(varint(c & 0xFFFFFFFF) for c in middle)), "expected Center Chunk"
    p = Body(s)
    assert p.id == 0x13, "expected Set Container Content"
    play.carried = held, read_inventory(p)
    chunks = []
    size = 0
    started = time.perf_counter()
    while len(chunks) < (view * 2 + 1) ** 2:
        p = answer(s)
        assert (p.id, p.rest()) == (0x0D, b""), "expected Chunk Batch Start"
        batch = len(chunks)
        while (p := answer(s)).id == 0x27:
            size += p.wire_size
            place, column = read_chunk(p)
            if place == (0, 0) and not back:
                feet = int(y) + 64
                assert column[feet - 1] != 0 and not any(column[feet:]), "spawn isn't on the ground"
            chunks.append(place)
        assert p.id == 0x0C and p.varint() == len(chunks) - batch, "wrong batch size"
        s.sendall(joined(0x08, struct.pack(">f", 9.0)))
    seconds = time.perf_counter() - started
    rings = [max(abs(cx - middle[0]), abs(cz - middle[1])) for cx, cz in chunks]
    assert len(set(chunks)) == len(chunks), "chunks repeated"
    # Workers finish in any order, so only whole batches go outward.
    assert all(max(rings[i:i + 32]) <= min(rings[i + 32:i + 64], default=99) for i in range(0, len(rings), 32)), "far chunks came first"
    s.settimeout(15)
    times = []
    for _ in range(keep_alives):
        while (p := Body(s)).id == 0x64 or p.id in OTHERS:
            if p.id == 0x64:
                times.append((struct.unpack(">qq", p.rest())[0], time.perf_counter()))
        assert p.id == 0x26, "expected Keep Alive"
        s.sendall(joined(0x18, p.rest()))
    if keep_alives:
        times = times[-8:]  # Reading the chunks took a while, so older ones had been waiting.
        assert all(b[0] - a[0] == 20 for a, b in zip(times, times[1:])), "the time should come every 20 ticks"
        rate = (times[-1][0] - times[0][0]) / (times[-1][1] - times[0][1])
        assert len(times) == 8 and 19.8 < rate < 20.2, "%.2f ticks a second" % rate
    return chunks, view, size, seconds, (x, y, z)


def move(s, x, y, z):
    s.sendall(joined(0x1A, struct.pack(">ddd?", x, y, z, False)))


def expect_position(s, why):
    """Waits to be sent somewhere, confirms it, and returns where."""
    while (p := answer(s)).id != 0x40:
        pass
    x, y, z, _, _, relative = struct.unpack(">dddffb", exact(p, 33))
    assert relative == 0, why
    s.sendall(joined(0, varint(p.varint())))
    return x, y, z


def fly(s, chunks, view, start, stops):
    """Flies to each of `stops`, a list of chunks, as fast as the server allows. At each stop the
    client must have exactly the chunks around it."""
    have = set(chunks)
    center = (0, 0)
    batch = 0

    def take(p):
        nonlocal center, batch
        if p.id == 0x54:
            center = tuple(n - (n >> 31 << 32) for n in (p.varint(), p.varint()))
        elif p.id == 0x21:
            z, x = struct.unpack(">ii", p.rest())
            have.discard((x, z))
        elif p.id == 0x27:
            place, _ = read_chunk(p)
            assert place not in have, "sent a chunk twice"
            have.add(place)
            batch += 1
        elif p.id == 0x0C:
            assert p.varint() == batch, "wrong batch size"
            batch = 0
            s.sendall(joined(0x08, struct.pack(">f", 9.0)))
        else:
            assert p.id == 0x0D, "unexpected packet 0x%02X" % p.id

    x, y, z = start
    due = time.perf_counter()
    path = []
    while y < 210:  # Above any hill.
        y += 5
        path.append((x, y, z))
    for cx, cz in stops:
        goal = cx * 16 + 8.5, cz * 16 + 8.5
        while (far := ((goal[0] - x) ** 2 + (goal[1] - z) ** 2) ** 0.5) > 0:
            # Several packets can land in one tick, so stay well under ten blocks. Sinking slightly
            # keeps this from counting as hanging in the air.
            part = min(1, 5 / far)
            x, y, z = x + (goal[0] - x) * part, y - 0.04, z + (goal[1] - z) * part
            path.append((x, y, z))
            if part == 1:
                break
        for place in path:
            due += 0.05
            while (left := due - time.perf_counter()) > 0:
                if select.select([s], [], [], left)[0] and not routine(s, p := Body(s)):
                    take(p)
            move(s, *place)
        path = []
        want = {(a, b) for a in range(cx - view, cx + view + 1) for b in range(cz - view, cz + view + 1)}
        while center != (cx, cz) or have != want or batch:
            take(answer(s))
        due = time.perf_counter()
    return x, y, z


def refusal(data):
    with connect() as s:
        s.sendall(data)
        return read_text_packet(s)["text"]


def closes(data):
    """True when the server hangs up on `data`."""
    with connect() as s:
        s.sendall(data)
        try:
            return s.recv(4096) == b""
        except ConnectionResetError:
            return True


def goodbye(s):
    """Waits to be disconnected, and returns why."""
    while (p := answer(s)).id != 0x1D:
        pass
    assert exact(p, 13) == b"\x0a\x08\x00\x09translate", "expected a translated message"
    why = exact(p, struct.unpack(">H", exact(p, 2))[0]).decode()
    assert p.rest() == b"\0" and s.recv(1) == b"", "should close after saying why"
    return why


def hover(name):
    """Hangs in the air until thrown out. Returns how many seconds that took, and why."""
    with connect() as s:
        chunks, view, _, _, (x, y, z) = play(s, configure(s, name, "1.21"), 0)
        started = time.perf_counter()
        for _ in range(3):
            y += 5
            move(s, x, y, z)
            time.sleep(0.05)
        why = goodbye(s)
        return time.perf_counter() - started, why


def float_on(name):
    """In creative mode nobody is thrown out for that."""
    with connect() as s:
        chunks, view, _, _, (x, y, z) = play(s, configure(s, name, "1.21"), 0)
        move(s, x, y + 5, z)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            assert answer_or_none(s, end) is None, "expected nothing more"


def answer_or_none(s, end):
    """The next packet that isn't routine, or None if none comes before `end`."""
    while (left := end - time.monotonic()) > 0:
        if select.select([s], [], [], left)[0] and not routine(s, p := Body(s)):
            return p


def spot(x, y, z):
    return struct.pack(">Q", (x & 0x3FFFFFF) << 38 | (z & 0x3FFFFFF) << 12 | y & 0xFFF)


def hears(s, kind, body):
    """Waits for a packet that starts with `body`, passing over any others, and returns all of it."""
    end = time.monotonic() + 3
    others = []
    while p := answer_or_none(s, end):
        rest = p.rest()
        if p.id == kind and rest.startswith(body):
            return rest
        others.append("0x%02X %s" % (p.id, rest[:40].hex()))
    raise AssertionError("never heard 0x%02X %s, but %s" % (kind, body.hex(), ", ".join(others)))


def meets(s, kind, test):
    """Waits for a packet about players that passes `test`, and returns its contents. `kind` may be several."""
    kinds = kind if isinstance(kind, tuple) else (kind,)
    end = time.monotonic() + 3
    while (left := end - time.monotonic()) > 0:
        if select.select([s], [], [], left)[0]:
            p = Body(s)
            if p.id in kinds and test(p.rest()):
                return p.rest()
            routine(s, p)
    raise AssertionError("never heard " + " or ".join("0x%02X" % k for k in kinds))


def online():
    return status()[0]["players"]["online"]


def offline_id(name):
    n = bytearray(hashlib.md5(b"OfflinePlayer:" + name.encode()).digest())
    n[6], n[8] = n[6] & 0x0F | 0x30, n[8] & 0x3F | 0x80
    return bytes(n)


def meet():
    """Two players see each other come, move, swing and go. A third takes the place of one with its name."""
    time.sleep(0.3)  # Whoever left last still counts until the next tick.
    before = online()
    with connect() as a, connect() as b, connect() as c:
        start = play(a, configure(a, new("Alice"), "1.21"), 0)[4]
        play(b, configure(b, new("Bob"), "1.21"), 0)
        assert online() == before + 2, "%d players online, not %d" % (online(), before + 2)
        assert b"multiplayer.player.joined" in meets(a, 0x6C, lambda d: new("Bob").encode() in d)
        meets(a, 0x3E, lambda d: offline_id(new("Bob")) in d)
        x, y, z = start
        for s in a, b:  # Everyone is seen once both stand still and have the chunks.
            move(s, x, y + 0.2, z)
        number = {}
        for s, name in (a, new("Bob")), (b, new("Alice")):
            # They may have seen them already, while they waited for chunks.
            seen = [d for who, d in arrivals if who is s and offline_id(name) in d]
            d = seen[0] if seen else meets(s, 0x01, lambda d: offline_id(name) in d)
            n = d.index(offline_id(name))
            number[name] = d[:n]
            assert d[n + 16:n + 18] == varint(128) and struct.unpack(">ddd", d[n + 18:n + 42]) in (start, (x, y + 0.2, z)), "wrong place"
        move(a, x + 1, y + 0.2, z)
        # As a step of 4096ths of a block, or in full if they left the ground or landed in that tick.
        step, whole = number[new("Alice")] + struct.pack(">h", 4096), number[new("Alice")] + struct.pack(">d", x + 1)
        meets(b, (0x2E, 0x70), lambda d: d.startswith((step, whole)))
        a.sendall(joined(0x36, varint(1)))
        meets(b, 0x03, lambda d: d == number[new("Alice")] + b"\3")
        a.sendall(joined(0x25, varint(0) + varint(0) + varint(0)))
        # Spectators are invisible, too.
        meets(b, 0x58, lambda d: d.startswith(number[new("Alice")] + b"\0\0" + (b"\x22" if play.mode == 3 else b"\2")))
        assert play(c, configure(c, new("Bob"), "1.21"), 0, back=True)[4] == (x, y + 0.2, z), "not where they were"
        assert goodbye(b) == "multiplayer.disconnect.duplicate_login"
        assert b"multiplayer.player.left" in meets(a, 0x6C, lambda d: b"left" in d)
        assert meets(a, 0x42, lambda d: True) == b"\1" + number[new("Bob")]
        assert meets(a, 0x3D, lambda d: True) == b"\1" + offline_id(new("Bob"))
        c.close()
        meets(a, 0x3D, lambda d: d == b"\1" + offline_id(new("Bob")))
        time.sleep(0.1)
        assert online() == before + 1, "someone who left still counts"


def come_back(creative):
    """Someone leaves far from spawn and comes back at once. They are where they were, with what they had."""
    name = new("Traveller")
    with connect() as s:
        x, y, z = play(s, configure(s, name, "1.21"), 0)[4]
        for _ in range(8):  # Over any hill, since every world has other ones.
            y += 8
            move(s, x, y, z)
            time.sleep(0.06)
        for i in range(6, 61, 6):  # Out over several chunks.
            move(s, x + i, y, z - i)
            time.sleep(0.06)
        s.sendall(joined(0x2F, b"\0\4"))
        if creative:
            s.sendall(joined(0x23, b"\2"))
            for slot, item, count in (40, 27, 5), (5, 1, 1), (9, 8, 64), (45, 35, 2):
                s.sendall(joined(0x32, struct.pack(">h", slot) + varint(count) + varint(item) + b"\0\0"))
        time.sleep(0.2)
    with connect() as s:
        place = play(s, configure(s, name, "1.21"), 0, back=True)[4]
        assert place == (x + 60, y, z - 60), "came back at %s, not %s" % (place, (x + 60, y, z - 60))
        assert play.carried == (4, {40: (27, 5), 5: (1, 1), 9: (8, 64), 45: (35, 2)} if creative else {}), play.carried


def fill(most):
    """Joins until the server is full. The next one is refused, until somebody leaves."""
    all = []
    try:
        for i in range(most):
            all.append(connect())
            play(all[-1], configure(all[-1], new("Full%d" % i), "1.21"), 0)
        for name in new("Late"), new("Later"):
            with connect() as s:
                s.sendall(hello(2) + login_start(name))
                p = Body(s, plain=True)
                assert p.id == 0 and b"server_full" in p.rest(), "let in one too many"
        all.pop().close()
        time.sleep(0.2)
        all.append(connect())
        configure(all[-1], new("Next"), "1.21")
    finally:
        for s in all:
            s.close()
    time.sleep(0.2)


def build():
    """One player builds while another watches. Then both leave the chunk, and it must still be there."""
    with connect() as a, connect() as b:
        x, y, z = 3, 0, 2
        for s, name in (a, new("Builder")), (b, new("Watcher")):
            _, view, _, _, start = play(s, configure(s, name, "1.21"), 0)
        y = int(start[1]) + 3
        # Breaks whatever is there, stands a deepslate pillar on the ground's height, and breaks it.
        a.sendall(joined(0x32, struct.pack(">h", 36) + varint(1) + varint(8) + b"\0\0") + joined(0x2F, b"\0\0"))
        move(a, start[0], start[1] + 2, start[2])
        for low in range(y - 4, y):
            a.sendall(joined(0x24, varint(0) + spot(x, low, z) + b"\1" + varint(low - y + 5)))
        hears(a, 0x05, varint(4))
        face = struct.pack(">fff?", 0.5, 1, 0.5, False)
        a.sendall(joined(0x38, varint(0) + spot(x, y - 5, z) + varint(1) + face + varint(5)))
        # It goes into the clicked block if that is only air or grass, where the ground is lower than at the spawn point.
        low = struct.unpack(">i", hears(b, 0x68, varint(402) + varint(4) + struct.pack(">i", x * 8 + 4))[7:11])[0] >> 3
        assert low in (y - 5, y - 4), "placed at the wrong height"
        hears(b, 0x09, spot(x, low, z) + varint(24905))
        hears(a, 0x05, varint(5))
        a.sendall(joined(0x24, varint(0) + spot(x, low, z) + b"\1" + varint(6)))
        hears(b, 0x28, struct.pack(">i", 2001) + spot(x, low, z) + struct.pack(">i?", 24905, False))
        hears(b, 0x09, spot(x, low, z) + varint(0))
        hears(a, 0x05, varint(6))


def flood(name):
    """Sends far more movements than anyone could make. They must all be handled, and ticks must stay on
    time meanwhile. Returns how long that took, and the ticks in that time."""
    with connect() as s:
        chunks, view, _, _, (x, y, z) = play(s, configure(s, name, "1.21"), 0)
        while (p := Body(s)).id != 0x64:
            routine(s, p)
        s.settimeout(30)
        started = time.perf_counter()
        s.sendall(joined(0x1D, b"\1") * 1_000_000 + joined(0x1A, struct.pack(">ddd?", x + 50, y, z, True)))
        times = []
        while (p := Body(s)).id != 0x40:
            if p.id == 0x64:
                times.append(time.perf_counter() - started)
            routine(s, p)
        return time.perf_counter() - started, times


def visit(version):
    """Joins, looks at every chunk, answers a Keep Alive, and checks it is still welcome."""
    with connect() as s:
        registries = configure(s, new("Steve" + version.replace(".", "_")), version)
        chunks, view, size, seconds, start = play(s, registries, 1)
        # Out past the chunks made at startup, then home.
        x, y, z = fly(s, chunks, view, start, [(14, 5), (-9, 12), (0, 0)])
        move(s, x + 6400, y, z)
        assert expect_position(s, "teleporting should be refused") == (x, y, z)
        move(s, x, y - 0.04, z)
        move(s, float("inf"), y, z)
        assert expect_position(s, "infinity is only too far") == (x, y - 0.04, z)
        s.sendall(joined(0, varint(99)))  # A confirmation of something else entirely is ignored.
        s.settimeout(1)
        try:
            assert s.recv(1) != b"", "dropped after a flight"
        except TimeoutError:
            pass  # Still connected, with nothing more to say.
    assert "minecraft:plains" in registries["minecraft:worldgen/biome"]
    assert all(len(set(names)) == len(names) > 0 for names in registries.values())
    return "join %s: %d registries, %d entries, %d chunks in %.0f KB and %.2f s, still there after a Keep Alive and a flight" % (
        version, len(registries), sum(map(len, registries.values())), len(chunks), size / 1e3, seconds)


def main():
    info, ms = status()
    print("status:", json.dumps(info))
    print("ping: %.2f ms" % ms)
    assert info["version"]["protocol"] == 767
    status(chunks=1)
    print("ok: one byte at a time")
    with ProcessPoolExecutor(2) as both:  # Together, since each waits ten seconds for a Keep Alive.
        for line in both.map(visit, ("1.21", "1.21.1")):
            print(line)
        with connect() as s:
            play(s, configure(s, new("Mode"), "1.21"), 0)
            creative, flies = play.mode == 1, play.mode in (1, 3)
        meet()
        print("ok: players see each other come, move, swing and go")
        come_back(creative)
        print("ok: whoever comes back is where they left, with what they had")
        if info["players"]["max"] <= 20:
            fill(info["players"]["max"])
            print("ok: only %d can play at once" % info["players"]["max"])
        if creative:
            build()
            print("ok: one player sees what another builds and breaks")
        hanging, flooding = both.submit(float_on if flies else hover, new("Hover")), both.submit(flood, new("Flood"))
        if flies:
            hanging.result()
            print("ok: hanging in the air is allowed")
        else:
            seconds, why = hanging.result()
            assert why == "multiplayer.disconnect.flying" and 3.9 < seconds < 5, (why, seconds)
            print("ok: hanging in the air is allowed for %.1f s" % seconds)
        seconds, times = flooding.result()
        assert all(abs(t - i) < 0.1 for i, t in enumerate(times, 1)), "a flood held up the ticks: %s" % times
        print("ok: a flood of a million movements took %.1f s, with every tick on time" % seconds)
    print("wrong version:", refusal(hello(2, 768) + login_start("Steve")))

    assert closes(varint(2_000_000)), "oversized frame"
    assert closes(b"\xff" * 5), "endless VarInt"
    assert closes(b"\x00"), "empty frame"
    assert closes(packet(0, varint(767) + varint(100000) + b"a")), "string longer than its packet"
    with connect() as s:
        configure(s, "Steve", "1.21")
        s.sendall(joined(0x18, bytes(8)))
        try:
            while s.recv(65536):
                pass
        except ConnectionResetError:
            pass
        print("ok: a Keep Alive nobody asked for is refused")
    assert closes(hello(2) + packet(3)), "configuration without a login"
    assert closes(hello(2) + login_start("a b")), "name with a space"
    with connect() as s:
        s.sendall(hello(2) + login_start("Steve") + joined(3))
        Body(s, plain=True), Body(s), Body(s)
        s.sendall(joined(2, text("mod:big") + os.urandom(32767)) + varint(40_000))
        assert s.recv(1) == b"", "oversized configuration frame"
    for claimed, real, why in (300, 10_000_000, "bomb"), (2_000_000_000, 300, "huge claim"), (300, 299, "short"):
        data = varint(claimed) + zlib.compress(bytes(real))
        with connect() as s:
            s.sendall(hello(2) + login_start("Steve"))
            Body(s, plain=True), Body(s)
            s.sendall(varint(len(data)) + data)
            assert s.recv(1) == b"", why
    with connect() as s:
        s.sendall(hello(1) + packet(0) * 5000)
        got = 0
        try:
            while data := s.recv(65536):
                got += len(data)
        except ConnectionResetError:
            pass
        assert got < 1000, "status flood got %d bytes back" % got
    with connect() as s:
        _, _, _, _, (x, y, z) = play(s, configure(s, new("Steve"), "1.21"), 0)
        move(s, float("nan"), y, z)
        assert goodbye(s) == "multiplayer.disconnect.invalid_player_movement"
    print("ok: malformed packets are refused")

    random.seed(1)
    for _ in range(2000):
        with connect() as s:
            s.sendall(os.urandom(random.randrange(1, 80)))
    print("ok: 2000 connections of random bytes")
    for i in range(500):  # ask for a reply, then vanish
        s = connect()
        joining = hello(2) + login_start("Steve") + joined(3) + known_packs("1.21") + joined(3)
        s.sendall(joining if i % 2 else hello(1) + packet(0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        s.close()
    print("ok: 500 clients that vanish mid-reply")
    status()
    print("ok: still answering")


if __name__ == "__main__":
    main()
