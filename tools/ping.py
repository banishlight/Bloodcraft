#!/usr/bin/env python3
"""Checks a running server the way the Minecraft server list does, then tries to break it.

usage: python3 tools/ping.py [host] [port]
Uses only the Python standard library and none of Bloodcraft's own code.
"""
import json, os, random, socket, struct, sys, time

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


def hello(state):
    return packet(0, varint(767) + text(HOST) + struct.pack(">H", PORT) + varint(state))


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
with connect() as s:
    s.sendall(hello(2) + packet(0, text("Steve") + bytes(16)))
    print("join:", read_text_packet(s)["text"])

assert closes(varint(2_000_000)), "oversized frame"
assert closes(b"\xff" * 5), "endless VarInt"
assert closes(b"\x00"), "empty frame"
assert closes(packet(0, varint(767) + varint(100000) + b"a")), "string longer than its packet"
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
for _ in range(500):  # ask for a reply, then vanish
    s = connect()
    s.sendall(hello(1) + packet(0))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    s.close()
print("ok: 500 clients that vanish mid-reply")
status()
print("ok: still answering")
