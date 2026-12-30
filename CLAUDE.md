# Bloodcraft

@AGENTS.md

A Minecraft Java 1.21 / 1.21.1 server (protocol 767) written in Blood.

**The rule above every goal: game logic behaves exactly like vanilla**, quirks included. Redstone,
mob AI and every other interaction must give the same result. If something can't be made parallel
without changing what players see, it stays on one thread. See "Game logic" below.

The two goals, in order:

1. **Use every core.** Avoid shared mutable state first, split locks second, share one lock last.
2. **Use very little memory.** Measure before and after any change to stored data.

Status: clients join in offline mode and walk around an endless world, with chunks loaded and unloaded
around them. The world ticks 20 times a second, and movement is checked by vanilla's rules. Players are in
adventure mode because edits aren't handled. **No real client has tried it yet, only `tools/ping.py`.**
**Read `docs/ticking.md` before touching game logic, and `docs/joining.md` before touching joining.**

## Commands

```sh
blood check                            # types and ownership, under a second
blood test                             # unit tests
blood run -- --port 25565 --radius 10
blood build bloodcraft.main -o ./bloodcraft   # optimized; use this one for measurements
python3 tools/ping.py 127.0.0.1 25565  # attacks a running server from outside
python3 tools/compare.py ...           # same players here and on real vanilla; see docs/ticking.md
```

A change is done when `blood check` and `blood test` pass, and `tools/ping.py` passes against a
running server if networking or packets changed. If game logic changed, `tools/compare.py` must find no
difference from vanilla that happens twice.

## Blood is new

Blood was released in December 2026, changes often, and is probably missing from your training.
Don't write it from memory of Rust or Swift.

- A test that takes a `std.Tape` runs in the interpreter, about 100 times slower. Give tests that touch
  whole chunks a plain `(seed: u64)` instead.

- `blood guide language`, `ownership`, `effects`, `concurrency`, `bytes` and `traps` are short. Read
  the relevant one first.
- `blood map --sig std.sync.Channel` shows real signatures. `blood pkg search WORD` finds packages.
- `let` is mutable. There is no `as`, no imports, no `dyn` and no mutable globals.
- Closures that capture can't be stored. A job queue is a `Channel` of enum values, not of functions.
- The compiler is pinned to 0.0.27 in `package.blood`. Upgrade it on purpose, in its own commit.

## Architecture

| File | Does |
|---|---|
| `src/wire.blood` | VarInts, frames, compression, strings. Pure functions |
| `src/session.blood` | What to do with each packet. No sockets, no clock |
| `src/play.blood` | What a network thread knows about a player: join packets, which chunks they have, Keep Alive. No sockets, no clock |
| `src/tick.blood` | The game loop. Handles what players did, and runs areas at the same time |
| `src/mover.blood` | A player's body, and vanilla's rules for moving it |
| `src/physics.blood` | Collisions with blocks, step for step like vanilla |
| `src/block.blood` | Facts about block states: solid, water, air |
| `src/land.blood` | The loaded blocks, split into areas. Only the tick has it |
| `src/mail.blood` | Every message between network threads, workers and the tick |
| `src/work.blood` | Workers: load, encode and compress a chunk, then wake the network thread that asked |
| `src/registry.blood` | Registry names and tags sent during configuration. Order matters |
| `src/net.blood` | One independent event loop per network thread |
| `src/chunk.blood` | Palette-packed 16x16x16 sections |
| `src/encode.blood` | Chunk Data packets. Pure, and the same bytes for every player |
| `src/terrain.blood` | Terrain from seed and position only |
| `src/world.blood` | Who is watching which chunk, and loading them, over 64 locked shards |
| `src/main.blood` | Options and startup |

Rules worth keeping:

- **Never trust a length from the client.** Check it against the bytes that arrived and a sane limit
  before allocating. Bad input drops that one connection and never traps.
- **Network threads share nothing mutable.** To reach a connection on another thread, send that
  thread a message. Don't lock its connection.
- **Never block a network thread** on generation, disk or a contended lock.
- **Never hold a shard lock while generating, encoding, compressing or sending.** Network threads take
  these locks too, so they must stay short.
- **Loaded blocks belong to the tick.** Anyone else asks it for a copy with `Act.Look`. Never put a lock
  around blocks: threads queueing for them made splitting slower than not splitting.
- **Pick the right packet format.** `push_plain_packet` before Set Compression is sent, `push_packet`
  after. `Phase.compressed` in `session.blood` decides it for incoming packets.
- **Every `World.watch` needs one `World.unwatch`.** Once its last watcher goes, a chunk is unloaded at the
  next `World.turn`.
- **Every job gets exactly one `Done`**, even if the chunk isn't wanted any more. Players count them.
- **Bound what waits for a slow client.** A player waits for at most one batch of 32 chunks, sent or
  being made.
