#!/usr/bin/env python3
"""Prints the table in src/tags.blood, from what a real vanilla 1.21 server tells clients that join.

usage: python3 tools/tags.py VANILLA_PORT > src/tags.blood

docs/ticking.md says how to set up the server. It must have no data packs of its own.
"""
import socket, sys, zlib

from compare import Fields
from ping import hello, joined, known_packs, login_start


def packets(port):
    """Everything a server sends while a client joins, until the configuration is over."""
    f = socket.create_connection(("127.0.0.1", port), timeout=10)
    f.sendall(hello(2) + login_start("Tags"))
    r, packed, login = f.makefile("rb"), False, True
    while True:
        size = shift = 0
        while True:
            b = r.read(1)[0]
            size |= (b & 127) << shift
            shift += 7
            if b < 128:
                break
        p = Fields(r.read(size))
        if packed:
            whole = p.varint()
            p = Fields(zlib.decompress(p.data[p.at:]) if whole else p.data[p.at:])
        kind = p.varint()
        if login:
            packed = packed or kind == 3
            if kind == 2:
                f.sendall(joined(3))
                login = False
            continue
        if kind == 0x0E:
            f.sendall(known_packs("1.21"))
        if kind == 3:
            return
        yield kind, p


def text(p):
    return p.recv(p.varint()).decode().removeprefix("minecraft:")


def ranges(all):
    """Numbers, with those that count up as one range. Their order means something in `tooltip_order`."""
    out = []
    for n in all:
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return " ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


rows, kinds = [], 0
for kind, p in packets(int(sys.argv[1])):
    if kind == 0x0D:
        kinds = p.varint()
        for _ in range(kinds):
            registry, tags = text(p), {}
            for _ in range(p.varint()):
                name = text(p)
                tags[name] = ranges([p.varint() for _ in range(p.varint())])
            rows += [(registry, name, tags[name]) for name in sorted(tags)]
print("""/// Vanilla's tags: names for groups of blocks, items and so on, such as everything that can be climbed. Clients only know those
/// that we tell them.
///
/// The table is printed by `tools/tags.py`.
namespace bloodcraft.tags
""")
print(f"""/// Adds the packet with all of them.
pub fn push_all(mut out: std.bytes.Bytes) {{
    let b = std.bytes.Bytes.with_capacity(26000)
    bloodcraft.wire.push_varint(mut b, {kinds}) // Kinds of things that have any.
    let at: u64 = 0
    while at < TAGS.len() {{
        let end = at
        while end < TAGS.len() && TAGS[end].0 == TAGS[at].0 {{ end += 1 }}
        bloodcraft.wire.push_string(mut b, "minecraft:${{TAGS[at].0}}")
        bloodcraft.wire.push_varint(mut b, (end - at).to_i32())
        for i in at..end {{
            bloodcraft.wire.push_string(mut b, "minecraft:${{TAGS[i].1}}")
            let all = numbers(TAGS[i].2)
            bloodcraft.wire.push_varint(mut b, all.len().to_i32())
            for n in all {{ bloodcraft.wire.push_varint(mut b, n.to_i32()) }}
        }}
        at = end
    }}
    bloodcraft.wire.push_packet(mut out, 0x0D, b.view_of())
}}

/// Everything a tag stands for, by number, or `.None` if there is no such tag.
pub fn of(kind: str, name: str) -> Option<Vec<u32>> {{
    for t in TAGS {{ if t.0 == kind && t.1 == name {{ return .Some(numbers(t.2)) }} }}
    .None
}}

/// Whether something has a tag.
pub fn has(kind: str, name: str, number: u32) -> bool {{
    for t in TAGS {{
        if t.1 != name || t.0 != kind {{ continue }}
        let (from, n): (Option<u32>, u32) = (.None, 0)
        for i in 0..=t.2.len() {{
            let b = if i < t.2.len() {{ t.2.byte(i) }} else {{ 32 }}
            if b >= 48 && b < 58 {{
                n = n * 10 + (b - 48).to_u32()
                continue
            }}
            if b == 45 {{ from = .Some(n) }} else {{
                if (from ?? n) <= number && number <= n {{ return true }}
                from = .None
            }}
            n = 0
        }}
        return false
    }}
    false
}}

priv fn numbers(text: str) -> Vec<u32> {{
    let all: Vec<u32> = []
    let (from, n): (Option<u32>, u32) = (.None, 0)
    if text.is_empty() {{ return all }}
    for i in 0..=text.len() {{
        let b = if i < text.len() {{ text.byte(i) }} else {{ 32 }}
        if b >= 48 && b < 58 {{
            n = n * 10 + (b - 48).to_u32()
            continue
        }}
        if b == 45 {{ from = .Some(n) }} else {{
            for k in (from ?? n)..=n {{ all.push(k) }}
            from = .None
        }}
        n = 0
    }}
    all
}}

/// What kind of thing each is for, its name, and the numbers of those in it.
priv const TAGS: [(str, str, str); {len(rows)}] = [""")
for r in rows:
    print('    ("%s", "%s", "%s"),' % r)
print("]")
