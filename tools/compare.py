#!/usr/bin/env python3
"""Plays the same game on Bloodcraft and on a real vanilla 1.21 server, and compares every answer.

usage: python3 tools/compare.py OURS_PORT VANILLA_PORT RCON_PORT RCON_PASSWORD [players] [steps] [seed]

Both servers must be on this machine. docs/ticking.md says how to set up the vanilla one. Its world is
overwritten around the origin, so give it one of its own.
"""
import math, os, random, select, socket, struct, sys, time, zlib

from ping import BRAND, CLIENT_INFO, hello, joined, known_packs, login_start, unpack, varint

NAMES = {1: "stone", 9: "grass_block", 10: "dirt", 79: "bedrock", 80: "water", 112: "sand", 24905: "deepslate"}
REACH = 2  # Chunks copied each way from the origin.
LOW, HIGH = 8 - REACH * 16, 8 + REACH * 16  # Players turn back here, a safe way from where the copy ends.
TICK = 0.05
# What players like to do, as the kinds in `Pair.step`. Some do anything at all, some mostly walk and
# sneak, some hang in the air until they are thrown out, and some dive.
MOODS = (range(16), (0, 1, 2, 3, 4, 5, 6, 7, 8, 12), (0, 1, 2, 14), (0, 1, 2, 5, 6, 6, 7, 9, 12, 12, 13))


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
        self.chunks = {} if keep_chunks else None
        self.count, self.gone = 0, False
        self.place = None
        self.ticks = []  # When some of the server's ticks began.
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
            if size > 2000 and self.phase == "play" and self.chunks is None:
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
                read_blocks(p, self.chunks)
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


def read_blocks(p, chunks):
    x, z = struct.unpack(">ii", p.recv(8))
    if max(abs(x), abs(z)) > REACH:
        return
    assert p.recv(2) == b"\x0a\x0c"  # Heightmaps: skip up to three long arrays.
    p.at -= 1
    while (tag := p.recv(1)[0]) != 0:
        assert tag == 12
        p.recv(struct.unpack(">H", p.recv(2))[0])
        p.recv(8 * struct.unpack(">i", p.recv(4))[0])
    p.varint()
    blocks = []
    for _ in range(24):
        p.recv(2)
        blocks += unpack(p, 4096, 8)
        unpack(p, 64, 3)
    chunks[x, z] = blocks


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

    def step(self, clients, pairs):
        """Sends what `pairs` planned at the next moment, and compares the answers. Ticks that are
        already over are skipped, on both alike."""
        self.due += TICK
        pump(clients, self.due)
        while time.monotonic() > self.due + 0.003:  # Reading took too long: the moment has passed.
            self.due += TICK
            self.missed += 1
            pump(clients, self.due)
        for p in pairs:
            p.send()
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
    wait([c], lambda: len(c.chunks) == (REACH * 2 + 1) ** 2 and c.place)
    c.s.close()
    return c.chunks, c.place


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
    for (cx, cz), blocks in chunks.items():
        for y in range(-64, 320, 96):
            rcon("fill %d %d %d %d %d %d air" % (cx * 16, y, cz * 16, cx * 16 + 15, y + 95, cz * 16 + 15))
        for x, y, z, x2, y2, z2, kind in boxes(blocks):
            rcon("fill %d %d %d %d %d %d %s" % (cx * 16 + x, y, cz * 16 + z, cx * 16 + x2, y2, cz * 16 + z2, NAMES[kind]))


