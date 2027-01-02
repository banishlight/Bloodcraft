#!/usr/bin/env python3
"""Types commands at a server in a terminal, and checks that the line stays at the bottom: console.py ./bloodcraft"""
import fcntl, os, pty, re, select, signal, struct, subprocess, sys, tempfile, termios, time


class Terminal:
    """A terminal that understands just what the server may send: text, new lines, back to the start, clear the line, and go right."""

    def __init__(self, binary, home, *options, wide=60):
        self.master, slave = pty.openpty()
        self.size(wide)
        self.before = termios.tcgetattr(slave)
        self.slave = slave

        def own():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        self.server = subprocess.Popen([binary, "--home", home, "--online", "no", "--radius", "2", "--port", "25690", *options],
                                       stdin=slave, stdout=slave, stderr=slave, preexec_fn=own)
        self.lines, self.at, self.rest = [""], 0, ""

    def size(self, wide):
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", 24, wide, 0, 0))

    def read(self, seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and select.select([self.master], [], [], left)[0]:
            try:
                data = os.read(self.master, 65536).decode()
            except OSError:  # It has ended.
                return
            self.rest += data
            while m := re.match(r"\x1b\[(\d*)([A-Z])|[^\x1b]", self.rest, re.S):
                self.rest = self.rest[m.end():]
                c, line = m.group(0), self.lines[-1]
                if c == "\n":
                    self.lines.append("")  # The cursor stays in its column, but the server never counts on that.
                elif c == "\r":
                    self.at = 0
                elif m.group(2) == "K":
                    self.lines[-1] = line[:self.at]
                elif m.group(2) == "C":
                    self.at += int(m.group(1) or 1)
                elif m.group(2):
                    raise AssertionError("sent %r" % c)
                else:
                    self.lines[-1] = line[:self.at].ljust(self.at) + c + line[self.at + 1:]
                    self.at += 1

    def type(self, keys, seconds=0.3):
        os.write(self.master, keys.encode())
        self.read(seconds)

    def until(self, text, seconds=8):
        end = time.monotonic() + seconds
        while not any(text in line for line in self.lines):
            assert time.monotonic() < end, "never saw %r in %r" % (text, self.lines)
            self.read(0.05)

    def bottom(self, line, at=None):
        assert self.lines[-1] == line and self.at == (len(line) if at is None else at), "%r at %d, not %r" % (self.lines[-1], self.at, line)

    def ends(self, code=0):
        end = time.monotonic() + 10
        while self.server.poll() is None and time.monotonic() < end:
            self.read(0.05)
        self.read(0.2)
        assert self.server.returncode == code, "ended with %r" % self.server.returncode
        assert termios.tcgetattr(self.slave) == self.before, "the terminal isn't as it was"
        assert self.lines[-1] == "" and "the world is saved" in self.lines[-2], self.lines[-3:]


def main(binary):
    with tempfile.TemporaryDirectory(prefix="bloodcraft-") as home:
        t = Terminal(binary, home)
        t.until("offline mode")
        t.read(0.3)
        t.bottom("> ")
        t.type("say half a li")
        t.bottom("> say half a li")
        # Something is logged meanwhile.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ping
        ping.HOST, ping.PORT = "127.0.0.1", 25690
        with ping.connect() as s:
            ping.play(s, ping.configure(s, "Ann", "1.21"), 0)
            t.until("Ann joined the game")
            t.bottom("> say half a li")
            t.type("ne\x1b[D\x1b[D\x1b[D")
            t.bottom("> say half a line", 14)
            t.until("Ann joined the game")
        t.until("Ann left the game")
        t.bottom("> say half a line", 14)
        print("ok: what is logged goes above the line that is being typed")
        t.type("\r")
        t.until("[Not Secure] [Server] half a line")
        assert "> say half a line" in t.lines
        t.bottom("> ")
        t.type("\x1b[A")
        t.bottom("> say half a line")
        t.type("\x15nonsense\r")
        t.until("nonsense<--[HERE]")
        # Some terminals send both characters for Enter.
        before = len(t.lines)
        t.type("say once\r\n")
        t.until("[Server] once")
        t.type("\r")
        t.read(0.3)
        assert not any("<--[HERE]" in l for l in t.lines[before:]), t.lines[before:]
        t.type("gamem\t\t")
        t.bottom("> gamemode")
        t.type("\x15gamemode c\t")
        t.bottom("> gamemode creative")
        t.type("\x15gamemode \t")
        t.bottom("> gamemode ")
        assert "adventure  creative  spectator  survival" in t.lines, t.lines[-4:]
        t.type("\x15say " + "x" * 100 + "end")
        t.bottom("> " + "x" * 54 + "end")
        t.size(30)
        t.read(0.3)
        t.bottom("> " + "x" * 24 + "end")
        print("ok: it can be changed, finished, brought back, and longer than the terminal is wide")
        t.type("\x15stop\r")
        t.ends()
        for how in "\x03", None:
            t = Terminal(binary, home)
            t.until("offline mode")
            t.read(0.3)
            t.type("half")
            os.write(t.master, how.encode()) if how else t.server.send_signal(signal.SIGTERM)
            t.ends()
        print("ok: stopping leaves the terminal as it was, also with Ctrl+C")
        # In the background, touching the terminal would stop it.
        done = subprocess.run(["script", "-qec", "bash -ic '%s --home %s --online no --radius 2 --port 25690 & sleep 1.5; jobs; kill %%1; wait'" % (binary, home), "/dev/null"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30).stdout
        assert "Running" in done and "Stopped" not in done and "the world is saved" in done and "\x1b[K" not in done.split("listening")[1].split("offline")[0], done
        print("ok: it runs in the background of a terminal")
        done = subprocess.run([binary, "--home", home, "--online", "no", "--radius", "2", "--port", "25690"], input="say hi\nstop\n", capture_output=True, text=True, timeout=30)
        assert "[Server] hi" in done.stdout and "\x1b" not in done.stdout + done.stderr and "> " not in done.stdout, done
        print("ok: programs read and write it as before\nall fine")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
