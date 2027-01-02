# Bloodcraft

A Minecraft Java 1.21 / 1.21.1 server in [Blood](https://github.com/anomalyco/blood), built to use
every core and very little memory.

This project is not affiliated with or approved by Mojang or Microsoft

**Status:** players can join with their Minecraft account, over an encrypted connection, and walk around an endless generated world, which ticks 20
times a second and checks movement by vanilla's rules. In creative mode they can fly, and break and place
818 kinds of block, among them slabs, stairs, fences, flowers, torches, rails and signs they can write on. In survival mode blocks take as long to break as in vanilla with each tool and enchantment, and drop what they should. Redstone works, with pistons, TNT and tripwires. So do doors, levers, buttons and cake, and beds except for sleeping. Chests, barrels, shulker boxes, hoppers, droppers and dispensers hold items and pass them on. Everything that vanilla can craft or smelt can be made, with a recipe book that fills as they find things. They get hungry, eat, get hurt, heal, fight each other, die, come back and gain experience. There are cows, which wander, follow wheat, flee, swim and have calves just as vanilla's do, and zombies, which hunt players, call for help, pick things up and burn by day. Water flows and fits in buckets, sand falls, grass spreads, and light is what vanilla's would be. They see each other move, swing, sneak and hold things, and talk. There are 42 of vanilla's commands, operators and their levels, a whitelist and bans. Worlds and players are saved in vanilla's
format, which a real vanilla server can open.
Movement, building, redstone, crafting, fighting, flowing, falling, light, commands and what players see of each other match a real vanilla server in side-by-side tests. A real Minecraft
client has played on it for the first time, which found a few things that those tests hadn't.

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
```

The first start makes a `server.properties` in the folder you are in, just like vanilla's. Change it and start again.
[docs/settings.md](docs/settings.md) says what works so far. The world is saved next to it. Stop the server with Ctrl+C, and it saves everything
first. It won't open a world that vanilla has used.

Type commands right there while it runs, without a slash. Start with `op NAME` to make yourself an operator.
[docs/commands.md](docs/commands.md) lists them all.

With `online-mode=false`, nobody checks who players are, and anyone can join under any name.

Then add `localhost` as a server in Minecraft 1.21 or 1.21.1.

```sh
blood test                             # unit tests
python3 tools/ping.py 127.0.0.1 25565  # attacks a running server from outside. It needs online-mode=false
```

`tools/compare.py` plays the same game here and on a real vanilla server and compares every answer.
[docs/ticking.md](docs/ticking.md) says how to set that up. `tools/online.py` checks logging in with an account,
with a stand-in for Mojang. `tools/mine.py` breaks every kind of block here and on vanilla. `tools/harm.py` has pairs of players fall, fight, eat and die on both. `tools/mobs.py` plays scenes with mobs here and in vanilla's own code, and compares them to the last bit after every tick. `tools/talk.py` compares chat and commands with vanilla. `tools/saving.py` checks that worlds survive restarts, and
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
| `src/talk.blood`, `src/chat.blood` | What players say |
| `src/orders.blood`, `src/command.blood` | Which commands there are, and what they do |
| `src/tree.blood`, `src/typed.blood`, `src/pick.blood` | Reading commands, suggesting how they go on, and finding who they are about |
| `src/text.blood`, `src/phrases.blood` | Text as clients show it, and in English for the log |
| `src/guests.blood` | Operators, the whitelist and bans |
| `src/rcon.blood` | Commands from other programs |
| `src/view.blood` | Which chunks a client has |
| `src/build.blood` | Breaking and placing blocks |
| `src/dig.blood`, `src/loot.blood` | How long blocks take to break, and what is left of them |
| `src/health.blood`, `src/wound.blood`, `src/rise.blood` | Health and hunger, what hurts players, and how they come back to life |
| `src/fight.blood`, `src/meal.blood`, `src/orb.blood` | Fighting, eating, and experience that lies around |
| `src/react.blood` | How blocks react to each other, and what they do by themselves |
| `src/water.blood` | How water flows |
| `src/falling.blood` | Sand, gravel and lit TNT in the air |
| `src/blast.blood` | TNT, and what explosions do |
| `src/hold.blood`, `src/lid.blood` | What chests and the like hold, and who looks into them |
| `src/hopper.blood`, `src/dispense.blood` | Hoppers, droppers and dispensers |
| `src/window.blood` | What players see of a chest, and what they do in it |
| `src/craft.blood`, `src/recipes.blood` | What can be made of what |
| `src/book.blood` | Which recipes a player knows |
| `src/furnace.blood` | Furnaces, blast furnaces and smokers |
| `src/tripwire.blood` | String and its hooks |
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
[docs/building.md](docs/building.md), how mining works in [docs/mining.md](docs/mining.md), and health, hunger and fighting in [docs/combat.md](docs/combat.md). What players see of each other is in [docs/players.md](docs/players.md), how chests and hoppers work in [docs/storage.md](docs/storage.md), crafting and furnaces in [docs/crafting.md](docs/crafting.md), and how
accounts are checked in [docs/online.md](docs/online.md).

## Not built yet

How joining works, and what is left of it, is in [docs/joining.md](docs/joining.md).

Mobs that appear by themselves, and kinds other than cows and zombies. Effects and potions, bows, fire and lava, and farming.
