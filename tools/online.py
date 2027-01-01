#!/usr/bin/env python3
"""Checks online mode from outside: plays both a client that encrypts and the Mojang service that knows who joined.

usage: python3 tools/online.py ./bloodcraft

Starts the server itself, with a folder of its own. Needs Python's `cryptography`, whose encryption is not the code we use.
Nothing here talks to the real Mojang. Only a real client with a real account can check that.
"""
import base64, datetime, hashlib, http.server, ipaddress, json, os, resource, socket, ssl, struct, sys, tempfile, threading, time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

import ping
from ping import Body, exact, hello, joined, login_start, packet, text, varint
from saving import Server

PORT = 25661
MOJANG = 25662


def certificate(folder, name, address):
    """A certificate that vouches for itself. Returns the files of it and its key."""
    key = rsa.generate_private_key(65537, 2048)
    who = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Not Mojang")])
    now = datetime.datetime.utcnow()
    made = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(1)).not_valid_after(now + datetime.timedelta(2))
            .add_extension(x509.SubjectAlternativeName([address]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    files = os.path.join(folder, name + ".crt"), os.path.join(folder, name + ".key")
    open(files[0], "wb").write(made.public_bytes(serialization.Encoding.PEM))
    open(files[1], "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return files


def profile(name):
    """Who Mojang would say this is. Accounts whose names differ only in what follows a dot are the same one."""
    return hashlib.sha256(b"account " + name.split(".")[0].encode()).digest()[:16]


def skin(name):
    value = base64.b64encode(json.dumps({"skin of": name, "filling": "x" * 300}).encode()).decode()
    return value, base64.b64encode(hashlib.sha512(name.encode()).digest() * 8).decode()


def skin_bytes(name):
    value, signature = skin(name)
    return varint(1) + text("textures") + text(value) + b"\1" + text(signature)


class Mojang(http.server.BaseHTTPRequestHandler):
    """Knows who joined which server. What a name starts with decides how it answers."""
    protocol_version = "HTTP/1.1"
    joined = {}
    asked = []

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        name, server = q["username"][0], q["serverId"][0]
        Mojang.asked.append(name)
        assert url.path == "/session/minecraft/hasJoined" and set(q) == {"username", "serverId"}
        if name.startswith("Slow"):
            time.sleep(1.5)
        if name.startswith("Never"):
            time.sleep(8)
        if name.startswith("Broken"):
            return self.answer(500, b"oops")
        if name.startswith("Hangup"):
            self.close_connection = True
            return self.connection.shutdown(socket.SHUT_RDWR)
        if Mojang.joined.get(server) != name:
            return self.answer(204, None)
        value, signature = skin(name)
        body = json.dumps({"id": profile(name).hex(), "name": name, "properties": [{"name": "textures", "value": value, "signature": signature}], "profileActions": []}).encode()
        self.answer(200, body, chunked=name.startswith("Chunky"))

    def do_POST(self):
        """Who has these names? Asked when a command is about someone who was never here."""
        assert self.path == "/minecraft/profile/lookup/bulk/byname" and self.headers["Content-Type"] == "application/json"
        found = []
        for name in json.loads(self.rfile.read(int(self.headers["Content-Length"]))):
            Mojang.asked.append("who is " + name)
            if name.startswith("slow"):
                time.sleep(1.5)
            if not name.startswith("nobody"):
                found.append({"id": profile(name.capitalize()).hex(), "name": name.capitalize()})
        self.answer(200, json.dumps(found).encode())

    def answer(self, status, body, chunked=False):
        self.send_response(status)
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for i in range(0, len(body), 100):
                part = body[i:i + 100]
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
                time.sleep(0.01)
            return self.wfile.write(b"0\r\n\r\n")
        if body is not None:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_):
        pass


class Service(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 512

    def finish_request(self, request, address):  # On the thread of each request, so that a slow one holds up nobody.
        try:
            with self.trust.wrap_socket(request, server_side=True) as s:
                super().finish_request(s, address)
        except OSError:
            pass  # It didn't trust us, or left.


def service(port, files):
    s = Service(("127.0.0.1", port), Mojang)
    s.trust = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    s.trust.load_cert_chain(*files)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class Secret:
    """A socket that encrypts, once it has a secret."""

    def __init__(self):
        self.s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.ways = None

    def encrypt(self, secret):
        both = Cipher(algorithms.AES(secret), modes.CFB8(secret))
        self.ways = both.encryptor(), both.decryptor()

    def sendall(self, data):
        self.s.sendall(self.ways[0].update(data) if self.ways else data)

    def recv(self, n):
        data = self.s.recv(n)
        return self.ways[1].update(data) if self.ways else data

    def fileno(self):
        return self.s.fileno()

    def settimeout(self, t):
        self.s.settimeout(t)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.close()


def greet(s, name):
    """Says who we are. Returns the server's key and challenge."""
    s.sendall(hello(2) + login_start(name))
    p = Body(s, plain=True)
    assert p.id == 1 and p.text() == "", "expected Encryption Request"
    der = exact(p, p.varint())
    challenge = exact(p, p.varint())
    assert len(challenge) == 4 and exact(p, 1) == b"\1"
    p.end()
    return der, challenge


def agree(s, name, tell=True, after=b""):
    der, challenge = greet(s, name)
    key = serialization.load_der_public_key(der)
    assert key.key_size == 1024
    secret = os.urandom(16)
    if tell:
        # As Java does it: the hash is a signed number.
        n = int.from_bytes(hashlib.sha1(secret + der).digest(), "big", signed=True)
        Mojang.joined["%s%x" % ("-" if n < 0 else "", abs(n))] = name
    sealed = [key.encrypt(d, padding.PKCS1v15()) for d in (secret, challenge)]
    s.sendall(packet(1, b"".join(varint(len(d)) + d for d in sealed)) + after)
    s.encrypt(secret)


def log_in(s, name):
    agree(s, name)
    p = Body(s, plain=True)
    assert p.id == 3 and p.varint() == 256, "expected Set Compression, not %r" % p.rest()
    p.end()
    p = Body(s)
    assert p.id == 2 and exact(p, 16) == profile(name), "expected Login Success with Mojang's UUID"
    assert p.text() == name and p.rest() == skin_bytes(name) + b"\0", "wrong name or skin"


def enter(s, name, back=False):
    return ping.play(s, ping.configure(s, name, "1.21", log_in), 0, back)


def refused(name, **how):
    """How someone is turned away."""
    with Secret() as s:
        agree(s, name, **how)
        p = Body(s, plain=True)
        assert p.id == 0, "expected to be turned away"
        why = json.loads(p.text())["translate"]
        p.end()
        assert s.recv(1) == b"", "should have hung up"
        return why.removeprefix("multiplayer.disconnect.")


def dropped(data):
    """Whether the server hangs up without a word when it gets `data` instead of an Encryption Response."""
    with Secret() as s:
        der, challenge = greet(s, "Liar")
        s.sendall(data(serialization.load_der_public_key(der), challenge))
        try:
            return s.recv(1) == b""
        except ConnectionResetError:
            return True


def lies():
    seal = lambda key, *parts: b"".join(varint(128) + key.encrypt(d, padding.PKCS1v15()) for d in parts)
    secret = bytes(16)
    asked = len(Mojang.asked)
    for data in (
        lambda key, c: packet(1, seal(key, secret, b"nope")),
        lambda key, c: packet(1, seal(key, secret, c + b"\0")),
        lambda key, c: packet(1, seal(key, bytes(15), c)),
        lambda key, c: packet(1, seal(key, bytes(32), c)),
        lambda key, c: packet(1, seal(key, b"", c)),
        lambda key, c: packet(1, varint(128) + bytes(128) + seal(key, c)),
        lambda key, c: packet(1, (varint(128) + b"\xff" * 128) * 2),
        lambda key, c: packet(1, varint(0) * 2),
        lambda key, c: packet(1, varint(0xFFFFFFFF) + bytes(200)),
        lambda key, c: packet(1, varint(3000) + bytes(3000)),
        lambda key, c: packet(1, seal(key, secret, c)) + b"\0",
        lambda key, c: packet(1, seal(key, secret, c) + b"\0"),
        lambda key, c: packet(3),
        lambda key, c: login_start("Again"),
    ):
        assert dropped(data), "a lie was believed"
    assert len(Mojang.asked) == asked, "Mojang was bothered with a liar"


def run(binary, world, env, *more):
    return Server([binary, "--home", os.path.dirname(os.path.abspath(world)), "--world", world, "--port", str(PORT), "--view", "6", "--radius", "4", *more], "listening", env={**os.environ, **env})


def names(ours, folder):
    """Types commands about people who were never here."""
    def order(line, answer):
        started = time.monotonic()
        ours.process.stdin.write(line.encode() + b"\n")
        ours.process.stdin.flush()
        while answer not in ours.said():
            assert time.monotonic() - started < 5, "no '%s' after '%s':\n%s" % (answer, line, ours.said()[-500:])
            time.sleep(0.01)
        return time.monotonic() - started

    def ops(*want):
        """Waits until exactly these are in the file, which is written a moment after the answer."""
        end = time.monotonic() + 5
        while (now := [o["uuid"].replace("-", "") for o in json.load(open(os.path.join(folder, "ops.json")))]) != [profile(n).hex() for n in want]:
            assert time.monotonic() < end, "wrong operators: %s" % now
            time.sleep(0.02)

    order("op stranger", "Made Stranger a server operator")
    ops("Stranger")
    asked = len(Mojang.asked)
    order("deop STRANGER", "Made Stranger no longer a server operator")
    ops()
    assert len(Mojang.asked) == asked, "asked about someone it knows"
    order("op Nobody1", "That player does not exist")
    ours.process.stdin.write(b"ban Slowpoke\n")
    assert order("list", "players online") < 1, "a question held up the others"
    order("list", "Banned Slowpoke: Banned by an operator.")
    order("banlist", "Slowpoke was banned by Server")


def known(s, name):
    """Waits until `s` hears of `name`, with their skin."""
    ping.meets(s, 0x3E, lambda d: profile(name) in d and skin_bytes(name) in d)


def main(binary):
    resource.setrlimit(resource.RLIMIT_NOFILE, (4096, 4096))
    lists = []
    before = ping.routine
    ping.PORT = PORT

    def routine(s, p):
        if p.id == 0x3E:
            lists.append((s, p.rest()))
        return before(s, p)

    ping.routine = routine
    with tempfile.TemporaryDirectory() as folder:
        good = certificate(folder, "good", x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
        other = certificate(folder, "other", x509.DNSName("sessionserver.mojang.com"))
        world = os.path.join(folder, "world")
        ask = "--session-server", "127.0.0.1:%d" % MOJANG
        trust = {"SSL_CERT_FILE": good[0]}
        fake = service(MOJANG, good)
        try:
            ours = run(binary, world, trust, *ask)
            with Secret() as a, Secret() as b:
                place = enter(a, "Alice")[4]
                enter(b, "Chunky")
                assert any(who is b and skin_bytes("Alice") in d for who, d in lists), "newcomers don't see skins"
                known(a, "Chunky")
                print("ok: players join encrypted, and all see each other's skins")
                ping.move(a, place[0], place[1] + 8, place[2])  # Over whatever ground is there.
                ping.move(a, place[0] + 3, place[1] + 8, place[2])
                time.sleep(0.2)
                with Secret() as c:
                    again = enter(c, "Alice.2", back=True)[4]
                    assert again[0] == place[0] + 3, "not where that account was"
                    assert ping.goodbye(a) == "multiplayer.disconnect.duplicate_login"
                print("ok: an account keeps its place whatever its name, and plays only once")
            names(ours, folder)
            print("ok: Mojang is asked who someone is that a command is about, and nobody waits meanwhile")
            assert refused("Stranger", tell=False) == "unverified_username"
            assert ours.process.poll() is None
            lies()
            print("ok: whoever Mojang doesn't know is turned away, and liars are dropped")

            for name in "Broken", "Hangup":
                assert refused(name) == "authservers_down", name
            started = time.monotonic()
            with ThreadPoolExecutor(12) as many:
                slow = [many.submit(refused, "Never%d" % i) for i in range(8)]
                time.sleep(0.3)
                for i in range(2):
                    with Secret() as s:
                        log_in(s, "Quick%d" % i)
                quick = time.monotonic() - started
                assert quick < 1.5, "a slow answer held up others for %.1f s" % quick
                assert all(f.result() == "authservers_down" for f in slow)
                assert 4 < time.monotonic() - started < 8
            print("ok: a broken or silent Mojang turns people away, and holds up nobody else")

            for i in range(30):  # Gone before the answer.
                with Secret() as s:
                    agree(s, "Slow%d" % i)
            started = time.monotonic()
            with ThreadPoolExecutor(100) as many:
                def one(i):
                    with Secret() as s:
                        log_in(s, "Crowd%d" % i)
                list(many.map(one, range(300)))
            print("ok: 300 log in at once, in %.1f s" % (time.monotonic() - started))
            time.sleep(1.5)
            with Secret() as s:
                log_in(s, "Later")

            fake.shutdown()
            fake.server_close()
            started = time.monotonic()
            assert refused("Alice") == "authservers_down" and time.monotonic() - started < 2
            fake = service(MOJANG, other)
            assert refused("Alice") == "authservers_down", "took a certificate for another name"
            fake.shutdown()
            fake.server_close()
            fake = service(MOJANG, good)
            with Secret() as s:
                log_in(s, "Alice")
            print("ok: nobody gets in while Mojang is away, and all do when it is back")
            assert ours.stop() == 0, ours.said()
            assert ours.said().count("can't ask") == 1, "should have complained once:\n" + ours.said()

            ours = run(binary, world, {}, *ask)
            asked = len(Mojang.asked)
            assert refused("Alice") == "authservers_down" and len(Mojang.asked) == asked, "believed a stranger"
            assert ours.stop() == 0 and "certificate" in ours.said(), ours.said()
            print("ok: only a service that this machine trusts is believed")

            ours = run(binary, world, trust, *ask, "--max-players", "0")
            assert refused("Alice") == "server_full"
            assert ours.stop() == 0
            ours = run(binary, world, trust, "--session-server", "nowhere.invalid")
            assert refused("Alice") == "authservers_down"
            assert ours.stop() == 0 and "can't be found" in ours.said(), ours.said()
            print("ok: a full server says so, and so does one that can't find Mojang")
        finally:
            for s in Server.all:
                if s.process.poll() is None:
                    s.process.kill()
    print("all fine")


if __name__ == "__main__":
    main(sys.argv[1])
