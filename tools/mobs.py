#!/usr/bin/env python3
"""Plays the same random scenes with mobs and players here and in vanilla's own code, and compares where everyone is after every tick, to the last bit.

usage: python3 tools/mobs.py REHEARSE VANILLA_JAR LIBRARIES [--seed N] [--scenes N] [--ticks N] [--folder DIR] [--only WORD] [--scene N] [--patience SECONDS]

REHEARSE is `blood build bloodcraft.rehearsal.main -o rehearse`. VANILLA_JAR is vanilla's server with Mojang's names put back, and LIBRARIES the folder with what it
needs: docs/ticking.md says how to get both. tools/Mobs.java is compiled into FOLDER and runs there, in a world of its own.

A scene is lines like these, in a file that both read:

    scene N / end                       begins and ends one
    time T, difficulty D, rule NAME VALUE
    block X Y Z STATE, fill X0 Y0 Z0 X1 Y1 Z1 STATE     before anyone comes
    player ID X Y Z YAW PITCH MODE
    mob ID KIND X Y Z YAW SEED AGE [SEED of what it is born with]
    hold ID ITEM, wear ID SLOT ITEM, move ID X Y Z YAW PITCH GROUND, attack ID MOB, use ID MOB
    love ID TICKS, fire ID TICKS, push ID X Y Z
    set X Y Z STATE                     a block changes
    power X Y Z STATE                   the same, and those next to it notice
    tnt X Y Z FUSE
    look X Y Z                          says what is around a place, and how mobs see it. For finding out why something differs
    run TICKS
"""
import argparse, collections, os, pathlib, random, shutil, subprocess, sys, threading

FLOOR = 199
AIR, WATER = 0, 80
GROUND = {"grass": 9, "stone": 1, "planks": 15, "sand": 112}
# What may stand on the floor or be part of it.
ON = {
    "stone": 1, "slab": 11225, "upper slab": 11223, "stairs": 2945, "stairs south": 2905, "fence": 5848, "wall": 7922, "gate": 7004, "open gate": 7002, "trapdoor": 5976, "open trapdoor": 5972,
    "leaves": 238, "snow": 5772, "snow 4": 5775, "powder snow": 22318, "cactus": 5782, "berries": 18578, "cobweb": 2004, "honey": 19445, "slime": 10364, "short grass": 2005, "dandelion": 2075,
    "pane": 6810, "carpet": 10728, "bed": 1915, "rail": 4663, "chest": 2955, "lamp": 5863, "azalea": 24824, "amethyst": 21031, "hay": 10726, "moss": 24826, "bars": 6772,
}
IN = {"soul sand": 5850, "magma": 12543, "ice": 5780, "blue ice": 12941, "path": 12513, "honey": 19445, "slime": 10364, "powder snow": 22318, "air": 0, "upper slab": 11223, "amethyst": 21031, "hay": 10726}
LADDER, DOOR = 4655, ((4601, 4593), (4599, 4591))
WEAPONS = ("none", "stone", "diamond_sword", "wooden_axe", "stone_shovel", "wheat", "wheat", "bucket")


