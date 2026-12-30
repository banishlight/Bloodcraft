#!/usr/bin/env python3
"""Checks a running server the way the Minecraft server list does, then tries to break it.

usage: python3 tools/ping.py [host] [port]
Uses only the Python standard library and none of Bloodcraft's own code.
"""
import hashlib, json, os, random, socket, struct, sys, time

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 25565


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
    return socket.create_connection((HOST, PORT), timeout=5)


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

    def __init__(self, s):
        self.data = exact(s, read_varint(s))
        self.id = self.varint()

    def recv(self, n):
        got, self.data = self.data[:n], self.data[n:]
        return got

    def varint(self):
        return read_varint(self)

    def text(self):
        return exact(self, self.varint()).decode()

    def nbt_text(self):
        assert exact(self, 1) == b"\x08", "expected an NBT string"
        return exact(self, struct.unpack(">H", exact(self, 2))[0]).decode()

    def end(self):
        assert not self.data, "%d bytes left over in packet 0x%02X" % (len(self.data), self.id)


def login_start(name):
    return packet(0, text(name) + bytes(16))


def known_packs(version):
    return packet(7, varint(1) + text("minecraft") + text("core") + text(version))


CLIENT_INFO = packet(0, text("en_us") + bytes([12, 0, 1, 127, 1, 0, 1]))
BRAND = packet(2, text("minecraft:brand") + text("vanilla"))


def join(name, version):
    """Logs in and configures like a real client. Returns the registries and the farewell."""
    with connect() as s:
        s.sendall(hello(2) + login_start(name))
        p = Body(s)
        assert p.id == 2, "expected Login Success"
        want = bytearray(hashlib.md5(b"OfflinePlayer:" + name.encode()).digest())
        want[6] = want[6] & 0x0F | 0x30
        want[8] = want[8] & 0x3F | 0x80
        assert exact(p, 16) == want, "wrong offline UUID"
        assert p.text() == name and exact(p, 2) == b"\0\0"
        p.end()
        s.sendall(packet(3) + CLIENT_INFO + BRAND)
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
        s.sendall(packet(3))
        p = Body(s)
        assert p.id == 0x1D, "expected Disconnect"
        farewell = p.nbt_text()
        p.end()
        assert s.recv(1) == b"", "server should close after the farewell"
        return registries, farewell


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


info, ms = status()
print("status:", json.dumps(info))
print("ping: %.2f ms" % ms)
assert info["version"]["protocol"] == 767
status(chunks=1)
print("ok: one byte at a time")
for version in "1.21", "1.21.1":
    registries, farewell = join("Steve", version)
    assert registries["minecraft:dimension_type"][0] == "minecraft:overworld"
    assert "minecraft:plains" in registries["minecraft:worldgen/biome"]
    assert all(len(set(names)) == len(names) > 0 for names in registries.values())
    print("join %s: %d registries, %d entries. %s" % (
        version, len(registries), sum(map(len, registries.values())), farewell))
print("wrong version:", refusal(hello(2, 768) + login_start("Steve")))

assert closes(varint(2_000_000)), "oversized frame"
assert closes(b"\xff" * 5), "endless VarInt"
assert closes(b"\x00"), "empty frame"
assert closes(packet(0, varint(767) + varint(100000) + b"a")), "string longer than its packet"
assert closes(hello(2) + packet(3)), "configuration without a login"
assert closes(hello(2) + login_start("a b")), "name with a space"
with connect() as s:
    s.sendall(hello(2) + login_start("Steve") + packet(3))
    Body(s), Body(s)
    s.sendall(packet(2, text("mod:big") + bytes(32767)) + varint(40_000))
    assert s.recv(1) == b"", "oversized configuration frame"
with connect() as s:
    s.sendall(hello(1) + packet(0) * 5000)
    got = 0
    try:
        while data := s.recv(65536):
            got += len(data)
    except ConnectionResetError:
        pass
    assert got < 1000, "status flood got %d bytes back" % got
print("ok: malformed packets are refused")

random.seed(1)
for _ in range(2000):
    with connect() as s:
        s.sendall(os.urandom(random.randrange(1, 80)))
print("ok: 2000 connections of random bytes")
for i in range(500):  # ask for a reply, then vanish
    s = connect()
    joining = hello(2) + login_start("Steve") + packet(3) + known_packs("1.21")
    s.sendall(joining if i % 2 else hello(1) + packet(0))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    s.close()
print("ok: 500 clients that vanish mid-reply")
status()
print("ok: still answering")
