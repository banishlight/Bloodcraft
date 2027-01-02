# Ticking

How the game loop works, and what vanilla 1.21 really does. Everything here was read from vanilla's own
code, not from memory, and movement is compared with a real vanilla server by `tools/compare.py`.

## A tick

`src/tick.blood` does this 20 times a second:

1. `World.turn`: chunks that workers finished join the world, and abandoned ones leave it. This never
   happens at any other time, so a chunk can't appear in the middle of a tick and join two areas.
2. Every 20th tick, Update Time to everyone.
3. Split players by area, and run each area's part. First comes what blocks do by themselves (`docs/blocks.md`). Then everyone
   hears of changed blocks and of each other (`docs/players.md`), what is in the air falls, and each player's body has its
   tick. Players go in the order they connected, even if someone else got in
   first. With everything else, such as digging, they go in the order they got in.
4. Send what players must be told.
5. Until the next tick is due, handle what players do as it arrives, in order. This is also what vanilla
   does, so an answer doesn't wait for the next tick. However much there is to do, the next tick starts
   on time.

If ticks fall behind they run back to back, and after two seconds some are skipped, as in vanilla.

## Areas and threads

The tick owns the loaded blocks (`src/land.blood`), and each area is handed to one thread at a time. No
block access takes a lock. A worker that needs a chunk that is already loaded asks the tick for a copy,
with `Act.Look`.

We tried locks first. With 16 areas on 28 CPUs, splitting made ticks up to 4.4 times slower, because
threads queued for the same locks. With ownership it can't happen.

Splitting starts at 64 players and events, below which waking threads costs more than it saves.

| 200 players in 16 areas, one tick | One thread | Split, 4 CPUs | Split, 28 CPUs |
|---|---|---|---|
| Movement only, as it is now | 0.23 ms | - | 0.18 ms |
| 30 times the work, like mobs might be | 3.1 ms | 0.9 ms | 0.6 ms |

## Movement

The client decides where it goes. `src/mover.blood` checks each packet the way vanilla does:

- NaN coordinates, or a look direction that isn't finite: disconnect. Infinite coordinates are only
  clamped, to 30,000,000 across and 20,000,000 up.
- Nothing counts until the last teleport is confirmed. It is sent again after 20 ticks.
- **Too fast:** more than 10 blocks from where the tick began. With `n` packets this tick it is the
  square root of `100 n`, but from the sixth on `n` counts as 1 again. The square of the server's own idea
  of their speed (below) is taken off first, so after a long fall slightly more is allowed.
- **Moved wrongly:** we try the same move with collisions, up or down first, then the longer of x and z.
  Ending more than a quarter block away across means going back, unless they were already stuck.
- **Inside something new:** ending in a block they weren't in before also means going back.
- **Creative mode** skips the "moved wrongly" and "floating" checks. While flying, sneaking doesn't make them
  shorter or hold them at edges, water doesn't slow them, and they lose 40% of their speed up or down each tick.
- **Floating:** more than 80 ticks with only air within about half a block below, without going down by
  at least 0.03125 in the last packet, disconnects them.

**Falling between packets.** Every tick, vanilla also moves the player by itself as if no key were pressed:
gravity, water, friction, and a jump if they had just left the ground. It then puts them back, but keeps
three things that later checks use: their speed, whether they are on the ground, and whether they just
landed. What they stand on, bump into, float in or hold on to changes that speed: ice, soul sand, honey, slime, bubbles, ladders and vines. The pose is chosen while they are still in the moved place. We first left this out as too small to
matter, but with it 15 of 40 random players stopped differing from vanilla. Sneaking depends on it most.

**Teleported into the air.** For one tick, vanilla goes by the block they stood on before, wherever that was. It may be in another area now, so
`Mover.teleport` looks it up between turns and keeps it as `behind`.

Quirks kept on purpose:

- A refusal repeats the look the client asked for, even looking further up than straight up. The server
  itself keeps it within 90 degrees.
- The check on height differences is always true, so a wrong height is never a reason to send someone
  back. Clipping up or down through a thin floor works, as it does in vanilla.
- Whether someone starts swimming depends on where their eyes were one tick ago.

## Not like vanilla yet

- Bamboo, pointed dripstone and some plants stand a bit off the middle, depending on where they are. We don't do that yet, nor do we
  have blocks whose shape depends on who touches them, such as powder snow and scaffolding.
- There is no world border, nobody bumps into anybody, and there is no lava.
- Keep Alives come every 10 seconds with 30 to answer. Vanilla uses 15 and 15.

## Comparing with a real vanilla server

`tools/compare.py` copies the blocks around our spawn into a vanilla world, then has the same random players
do the same things on both servers: walking, sneaking, swimming, hovering, cheating. Every answer must be
the same. Run it after any change to movement or ticks, and extend it with each new feature.

On 2026-12-30, 120 players took about 36,000 steps and got 8,800 answers with no difference that happened
twice. Hovering players were thrown out on exactly the same tick. The same day, flying in creative mode
gave the same result. Building is described in `docs/building.md`, flowing, falling and redstone in `docs/blocks.md`, light in `docs/light.md`, and players meeting in `docs/players.md`.