class Scene:
    def __init__(self, seed, number, ticks, only):
        self.r, self.lines, self.number = random.Random("%d %d" % (seed, number)), ["scene %d" % number], number
        self.ticks, self.only, self.next = ticks, only, 10

    def say(self, *words):
        self.lines.append(" ".join("%s" % w for w in words))

    def spot(self, far=10):
        return self.r.randint(-far, far), self.r.randint(-far, far)

    def build(self):
        r = self.r
        self.say("time", r.choice((1000, 6000, 6000, 14000, 18000)))
        self.say("difficulty", r.choice((1, 2, 3)))
        many = r.choice((0, 1, 1, 1, 2, 3))
        # Whether players are hurt where it is crowded is up to chance, which is our own for them.
        self.say("rule", "maxEntityCramming", r.choice((24, 24, 0, 0) if many else (24, 24, 2, 4)))
        self.say("rule", "freezeDamage", "false")  # Our players don't freeze yet. Mobs do, whatever this says.
        self.say("rule", "mobGriefing", "false")
        self.say("fill", -14, FLOOR - 4, -14, 14, FLOOR - 1, 14, 1)
        self.say("fill", -14, FLOOR, -14, 14, FLOOR, 14, r.choice(list(GROUND.values())))
        self.many = many
        kind = self.only or r.choice(("plain", "bits", "bits", "bits", "maze", "pools", "pools", "hills", "holes", "stream", "pistons", "blasts"))
        self.kind, self.levers = kind, []
        for x0, z0, x1, z1 in ((-15, -15, 15, -15), (-15, 15, 15, 15), (-15, -14, -15, 14), (15, -14, 15, 14)): self.say("fill", x0, FLOOR - 4, z0, x1, FLOOR + 12, z1, 1)
        if kind in ("bits", "maze", "pools", "hills", "holes"):
            some = r.sample(list(ON.values()), r.randint(1, 5))
            for _ in range({"maze": 130, "bits": 50}.get(kind, 15)):
                x, z = self.spot(13)
                self.say("block", x, FLOOR + 1, z, r.choice(some))
                if r.random() < 0.2: self.say("block", x, FLOOR + 2, z, r.choice(some))
            into = r.sample(list(IN.values()), 2)
            for _ in range(25 if kind != "plain" else 0):
                x, z = self.spot(13)
                self.say("block", x, FLOOR, z, r.choice(into))
        if kind == "pools":
            for _ in range(r.randint(1, 4)):
                (x, z), wide, long, deep = self.spot(9), r.randint(0, 5), r.randint(0, 5), r.randint(0, 2)
                self.say("fill", x - 1, FLOOR - 3, z - 1, x + wide + 1, FLOOR, z + long + 1, 1)
                self.say("fill", x, FLOOR - deep, z, x + wide, FLOOR, z + long, WATER)
                if deep == 2 and r.random() < 0.4:
                    base, drag = r.choice(((5850, 12961), (12543, 12960)))
                    self.say("block", x, FLOOR - 3, z, base)
                    self.say("fill", x, FLOOR - 2, z, x, FLOOR, z, drag)
        if kind == "hills":
            for _ in range(r.randint(3, 12)):
                (x, z), wide, long = self.spot(11), r.randint(0, 6), r.randint(0, 6)
                self.say("fill", x, FLOOR + 1, z, min(x + wide, 14), FLOOR + r.choice((1, 1, 1, 2, 3)), min(z + long, 14), r.choice((1, 9, 11225)))
        if kind == "holes":
            for _ in range(r.randint(2, 8)):
                (x, z), wide, long = self.spot(11), r.randint(0, 4), r.randint(0, 4)
                self.say("fill", x, FLOOR - r.randint(0, 5), z, min(x + wide, 14), FLOOR, min(z + long, 14), AIR)
        if kind == "stream":
            # Water that runs along a channel, and stays as it is.
            for z in r.sample(range(-12, 12, 3), 3):
                self.say("fill", -9, FLOOR, z - 1, 9, FLOOR + 1, z + 1, 1)
                self.say("fill", -8, FLOOR + 1, z - 1, 8, FLOOR + 1, z + 1, 1 if r.random() < 0.3 else AIR)
                for n in range(8): self.say("block", n - 4, FLOOR, z, WATER + n)
                self.say("block", 4, FLOOR, z, 1)
        if kind == "pistons":
            # All that may be moved somewhere counts as changed, so that it is cleared away after.
            self.say("fill", -14, FLOOR + 1, -14, 14, FLOOR + 5, 14, AIR)
            for x0, z0, x1, z1 in ((-19, -19, 19, -16), (-19, 16, 19, 19), (-19, -15, -16, 15), (16, -15, 19, 15)): self.say("fill", x0, FLOOR - 1, z0, x1, FLOOR + 5, z1, AIR)
            for _ in range(r.randint(5, 25)):
                (x, z), way, sticky = self.spot(11), r.choice((0, 1, 2, 3, 4, 4)), r.random() < 0.6
                dx, dz = ((0, -1), (1, 0), (0, 1), (-1, 0), (0, 0))[way]
                y = FLOOR if way == 4 else FLOOR + r.choice((1, 1, 1, 2))
                self.say("block", x, y, z, (1998 if sticky else 2017) + way)
                for n in range(r.choice((0, 1, 1, 2))):
                    self.say("block", x + dx * (n + 1), y + (n + 1 if way == 4 else 0), z + dz * (n + 1), r.choice((1, 10364, 19445, 11225, 5848)))
                self.levers.append((x - dx, y - (way == 4), z - dz))
            return
        if kind == "blasts":
            self.say("fill", -14, FLOOR, -14, 14, FLOOR, 14, 2354)
            for _ in range(r.randint(0, 12)):
                x, z = self.spot(12)
                self.say("fill", x, FLOOR + 1, z, x, FLOOR + r.randint(1, 3), z, 2354)
            return
        for _ in range(r.randint(0, 3)):
            x, z = self.spot(12)
            self.say("fill", x, FLOOR + 1, z + 1, x, FLOOR + 4, z + 1, 1)
            self.say("fill", x, FLOOR + 1, z, x, FLOOR + 4, z, LADDER)
        for _ in range(r.randint(0, 3)):
            (x, z), door = self.spot(12), r.choice(DOOR)
            self.say("block", x, FLOOR + 1, z, door[0])
            self.say("block", x, FLOOR + 2, z, door[1])

    def mob(self, x, z, kind="cow"):
        r = self.r
        high = FLOOR + 1 + r.choice((0, 0, 0, 0, 1, 3, 8, 20))
        age = r.choice((0, 0, 0, 0, 100, 6000, -1, -60, -5000, -24000))
        if age >= 0: self.grown.append(self.next)
        self.say("mob", self.next, kind, x + r.choice((0.5, round(r.random(), 3))), high, z + r.choice((0.5, round(r.random(), 3))), round(r.uniform(0, 360), 2), r.getrandbits(30), age, r.choice(("-", r.getrandbits(30))))
        self.mobs.append(self.next)
        self.next += r.choice((1, 1, 2))

    def play(self):
        r = self.r
        self.build()
        self.mobs, self.grown, players = [], [], {}
        for n in range(self.many):
            x, z = self.spot()
            at = [x + 0.5, FLOOR + 1.0, z + 0.5]
            self.say("player", 1000 + n, *at, r.uniform(-180, 180), r.uniform(-90, 90), r.choice((0, 0, 1, 3)))
            players[1000 + n] = at
        close = r.random() < 0.3
        for _ in range(r.choice((1, 2, 3, 5, 8, 20))): self.mob(*self.spot(1 if close else 11))
        if r.random() < 0.5:
            for m in self.grown:
                if r.random() < 0.7: self.say("love", m, r.choice((600, 300, 40)))
        self.say("run", 1)  # How far players reach is only right after their first tick.
        left = self.ticks - 1
        while left > 0:
            for _ in range(r.randint(0, 3)):
                what, who, m = r.random(), r.choice(list(players)) if players else None, r.choice(self.mobs)
                if self.levers and r.random() < 0.7: self.say("power", *r.choice(self.levers), r.choice((9223, 9223, 0)))
                elif self.kind == "blasts" and r.random() < 0.15: self.say("tnt", r.uniform(-9, 9), FLOOR + 1 + r.choice((0, 0, 3)), r.uniform(-9, 9), r.choice((1, 20, 80)))
                elif what < 0.1: self.say("push", m, r.uniform(-1, 1), r.uniform(-0.2, 1), r.uniform(-1, 1))
                elif what < 0.14: self.say("fire", m, r.choice((5, 50, 200)))
                elif what < 0.2:
                    x, z = self.spot()
                    self.say("set", x, FLOOR + r.choice((0, 1, 1, 2)), z, r.choice((0, 2354) if self.kind == "blasts" else (0, 0, 1, 5848, 11225)))
                elif who is None: continue
                elif what < 0.3: self.say("hold", who, r.choice(WEAPONS))
                elif what < 0.45: self.say("attack", who, m)
                elif what < 0.6: self.say("use", who, m)
                else:
                    for _ in range(r.randint(1, 20)):
                        at = players[who]
                        at[0], at[2] = at[0] + r.uniform(-0.25, 0.25), at[2] + r.uniform(-0.25, 0.25)
                        self.say("move", who, *at, r.uniform(-180, 180), r.uniform(-90, 90), 1)
                        self.say("run", 1)
                        left -= 1
            n = r.choice((1, 5, 20, 60))
            self.say("run", n)
            left -= n
        self.say("end")
        return self.lines


