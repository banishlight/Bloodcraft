# Bloodcraft

A Minecraft Java 1.21 / 1.21.1 server in [Blood](https://github.com/anomalyco/blood), built to use
every core and very little memory.

**Status:** it shows up in the multiplayer server list and answers pings. It generates a world in
memory, but can't send it yet: players log in (offline mode), then get a message saying so.

## Run it

Needs Linux x86-64 or arm64 (on Windows, use WSL2), Clang 16+ and Blood 0.0.27:

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/v0.0.27/tools/install/install.sh
sh install.sh --version 0.0.27
export PATH="$HOME/.blood/bin:$PATH"
```

```sh
blood run
blood run -- --port 25565 --radius 10 --net-threads 2 --seed 1337
```

Then add `localhost` as a server in Minecraft 1.21 or 1.21.1.

```sh
blood test                             # unit tests
python3 tools/ping.py 127.0.0.1 25565  # attacks a running server from outside
```

## Design

| File | Does |
|---|---|
| `src/wire.blood` | VarInts, frames and strings, all bounds-checked |
| `src/session.blood` | What to do with each packet. No sockets, so it is easy to test |
| `src/registry.blood` | The registry names and tags a client needs before it can enter the world |
| `src/net.blood` | Sockets. Each thread has its own listener, poller and connections |
| `src/chunk.blood` | Compact block storage |
| `src/encode.blood` | Turns a chunk into the packet that shows it to a client |
| `src/terrain.blood` | Terrain and caves from a seed |
| `src/world.blood` | All loaded chunks, split over 64 locks |

**Threads.** Network threads share no mutable state, so they never wait for each other. The kernel
spreads new players between them. Chunk generation depends only on the seed and position, so it
runs on every CPU. The world is split into 64 separately locked parts.

**Memory.** A 16x16x16 section with one kind of block uses no heap memory. Others use a palette
and 1 to 16 bits per block. A connection owns no buffers unless it is mid-packet.

## Not built yet

The plan for the first item, which is under way, is in [docs/joining.md](docs/joining.md).

1. Joining: login, configuration and the chunk encoder are done, sending the world is next
2. Movement, a 20-per-second tick, and loading chunks around players
3. Breaking and placing blocks, and seeing other players
4. Light, compression, encryption (online mode) and saving