class Pair:
    """The same player on both servers, doing the same things."""

    def __init__(self, number, seed, ports):
        self.number = number
        self.name = "P%d_%d" % (seed, time.time() % 1e6)  # Vanilla remembers old names.
        self.random = random.Random(seed)
        self.mood = MOODS[seed % len(MOODS)]
        self.both = [Client(port, self.name) for port in ports]
        self.log = []
        self.at = None
        self.answers = 0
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
        self.next = [b"".join(c.confirm) + data for c in self.both]
        for c in self.both:
            c.confirm = []

    def send(self):
        for c, data in zip(self.both, self.next):
            c.send(data)

    def check(self):
        """Compares what the servers said since the last step."""
        ours, vanilla = (c.heard for c in self.both)
        if ours != vanilla:
            self.differs = "%s after %d steps\n  did:     %s\n  ours:    %s\n  vanilla: %s" % (self.name, len(self.log), "\n           ".join(map(str, self.log[-4:])), ours, vanilla)
        self.answers += len(ours)
        for kind, *rest in ours:
            if kind == "go":
                self.at = tuple(rest[:3])
        self.settle()

    def over(self):
        return self.differs or any(c.gone for c in self.both)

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


def play(ports, rcon, spawn, pools, seeds, steps):
    """Plays each seed at the same time. Returns the pairs."""
    pairs = [Pair(i, seed, ports) for i, seed in enumerate(seeds)]
    clients = [c for p in pairs for c in p.both]
    wait(clients, lambda: all(p.ready() for p in pairs) or any(c.gone for c in clients))
    assert not any(c.gone for c in clients), [c.heard for c in clients if c.gone][:1]
    for p in pairs:
        rcon("team join quiet " + p.name)
        rcon("effect give %s resistance infinite 255 true" % p.name)
        rcon("tp %s %r %r %r 0 0" % ((p.name,) + spawn))
    pump(clients, time.monotonic() + 0.5)
    for p in pairs:
        p.begin(spawn)
        p.plan("confirm", b"")
        p.send()
    beat = Beat(pairs)
    # Fly to somewhere of their own first.
    paths = [arrive(p, spawn, pools) for p in pairs]
    for step in range(max(map(len, paths)) + steps):
        playing = [p for p in pairs if not p.over()]
        for p in playing:
            path = paths[p.number]
            if step < len(path):
                p.at = path[step]
                p.plan(("arrive",) + p.at, joined(0x1A, struct.pack(">ddd?", *p.at, False)))
            else:
                p.step()
        beat.step(clients, playing)
    for c in clients:
        c.s.close()
    if beat.missed > steps / 5:
        print("this computer is too busy: %d ticks missed" % beat.missed)
    return pairs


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
    ours, vanilla, console = map(int, sys.argv[1:4])
    rcon = Rcon(console, sys.argv[4])
    players, steps, seed = [int(sys.argv[i]) if len(sys.argv) > i else d for i, d in ((5, 24), (6, 300), (7, 1))]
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
        there, _ = look_around(vanilla)
        print("copied %d chunks in %.0f s" % (len(chunks), time.monotonic() - started))
    wrong = sum(a != b for at in chunks for a, b in zip(chunks[at], there[at]))
    assert not wrong, "%d blocks differ after copying" % wrong
    pools = [(cx * 16 + (i & 15) + 0.5, cz * 16 + (i >> 4) + 0.5) for (cx, cz), blocks in chunks.items() for i in range(256) if blocks[(63 + 64) << 8 | i] == 80]
    pools = [(x, z) for x, z in pools if LOW < x < HIGH and LOW < z < HIGH]
    rcon("team add quiet")
    rcon("team modify quiet collisionRule never")
    pairs = play((ours, vanilla), rcon, spawn, pools, range(seed, seed + players), steps)
    print("%d players, %d steps, %d answers" % (players, sum(len(p.log) for p in pairs), sum(p.answers for p in pairs)))
    # A slow moment on either server can still split what was sent, so only what happens twice counts.
    odd = [seed + i for i, p in enumerate(pairs) if p.differs]
    if odd:
        again = play((ours, vanilla), rcon, spawn, pools, odd, steps)
        odd = [p for p in again if p.differs]
        print("%d differed, and %d of them again in %d steps: %s" % (len(again), len(odd), sum(len(p.log) for p in again), " ".join(p.name for p in odd)))
        for p in odd[:4]:
            print(p.differs)
    there, _ = look_around(vanilla)
    assert there == chunks, "the vanilla world changed while playing"
    sys.exit(bool(odd))


if __name__ == "__main__":
    main()