def read(text):
    scenes, now = collections.OrderedDict(), None
    for line in text.splitlines():
        w = line.split()
        if not w or w[0] in ("end", "#"): continue
        if w[0] == "scene": now = scenes.setdefault(int(w[1]), {}); continue
        # Our players' speed isn't vanilla's: see docs/ticking.md. Neither are their places when they are shoved around, so those come from the scene alone.
        keep = ("hp",) if w[2] == "p" else None
        if w[2] == "p" and w[-1] == "gone": continue
        now[int(w[0]), int(w[1])] = {k: v for k, v in (x.partition("=")[::2] for x in w[3:]) if keep is None or k in keep}
    return scenes


def plain(k, v):
    import struct
    if k not in ("at", "v", "turn", "hp"): return v
    wide = k in ("at", "v")
    return ",".join("%r" % struct.unpack(">d" if wide else ">f", bytes.fromhex(x.zfill(16 if wide else 8))) for x in v.split(","))


def main():
    args = argparse.ArgumentParser()
    for name in ("rehearse", "jar", "libraries"): args.add_argument(name)
    for name, usual in (("seed", 1), ("scenes", 40), ("ticks", 400), ("patience", 300)): args.add_argument("--" + name, type=int, default=usual)
    args.add_argument("--folder", default="mobs")
    args.add_argument("--only"); args.add_argument("--scene", type=int); args.add_argument("--show", type=int, default=3)
    a = args.parse_args()
    folder = pathlib.Path(a.folder).resolve()
    (folder / "run").mkdir(parents=True, exist_ok=True)
    source = pathlib.Path(__file__).resolve().parent / "Mobs.java"
    jars = ":".join([os.path.abspath(a.jar)] + [str(p) for p in pathlib.Path(a.libraries).resolve().rglob("*.jar")])
    if not (folder / "Mobs.class").exists() or (folder / "Mobs.class").stat().st_mtime < source.stat().st_mtime:
        subprocess.run(["javac", "--release", "21", "-proc:none", "-nowarn", "-cp", jars, "-d", str(folder), str(source)], check=True, stderr=subprocess.DEVNULL)
    shutil.rmtree(folder / "run/world", ignore_errors=True)  # Vanilla saves it now and then, with whatever a scene left there.
    (folder / "run/eula.txt").write_text("eula=true\n")
    (folder / "run/server.properties").write_text('server-port=0\ndifficulty=normal\nview-distance=4\nmax-tick-time=-1\nspawn-protection=0\nonline-mode=false\nlevel-type=minecraft\\:flat\ngenerator-settings={"layers"\\:[],"biome"\\:"minecraft\\:plains"}\n')
    numbers = [a.scene] if a.scene is not None else range(a.scenes)
    scenes = {n: Scene(a.seed, n, a.ticks, a.only).play() for n in numbers}
    file = folder / ("scenes%d.txt" % a.seed)
    file.write_text("\n".join("\n".join(s) for s in scenes.values()) + "\n")
    found = {}
    def run(name, command, where):
        # It is killed if it takes too long, or it would stay behind when this is stopped.
        try: found[name] = subprocess.run(command, cwd=where, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, timeout=a.patience)
        except subprocess.TimeoutExpired: print("%s took too long" % name)
    both = [threading.Thread(target=run, args=("vanilla", ["java", "--add-opens", "java.base/java.lang=ALL-UNNAMED", "-Xmx2G", "-cp", jars + ":" + str(folder), "Mobs", str(file), "v"], folder / "run")),
            threading.Thread(target=run, args=("ours", [os.path.abspath(a.rehearse), str(file)], folder))]
    for t in both: t.start()
    for t in both: t.join()
    for name, f in found.items():
        if f.returncode: print("%s stopped with %d" % (name, f.returncode))
    if len(found) < 2: sys.exit(1)
    theirs, ours = read(found["vanilla"].stdout), read(found["ours"].stdout)
    different = ticks = 0
    for n in numbers:
        v, o = theirs.get(n, {}), ours.get(n, {})
        ticks += len(v)
        skip = {"goals", "path", "foe"}
        wrong = sorted(k for k in set(v) | set(o) if {x: y for x, y in v.get(k, {"none": 1}).items() if x not in skip} != {x: y for x, y in o.get(k, {"none": 1}).items() if x not in skip})
        if not wrong and v: continue
        different += 1
        if different > a.show: continue
        if not v: print("scene %d: nothing from vanilla" % n); continue
        t, who = wrong[0]
        print("scene %d, tick %d, number %d:" % (n, t, who))
        for when in (t - 1, t):
            for name, side in (("vanilla", v), ("ours", o)):
                s = side.get((when, who))
                print("  %d %-7s %s" % (when, name, " ".join("%s=%s" % (k, plain(k, x)) for k, x in s.items()) if s is not None else "isn't there"))
    print("%d scenes, %d lines each side, %d different" % (len(numbers), ticks, different))
    sys.exit(1 if different or found["vanilla"].returncode or found["ours"].returncode else 0)


if __name__ == "__main__": main()
