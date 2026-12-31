# Bloodcraft

A Minecraft Java 1.21 / 1.21.1 server in [Blood](https://github.com/anomalyco/blood), built to use
every core and very little memory.

**Status:** players can join with their Minecraft account, over an encrypted connection, and walk around an endless generated world, which ticks 20
times a second and checks movement by vanilla's rules. In creative mode they can fly, and break and place
742 kinds of block, among them slabs, stairs, fences, flowers, torches, rails and signs they can write on. Doors, levers, buttons and cake work, and beds do except for sleeping. Water flows, sand falls, grass spreads, and light is what vanilla's would be. They see each other move, swing, sneak and hold things. Worlds and players are saved in vanilla's
format, which a real vanilla server can open.
Movement, building, flowing, falling, light and what players see of each other match a real vanilla server in side-by-side tests, but no real
Minecraft client has tried this server yet.

## Run it

Needs Linux x86-64 or arm64 (on Windows, use WSL2), Clang 16+ and Blood 0.0.27. Checking accounts
also needs OpenSSL 3, which nearly every Linux system has:

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/v0.0.27/tools/install/install.sh
sh install.sh --version 0.0.27
export PATH="$HOME/.blood/bin:$PATH"
```

```sh
blood run
blood run -- --port 25565 --radius 10 --view 10 --net-threads 2 --workers 4 --seed 1337 --world world --mode creative
```

`--radius` is how many chunks around spawn are made at startup and stay loaded. `--view` is the
furthest anyone can see. `--mode` is `creative` or `adventure`, where players can only look, and use doors and the like. `--max-players` is how
many can play at once, 100 unless you say otherwise. `--random-ticks` is how fast grass spreads and withers: 3 as in vanilla, or 0 for
not at all. `--online` is `yes` or `no`. With `no`, nobody checks who players are, and anyone can join under any name. `--world` is the folder to save in, and `--seed` is for a new
world only. Stop the server with Ctrl+C, and it saves everything first. It won't open a world that vanilla has used.

Then add `localhost` as a server in Minecraft 1.21 or 1.21.1.

```sh
blood test                             # unit tests
python3 tools/ping.py 127.0.0.1 25565  # attacks a running server from outside. Start it with --online no
```

`tools/compare.py` plays the same game here and on a real vanilla server and compares every answer.
[docs/ticking.md](docs/ticking.md) says how to set that up. `tools/online.py` checks logging in with an account,
with a stand-in for Mojang. `tools/saving.py` checks that worlds survive restarts, and
that vanilla can open them.

## Design

| File | Does |
|---|---|
| `src/wire.blood` | VarInts, frames, compression and strings, all bounds-checked |
| `src/session.blood` | What to do with each packet. No sockets, so it is easy to test |
| `src/crypt.blood`, `src/openssl.c` | Encryption, by way of OpenSSL |
| `src/mojang.blood` | Asks Mojang whether players are who they say |
| `src/play.blood` | A player's connection to the world: spawning, following them with chunks, Keep Alive |
| `src/tick.blood` | The game loop, 20 times a second |
| `src/mover.blood` | How players may move, by vanilla's rules |
| `src/body.blood` | How a player looks to others |
| `src/roster.blood` | The list of players, and who came and went |
| `src/view.blood` | Which chunks a client has |
| `src/build.blood` | Breaking and placing blocks |
| `src/react.blood` | How blocks react to each other, and what they do by themselves |
| `src/water.blood` | How water flows |
| `src/falling.blood` | Sand and gravel while they fall |
| `src/later.blood` | What is to happen to blocks later |
| `src/item.blood` | Which block each item places |
| `src/physics.blood` | Collisions with blocks |
| `src/facts.blood` | What every one of vanilla's block states is like |
| `src/block.blood` | Short questions about blocks |
| `src/fit.blood` | How stairs, fences and walls fit together |
| `src/land.blood` | All loaded blocks, split into areas that can't affect each other |
| `src/mail.blood` | The messages threads send each other |
| `src/work.blood` | Worker threads that load, encode and compress chunks |
| `src/registry.blood` | The registry names and tags a client needs before it can enter the world |
| `src/net.blood` | Sockets. Each thread has its own listener, poller and connections |
| `src/chunk.blood` | Compact block storage |
| `src/light.blood` | How bright it is, worked out 64 blocks at a time and never stored |
| `src/encode.blood` | Turns a chunk into the packet that shows it to a client |
| `src/terrain.blood` | Terrain and caves from a seed |
| `src/world.blood` | Which chunks are wanted, and loading them |
| `src/store.blood` | When and where to save. One thread does all the writing |
| `src/region.blood` | Files with many chunks in them |
| `src/save.blood` | What the files say about chunks, players and the world |
| `src/nbt.blood` | NBT, the format they say it in |
| `src/names.blood` | The names of blocks and items |

**Threads.** Network threads share no connections, so they never wait for each other. The kernel
spreads new players between them. Worker threads load chunks, light them and pack them. Chunk
generation depends only on the seed and position, so it runs on every CPU.

**Game logic** must behave exactly like vanilla however many threads there are. Parts of the world too far
apart to affect each other are ticked at the same time, each by one thread that owns its blocks. How this
works is in [docs/ticking.md](docs/ticking.md).

**Memory.** A 16x16x16 section with one kind of block uses no heap memory. Others use a palette
and 1 to 16 bits per block. Light takes none at all ([docs/light.md](docs/light.md)). A connection owns no buffers unless it is mid-packet.
A chunk is saved and unloaded when nobody can see it. How saving works is in [docs/saving.md](docs/saving.md). Which blocks can be placed, and how, is in
[docs/building.md](docs/building.md). What players see of each other is in [docs/players.md](docs/players.md), and how
accounts are checked in [docs/online.md](docs/online.md).

## Not built yet

How joining works, and what is left of it, is in [docs/joining.md](docs/joining.md).

Redstone, dropped items, chat and mobs.