The owner accepted Mojang's EULA for running vanilla on this machine. To set it up, put these in
`server.properties` in an empty directory outside this repository, and `eula=true` in `eula.txt`:

```
server-ip=127.0.0.1
server-port=25601
online-mode=false
enforce-secure-profile=false
gamemode=adventure
difficulty=peaceful
spawn-protection=0
view-distance=6
max-players=300
level-type=minecraft\:flat
generator-settings={"layers"\:[{"block"\:"minecraft\:air","height"\:1}],"biome"\:"minecraft\:the_void"}
enable-rcon=true
rcon.port=25602
rcon.password=anything
```

Start it with Java 21 and `java -jar server.jar nogui`, start ours with `--online no`, then:

Games in which blocks change need `--rcon`, the port of ours, with the same password as vanilla's. They turn `doTileDrops` off on both, because what lies on the ground ends up somewhere else each time, and may press a plate.

```sh
python3 tools/compare.py 25565 25601 25602 anything --players 40 --steps 400            # ours in --mode adventure
python3 tools/compare.py 25565 25601 25602 anything --players 40 --steps 400 --game fly    # in creative mode
python3 tools/compare.py 25565 25601 25602 anything --players 32 --steps 300 --game build --rcon 25566  # in creative mode
python3 tools/compare.py 25565 25601 25602 anything --players 15 --steps 20 --game meet    # in creative mode, --view 6
python3 tools/compare.py 25565 25601 25602 anything --players 12 --steps 200 --game flow --rcon 25566   # in creative mode
python3 tools/compare.py 25565 25601 25602 anything --players 18 --steps 250 --game light --rcon 25566  # in creative mode, --view 7
python3 tools/compare.py 25565 25601 25602 anything --players 16 --steps 300 --game redstone --rcon 25566  # in creative mode
python3 tools/compare.py 25565 25601 25602 anything --players 24 --game grass              # with --random-ticks 60
python3 tools/circuits.py 25565 25566 25601 25602 anything --rounds 5                       # ours with RCON on port 25566 and the same password
python3 tools/shoves.py 25565 25566 25601 25602 anything OUR_WORLD VANILLA_WORLD --rounds 10  # the folders that both worlds are in
python3 tools/bags.py 25565 25566 25601 25602 anything                                      # see docs/items.md, also for tools/drops.py
python3 tools/mine.py 25565 25566 25601 25602 anything                                      # see docs/mining.md
```

Start vanilla anew before any of this. On 2027-01-02, servers that had run since the day before filled buckets where ours stayed empty, had two daylight detectors off by one, and lacked light
in 21 empty sections. On fresh ones, the same seeds found no difference.

Players push each other on both servers, and whoever connected first goes first. Until 2027-01-02 the tool put those on vanilla into a team that doesn't. If `walk` or `string` ever differ where
several are close together, think of that order. Where people end up when pushed also depends on the tick in which they arrive, so a late one matters more in `string` than it did: play the same seed again.

To compare walking on slabs, fences, ice and the like, first strew them over vanilla's world. Stop ours, replace the
`region` folder in its world with vanilla's, and start it again. Then both have the same world:

```sh
python3 tools/compare.py 25565 25601 25602 anything --game clutter
python3 tools/compare.py 25565 25601 25602 anything --players 24 --steps 400                                     # ours in --mode adventure
python3 tools/compare.py 25565 25601 25602 anything --players 70 --steps 3 --game leave --saves world VANILLA/world  # in creative mode, --max-players 70
```

Servers don't tell how fast they think a player is, and it only shows when someone moves much too fast. But they save it, so
`leave` has players jump, slide, bounce and float, disconnect, and then compares what was saved. We broke six rules on purpose,
such as how honey holds players. `walk` missed all six and `leave` found all of them. Without the rule for ladders, it found that too.
Nobody may arrive in the air in it: they would fall for a while before the tool knows when each server's ticks are, and every one of 13
"differences" on 2026-12-31 came from that.

On 2026-12-31, 840 players left three such worlds at about 450 different speeds, all of them the same as in vanilla. In six worlds,
`walk` took 73,000 steps. In one run two players differed twice, both at the same moment, and with the same seeds never again: a late tick.

Run ours with `--random-ticks 0` for all but `grass`, so that grass stays as it is. Building changes our world, so restart ours before using it again.

- The two servers' ticks must stay in step, so the tool measures when each one's begin and sends in between.
  More than about 40 players in one place is too much for vanilla. Use a second vanilla server instead.
- Vanilla skips its speed checks while `/tick freeze` is on. Never compare movement then.

## Reading vanilla's code

Mojang publishes the real names for each version: follow `server_mappings` in the version's file from
`https://piston-meta.mojang.com/mc/game/version_manifest_v2.json`. Use them with `javap -c` on the class
files inside `server.jar`. AutoRenamingTool and Vineflower turn it into readable Java
with those names, which is far quicker and safer than reading bytecode. Keep all of it out of this
repository.

`tools/mobs.py` runs that code. It needs the server's own jar, which is inside `server.jar` under `META-INF/versions`, with the real names put back by AutoRenamingTool,
and the `libraries` folder that vanilla unpacks next to itself when it first starts.