- **Idle connections own no buffers.** Free `rx` and `tx` when they empty.
- **Terrain stays a pure function** of seed and position, so any thread can make any chunk.
- Keep packet logic out of `net.blood`, so it can be tested without a network.

## Game logic

The loop and movement are built this way, and the rest should follow. Check how vanilla does each thing in
its own code before copying it (`docs/ticking.md` says how), since the order of events is part of the
behaviour. List every difference we know of there too.

- **One tick for the whole world.** Every part finishes a tick before any part starts the next.
- **Split by place, not by system.** Loaded chunks that touch form an area. Areas can't affect each
  other within a tick, so they run at the same time. Inside an area, everything runs on one thread in
  vanilla's order.
- **Only the tick changes the world.** Network threads and workers queue what players did in
  `Office.events`. Chunks only come and go between ticks.
- **Work ahead, then check.** Slow work that only reads, such as path finding, may run early on another
  thread if we record which blocks it read. If any changed before its turn, throw it away and redo it.
- **Anything that crosses areas needs its own answer**: portals, teleports, mob caps, commands.
- **Randomness:** vanilla's world random isn't seeded from the world, so the odds must match but the
  exact rolls needn't. Give each area its own source.
- **Prove it.** `tick_tests.blood` plays the same game on 1 thread and on many and compares everything
  after each tick. Add each new feature to it, and run it with `--release --seeds 200` and with `--tsan`.
  `tools/compare.py` compares with a real vanilla server. Add each new feature there too: reading the code
  carefully still missed something that every player ran into.

## Baseline

Measured on 2 CPUs with the optimized build. Don't regress these without saying so.

| Measure | Value |
|---|---|
| Memory, 441 chunks | 4.6 MB for the whole process |
| Memory, 4,225 chunks | 21 MB for the whole process |
| Block storage | about 4 KB per chunk |
| 900 idle connections | 120 KB (28 CPUs, 2 network threads) |
| Generate 441 chunks | 120 ms on 1 CPU, 60 to 75 ms on 2 |
| Encode a chunk | 63 µs, one thread of the 28-CPU machine |
| Chunk packet | 64 KB, of which 53 KB is light. About 900 bytes compressed |
| A full join, 441 chunks | 397 KB sent, 70 ms from start to finish |
| 100 players standing still | 13 MB for the whole process, 7 workers |
| 8 players flying apart, about 3,500 chunks | 38 MB for the whole process, and level |
| Ticking an empty server | 0.1% of one CPU |
| 1,000 players moving | 1.2 ms for their packets and 1.1 ms for the tick, on one thread. 0.8 and 0.6 ms on 28 CPUs |
| One player after walking 900 chunks | 14 MB for the whole process, and level |
| Each extra worker | about 0.75 MB once it has worked |

CPU time is misleading on machines that slow down idle cores: the same work spread over more threads
can show three times the CPU time. Compare time from start to finish as well.

## Known limits

- `src/net.blood` needs `SO_REUSEPORT`, which Blood refuses on Windows. Use WSL2 there.
- The listener is IPv4 only.
- Nothing tracks who is online: the list always shows 0 players, `max_players` isn't enforced, and
  the same name can join twice.
- Chunks are encoded and compressed again for every player. Keeping the finished packet, about 900
  bytes, would avoid it, but it must be dropped when the chunk changes.
- A cheating client can still fly, as long as it sinks slightly, at up to 10 blocks a tick. Vanilla allows
  this too. That can cost up to about 260 new chunks a second, a quarter of one worker's time.
- Every known difference from vanilla's movement is listed in `docs/ticking.md`.
- A chunk copied for a new watcher can be older than a block change sent to them. When edits exist, hold
  changes back until the chunk itself has been sent.
- Unloading a chunk forgets its edits. Nothing edits chunks yet, but saving has to come first.
- Memory freed by workers goes back to the allocator, not the system, so usage stays near its peak.
- **Terrain isn't vanilla's**, so a seed gives a different world. Matching it is wanted, but later: the
  owner decided on 2026-12-30 that it isn't critical now.
- `Section.compact` exists but nothing calls it, so edits can leave unused palette entries.
- Every chunk is sent with full sky light, so caves are bright.
- No light is stored yet. Full light arrays would cost up to 96 KB per chunk, far more than the
  blocks, so store uniform sections as a single value.

## Earlier project

McCPP (https://github.com/banishlight/McCPP) is the same owner's C++ server. Use it for facts:
packet layouts, IDs and what a real client accepts. Don't copy its structure, which is built on
singletons and `shared_ptr`. `docs/network-protocol.md` there is a full copy of the 1.21 protocol.
