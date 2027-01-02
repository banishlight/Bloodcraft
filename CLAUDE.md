# Bloodcraft

@AGENTS.md

A Minecraft Java 1.21 / 1.21.1 server (protocol 767) written in Blood.

**The rule above every goal: game logic behaves exactly like vanilla**, quirks included. Redstone,
mob AI and every other interaction must give the same result. If something can't be made parallel
without changing what players see, it stays on one thread. See "Game logic" below.

The two goals, in order:

1. **Use every core.** Avoid shared mutable state first, split locks second, share one lock last.
2. **Use very little memory.** Measure before and after any change to stored data.

Status: clients join with their account or in offline mode, and walk around an endless world, with chunks loaded and unloaded
around them. The world ticks 20 times a second, and movement is checked by vanilla's rules. In creative mode
they fly, and break and place 818 kinds of block, among them slabs, stairs, fences, flowers, torches, rails and signs they can write on. In survival mode they mine, with tools that wear out, and blocks drop things. Redstone works, with pistons, TNT and tripwires. Chests, hoppers, droppers and dispensers do too. They craft, with a recipe book, and smelt in furnaces. Players have inventories and wear things, and items lie on the ground, keeping all their data. They get hungry and eat, get hurt and heal, fight each other, die and come back, and gain experience. Cows and zombies live as vanilla's do, but only come from eggs and `/summon` so far. So do doors, levers, buttons and cake, and beds except for sleeping. Water flows and can be carried in buckets, sand falls and grass spreads. Light is what vanilla's would be. Players see each other, and talk.
Operators give 42 of vanilla's commands in the game, at the console or by RCON, and there is a whitelist and bans.
Worlds and players are saved in vanilla's format. **A real client has played on it once, on 2027-01-01.** What the owner finds that way counts for more than our tools.
**Read `docs/settings.md` before touching settings, `docs/commands.md` before touching commands or chat, `docs/ticking.md` before touching game logic, `docs/building.md` and `docs/blocks.md` before touching blocks, `docs/mining.md` before touching how they break or what they drop, `docs/combat.md` before touching health, hunger, experience or fighting, `docs/mobs.md` before touching mobs, `docs/items.md` before touching items, `docs/storage.md` before touching chests, hoppers or dispensers, `docs/crafting.md` before touching recipes, crafting or furnaces, `docs/light.md` before touching light or how chunks are sent, `docs/players.md` before touching what players see of each other, `docs/joining.md` and `docs/online.md` before touching joining, and `docs/saving.md` before touching files.**

## Commands

```sh
blood check                            # types and ownership, under a second
blood test                             # unit tests
blood run                              # set up by server.properties, see docs/settings.md. Our tools need `-- --online no`
blood build bloodcraft.main -o ./bloodcraft   # optimized; use this one for measurements
python3 tools/ping.py 127.0.0.1 25565  # attacks a running server from outside
python3 tools/online.py ./bloodcraft   # joins in online mode, with a fake Mojang; see docs/online.md
python3 tools/compare.py ...           # same players here and on real vanilla; see docs/ticking.md
python3 tools/circuits.py ...          # same random circuits here and on vanilla; see docs/blocks.md
python3 tools/blasts.py ...            # same TNT here and on vanilla; see docs/blocks.md
python3 tools/shoves.py ...            # same players pushed by pistons here and on vanilla; see docs/blocks.md
python3 tools/bags.py ...              # same clicks in the inventory here and on vanilla; see docs/items.md
python3 tools/drops.py ./bloodcraft ... # same items on the ground here and on vanilla; see docs/items.md
python3 tools/mine.py ...              # same blocks broken with the same tools here and on vanilla; see docs/mining.md
python3 tools/stores.py ./bloodcraft ... # same hoppers, chests and droppers here and on vanilla; see docs/storage.md
python3 tools/craft.py ...             # every recipe here and on vanilla; see docs/crafting.md
python3 tools/harm.py ...              # same falls, fights, meals and deaths here and on vanilla; see docs/combat.md
python3 tools/mobs.py ./rehearse ...    # same scenes with mobs here and in vanilla's own code, to the last bit; see docs/mobs.md
python3 tools/herd.py ...              # same things done to cows, or zombies with `--kind zombie`, here and on vanilla; see docs/mobs.md
python3 tools/talk.py ...              # same chat and commands here and on vanilla; see docs/commands.md
python3 tools/console.py ./bloodcraft   # types at a server in a terminal
python3 tools/saving.py ./bloodcraft   # restarts, kills, and hands worlds to vanilla; see docs/saving.md
```

A change is done when `blood check` and `blood test` pass, and `tools/ping.py` passes against a
server running in each `--mode` if networking or packets changed. So must `tools/online.py`, which starts its own. If game logic changed, each game in `tools/compare.py`
must find no difference from vanilla that happens twice, and if redstone could be affected, so must `tools/circuits.py`, `tools/shoves.py` if pistons or collisions changed, and `tools/blasts.py` if explosions did. If items changed, so must `tools/bags.py`, also with `--catch`, `--stores`, `--crafts` and `--furnaces`, and `tools/drops.py`. Run ours with `--random-ticks 0` for that. If storage or furnaces changed, so must `tools/stores.py`. If crafting or the book changed, so must each part of `tools/craft.py`. If breaking blocks or what they drop changed, so must each part of `tools/mine.py`. If health, hunger, experience or fighting changed, so must each part of `tools/harm.py`, though what flies anywhere by chance may differ. If anything mobs do or feel changed, `tools/mobs.py` must find no difference in several seeds, also with `--only` `pistons`, `blasts`, `eggs`, `house` and `dark`, and each part of `tools/herd.py` none for each kind. If chat or commands changed, each part of `tools/talk.py` must find none. If what is saved changed, `tools/saving.py` must pass with vanilla.
`blood run` saves in `world/` and writes `server.properties` next to it. Git ignores both.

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
| `src/openssl.c` | The only C code: what we need from OpenSSL, loaded when online mode starts |
| `src/crypt.blood` | The server's key, the encryption of each connection, and TLS |
| `src/mojang.blood` | The one thread that asks Mojang who players are |
| `src/play.blood` | What a network thread knows about a player: join packets, which chunks they have, Keep Alive. No sockets, no clock |
| `src/tick.blood` | The game loop. Handles what players did, and runs areas at the same time |
| `src/mover.blood` | A player's body, and vanilla's rules for moving it |
| `src/body.blood` | How a player looks to others, and the packets that tell of it |
| `src/roster.blood` | The list of players, and the chat message when someone comes or goes |
| `src/talk.blood` | Chat, and whatever else comes between areas' turns. Whom to let in, and whom to throw out |
| `src/chat.blood` | Packets that show something in the chat. Pure |
| `src/orders.blood` | Which commands there are, and who may use them |
| `src/command.blood` | What each command does |
| `src/tree.blood` | Commands as a tree: reading, suggestions, help, and what clients are told. Pure |
| `src/typed.blood` | Words and numbers in commands, and what is wrong with them. Pure |
| `src/pick.blood` | Selectors such as `@a`. Pure |
| `src/text.blood` | Text with colors, clicks and translations, as NBT and in English. Pure |
| `src/phrases.blood` | The English of what we log or answer by RCON |
| `src/guests.blood` | Operators, the whitelist, bans, and whose name is whose. Pure |
| `src/console.blood` | The line at the bottom of the terminal where commands are typed |
| `src/rcon.blood` | The one thread for programs that send commands |
| `src/view.blood` | Which chunks a client has. The network thread and the tick each keep one |
| `src/build.blood` | Placing blocks, and the packets that tell of blocks |
| `src/dig.blood` | Breaking blocks: how long it takes, with what, and what others see of it |
| `src/loot.blood` | What is left of a block |
| `src/health.blood` | One player's health, air, food and experience, and what is said of their death. Pure |
| `src/harms.blood` | The kinds of damage, and some sounds. Generated by `tools/Harms.java` |
| `src/wound.blood` | What hurts players, their own tick, landing after a fall, and dying |
| `src/rise.blood` | How they come back to life |
| `src/aim.blood` | Which block someone looks at, and which side of it. Pure |
| `src/bucket.blood` | Filling buckets and emptying them |
| `src/meal.blood` | Eating, drinking, putting things on with a click, and shields |
| `src/fight.blood` | Players who hit each other |
| `src/orb.blood` | Experience that lies around |
| `src/mob.blood` | Animals: what each kind is like, and what happens to its body |
| `src/brain.blood` | What mobs want, and where they look and step |
| `src/path.blood` | The ways they take |
| `src/spawn.blood` | What chance gives a new mob, where one has room, and zombies that come to help |
| `src/luck.blood` | Java's random numbers. Every mob has its own |
| `src/sight.blood` | What clients are told of mobs |
| `src/prey.blood` | What is left of a mob that died |
| `src/herd.blood` | What mobs and players do to each other |
| `src/stage.blood`, `src/rehearsal.blood` | Play scenes from a file, for `tools/mobs.py` |
| `src/spoils.blood` | Vanilla's loot tables for blocks. Generated by `tools/Loot.java` |
| `src/react.blood` | How blocks react to each other, what was scheduled for them, and grass. Vanilla's order throughout |
| `src/rail.blood` | How rails join up, climb and carry power |
| `src/power.blood` | How much redstone power there is at a block, and who gives it |
| `src/dust.blood` | Redstone dust: how it joins up, how power runs along it, and whom it tells |
| `src/redstone.blood` | Torches, repeaters, comparators, observers, lamps, bulbs, note blocks, pressure plates, daylight detectors |
| `src/piston.blood` | Pistons, blocks on the move, and whom those push |
| `src/blast.blood` | TNT, and what explosions take and push |
| `src/tripwire.blood` | String and its hooks |
| `src/click.blood` | Doors, trapdoors, gates, levers, buttons, beds and cake: clicking on them, and what power does |
| `src/sign.blood` | What is written on signs, who may write, and which side they see |
| `src/water.blood` | How water flows, and how it pushes |
| `src/falling.blood` | Sand and the like in the air, lit TNT, items on the ground, and the packets that tell of them |
| `src/later.blood` | What is to happen to blocks later, in the order Java would keep it |
| `src/stack.blood` | An item, how many of it, and what it does for whoever wears it |
| `src/parts.blood` | The 57 kinds of data an item can have, in packets, files and commands. Pure |
| `src/traits.blood` | What is usual for each item. Generated by `tools/Traits.java` |
| `src/bag.blood` | What a player carries, and where more of it goes |
| `src/screen.blood` | The inventory screen: every kind of click, and what the client must be told. No sockets |
| `src/hold.blood` | What is in chests and the like, two chests as one, and how full they are |
| `src/hopper.blood` | Hoppers, and how items go from block to block |
| `src/dispense.blood` | Droppers and dispensers, and what each item does when it comes out |
| `src/window.blood` | What players see of a chest: opening it, clicking in it, closing it. No sockets |
| `src/lid.blood` | How many look into something, its lid and sounds, and shulker boxes that open |
| `src/recipes.blood` | Every recipe, what teaches it, and how long fuels burn. Generated by `tools/recipes.py` |
| `src/craft.blood` | Which recipe fits a grid, what comes of it, and what the book takes. Pure |
| `src/book.blood` | Which recipes a player knows, and the packets about them |
| `src/furnace.blood` | Furnaces, blast furnaces and smokers |
| `src/bundle.blood` | What fits in bundles |
| `src/tags.blood` | Tags of items and the like, which clients need. Generated by `tools/tags.py` |
| `src/snbt.blood` | NBT as people type it. Pure |
| `src/words.blood` | Text as files and packets have it: JSON and NBT. Pure |
| `src/item.blood` | Which block each item places, and how many fit in a slot. Generated by `tools/BlockItems.java` |
| `src/physics.blood` | Collisions with blocks, step for step like vanilla |
| `src/facts.blood` | What each of vanilla's 26,684 block states is like: shape, light, friction and so on. Generated by `tools/Facts.java` |
| `src/block.blood` | Short questions about block states: water, air, what gives way |
| `src/fit.blood` | How stairs, fences, walls, panes, mushrooms and leaves fit what is around them |
| `src/light.blood` | How bright it is, worked out 64 blocks at a time from copies of chunks. Pure, and never stored |
| `src/land.blood` | The loaded blocks, split into areas. Only the tick has it |
| `src/mail.blood` | Every message between network threads, workers and the tick |
| `src/work.blood` | Workers: load chunks, and light, encode and compress copies of them, then wake the network thread that asked |
| `src/registry.blood` | Registry names and tags sent during configuration. Order matters |
| `src/net.blood` | One independent event loop per network thread |
| `src/chunk.blood` | Palette-packed 16x16x16 sections |
| `src/encode.blood` | Chunk Data packets. Pure, and the same bytes for every player |
| `src/terrain.blood` | Terrain from seed and position only |
| `src/world.blood` | Who is watching which chunk, and loading them, over 64 locked shards |
| `src/store.blood` | The world's folder: when to save, and the one thread that writes |
| `src/region.blood` | Region files, which hold up to 1,024 chunks each |
| `src/save.blood` | What files say about chunks, players and the world. Pure |
| `src/nbt.blood` | Reading and writing NBT. Pure |
| `src/names.blood` | Names of blocks and items, which files use. Generated by `tools/Names.java` |
| `src/settings.blood` | `server.properties`, read and written as Java does. Pure |
| `src/mode.blood` | The four game modes |
| `src/rules.blood` | Vanilla's game rules, by number |
| `src/main.blood` | Options and startup |

Rules worth keeping:

- **Never trust a length from the client.** Check it against the bytes that arrived and a sane limit
  before allocating. Bad input drops that one connection and never traps.
- **Network threads share nothing mutable.** To reach a connection on another thread, send that
  thread a message. Don't lock its connection.
- **Arithmetic that can overflow stops the whole server.** Blood checks it in optimized builds too. Anything that someone typed, or a hash, needs
  a limit, `wrapping_mul` or `@overflow(wrap)`.
- **Never block a network thread** on generation, disk or a contended lock.
- **Never hold a shard lock while generating, encoding, compressing or sending.** Network threads take
  these locks too, so they must stay short.
- **Loaded blocks belong to the tick.** Chunks are sent from copies it hands out, once everything around them is loaded. Never put a lock
  around blocks: threads queueing for them made splitting slower than not splitting.
- **Pick the right packet format.** `push_plain_packet` before Set Compression is sent, `push_packet`
  after. `Phase.compressed` in `session.blood` decides it for incoming packets.
- **Every `World.watch` needs one `World.unwatch`.** Once its last watcher goes, a chunk is unloaded at the
  next `World.turn`.
- **Change blocks only through `react.set`**, which has their neighbours react. `Area.set` beneath it notes what players must be told.
- **Players hear how blocks look before they hear that what they did is done.** Clients rely on it.
- **Tell everyone something with `Game.tell_all`,** and many with `send_to`, never with a copy for each player. Copies took 81 MB when 400
  players left at once.
- **`Game.crowd` is read by every area at once,** so it only changes between their turns.
- **Commands run between areas' turns,** one at a time, through `Game.heed`. `Game.take` a player out to change them, and `put` them back.
- **Set `Watcher.jumped` when a command moves someone.** They may be in another area now than those who saw them, and areas can't tell each other.
- **Print only through `std.sys.Stdio`.** In `main`, `console.Above` wraps it, so that nothing is written over the line someone is typing.
- **Bodies have their turn in the order players connected** (`tick.turns`), and all else goes in the order they got in. Vanilla keeps two lists.
- **Start vanilla anew before comparing.** One that has run for days finds differences with buckets, daylight detectors and light that aren't there.
- **Between `Area.line_up` and `Area.scatter`, mobs may only move in their own turns,** and only once. Otherwise those near them aren't found.
- **Ask `Guests.level` who may do something,** never a player's game mode or name.
- **Disconnect someone with `Game.kick`,** or in a command with `show_out`, so that they count as here until it is done.
- **Lists of players and `server.properties` are written through `save_file`,** as an errand for the store's thread.
- **Whatever waits for chunks must notice when they aren't coming.** A chunk at the edge of what a player needs can stay watched while those next to it
  go, so `Game.may_settle` looks at all nine. Looking at one left players with a row of chunks missing.
- **Every `Act.Look` gets exactly one `What.Chunk`**, even if the chunk isn't wanted any more or can't be read. Players count them.
- **Never list blocks by number in the rules.** What a block is like comes from `facts.of`, and what it does from its `Family`.
- **Whether something can stay where it is comes from `fit.stays`,** which goes by `bears`, `held` and `needs` in the facts.
- **Whoever hears of a change is told which block was there before,** not which is there now. Rails depend on it.
- **Whether there is power comes from `power.is_powered`.** Add whatever else gives some there, and nowhere else.
- **Dust tells far more blocks than it needs to, in an order that depends on where it is.** Machines rely on both. Never tidy it up.
- **What comparators read comes from `reads` in the facts,** and `react.set` has them look again. A block that holds more than its state says needs its own way.
- **Give what is scheduled for repeaters and comparators its `rank`,** through `react.wait_in_turn`.
- **Ask `piston.kind` what a block can hold,** not `facts.of`, wherever it may be on the move.
- **Have a block act at the end of a tick with `redstone.plan`,** not at once. Pistons and note blocks do, and the order is part of the behaviour.
- **Players are in the area only as copies while pistons push them** (`piston.Pushed`), and written back after.
- **Call `Part.meet_falling` at once after anything that may light TNT, let sand fall or leave an item,** also after something lands on a plate, and `Game.announce` between areas' turns. It also sends what was heard.
  Otherwise what goes on elsewhere decides what players hear.
- **Nothing a player is told may depend on what happens in another area,** not even the order. Send early with `Part.send_sight`, to those concerned only, never `send_sights`.
- **Reach what a block holds through `hold.behind`,** which makes two chests one, and call `Store.changed` after. Comparators and viewers depend on it.
- **Where someone looks comes from `aim.look`,** never from what their client says they clicked on, for anything vanilla works out again itself. It goes by outlines, not by collisions.
- **A hopper's order of steps is behaviour,** even where it gives something away only to take it back. Never tidy it up.
- **The order of recipes is behaviour,** since the first that fits counts. Add none by hand.
- **Have the grid looked at again with `Screen.craft`,** whenever what is in it or what someone knows may have changed.
- **Teach recipes through `Book.learn` and `Book.see`.** They tell the client, and remember what taught it already.
- **Put things in furnaces through `Store.put`,** which starts them over. Only commands and files go around it.
- **Whoever looks into something far away may have it in another area.** Close it with `Game.close_afar`, between areas' turns.
- **Two items are alike if their bytes are.** Make them only through `parts`, which keeps those in order and leaves out what is usual.
- **A client's claims about its inventory only decide what we send back,** never what it has.
- **Change a player's items through `Bag` and `Screen`,** which set `touched`, or the client never hears of it.
- **`if x.opt is .Some(v)` gives a copy.** What is changed in `v` is lost. That is why `Falling.lying` is a list.
- **Hurt players only through `Part.harm`,** and take what a kind of damage does from `harms.ALL`. Never list kinds in the rules.
- **Someone who is `vitals.away` isn't in the world.** They are dead and gone until they come back: nobody sees them, nothing touches them, and their
  acts are dropped along with the things those came with.
- **What happens to someone on the way goes into `Near.felt`,** and `Part.react_to` acts on it after. It happens where they were then, not where they end up.
- **A mob asks its luck exactly what vanilla's does, in the same order,** even for what nobody sees, such as sparks. One question more and it goes elsewhere for good.
- **Add up what a mob does step by step, as vanilla does.** Never tidy up sums: the last bit counts. Keep `f32` and `f64` where Java has `float` and `double`.
- **Try anything new about mobs in `tools/mobs.py` first.** Reading vanilla's code was never enough.
- **What changes an attribute is added up in the order of vanilla's hash map** (`Mob.stands`, `Mob.call_chance`), not in the order it came.
- **Say whom powder snow carries with `tread`, and `lift` it after,** also before looking along a line. It is in their way then.
- **Mobs recall blocks through `path.recall`,** which may be out of date after pistons. That is vanilla's.
- **Tell of a mob through `Falling.saying` and `Part.tell_of`,** which leaves out those whom a command has just moved away.
- **Whoever a mob goes after by number may be in another area now.** `Folk.afar` and `Area.find_mate` have them as they were when the tick began. Never take "not here" for "gone".
- **A mob that has its turn isn't in `Area.falling`.** What must reach it meanwhile waits in the area.
- **String that is taken away comes back,** because vanilla's does. Don't fix it.
- **Whatever feels who is in it belongs in `Chunk.has_plates`,** or those who stand still aren't there when someone else moves.
- **A block that breaks leaves what `loot.drop` says,** whatever broke it. Only `react.crush` leaves nothing.
- **What a tool is good for comes from `Stack.digs`,** which reads the item's own data. Never list tools by number.
- **Turn `doTileDrops` off on both servers in comparisons that aren't about drops.** What lies around lands on plates and in hoppers by chance.
- **Change only one half of a door or bed.** The other sees it and follows, in vanilla's order.
- **A sound that a reaction makes goes into `Area.heard`,** in its turn among blocks that break.
- **Every sign block has a `Sign` in its chunk,** or clients don't draw it. `Area.set` sees to that. Change one through `Area.put_sign`.
- **Anything new about a block that changes light goes into `Area.set`'s check for `dimmed`**, or players at the edge
  aren't told. Even glass counts, since vanilla keeps light only near sections that aren't all air.
- **Bound what waits for a slow client.** A player waits for at most one batch of 32 chunks, sent or
  being made.
- **Only `store.serve` writes files,** and only it and workers read them. Never the tick or a network thread.
- **A chunk stays in `World.kept` until it is on disk.** Look there before reading a file, or you get an old one.
- **Never make a chunk again because reading it failed.** Only if it is damaged or was never saved.
- **What a joining client is told about the world comes from `Terms`,** which the tick fills in when they ask to come in. `session.Info` has only what never changes.
- **A player's UUID comes from their `Profile`,** and only in offline mode from their name.
- **Every byte is encrypted once, in `flush`,** and decrypted once, in `receive`. Send only by adding to `tx`.
- **No cryptography of our own.** It is OpenSSL's.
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
| Memory, 441 chunks | 9.6 MB for the whole process, and 8.9 before fighting. 1.5 MB came with recipes. 7.4 MB before those, and 4.5 MB of the program itself that is mapped from disk. That was 4 MB before commands. 5.5 MB before saving existed |
| Memory, 4,225 chunks | 26.8 MB for the whole process, and 26 before fighting. 24.5 MB before recipes, of which 0.4 MB is the code for chests and hoppers. 23.5 MB before those, and 22 MB before saving existed |
| Block storage | about 4 KB per chunk |
| 900 idle connections | 0.67 MB, about 760 bytes each (28 CPUs, 2 network threads). 0.6 MB before online mode, and 120 KB when joining was all there was |
| Generate 441 chunks | 120 ms on 1 CPU, 60 to 75 ms on 2 |
| Light a chunk | 8 to 15 µs, one thread of the 28-CPU machine. 57 to 120 µs with stairs on every fifth block. Vanilla's own engine takes 105 or more |
| Encode a chunk, then compress it | 13 to 17 µs, and 30 to 36 µs |
| Chunk packet | 15 KB. About 750 bytes compressed |
| A full join, 441 chunks | 352 KB sent, 21 KB of it recipes, 40 ms from start to finish on 28 CPUs |
| 100 players standing still, 28 CPUs | 25 MB for the whole process. 31 MB before chunks had real light |
| A full inventory | about 5 KB for each player, and 35 KB if everything in it has a name and enchantments |
| 16,384 full chests | about 9 MB, 0.6 KB for each |
| 16,384 furnaces in one place | 11% of one CPU if cold, 19% while smelting. 17% and 38% in vanilla |
| 16,384 empty hoppers in one place | 29% of one CPU, and 27% in vanilla. With 1,024 it is too little to measure, even if they give each other items all the time |
| 1,000 cows in a pen of 64x64, or 16x16 | 24% of one CPU, or 45%. 67% and 122% in vanilla. About 5 KB of memory for each |
| 3,000 cows in a pen of 128x128 | 53% of one CPU, and 94% in vanilla |
| 1,000 zombies in a pen of 64x64 that go after someone out of reach | 50% of one CPU, and 129% in vanilla. 25% and 63% if nobody is there to go after. About 7 KB of memory for each |
| 2,000 items on the ground in one place, 20 players near | 15% of one CPU. Vanilla gave up, see `docs/items.md` |
| 400 players standing still | 49 to 58 MB for the whole process in 9 runs with zombies, and 46 to 55 MB in 6 runs before. With `maxEntityCramming 0`, or they crush each other. 42 to 51 MB before those. 36 to 41 MB measured the same way before recipes, 39 MB before items. It was 32 MB when first measured, about 25 KB of each player's share in Blood's own cache of free blocks |
| 8 players flying apart, about 3,500 chunks | 38 MB for the whole process, and level |
| One player standing in a grassy world | 0.5% of one CPU |
| Water and sand let loose in 16 places | 4.6 ms for the tick on one thread, 1.6 ms on 28 CPUs |
| 128 sticky pistons that push and pull all the time | 11% of one CPU, and 27 to 34% in vanilla |
| 16 redstone clocks that turn 64 dust each on or off every other tick | 38 to 43% of one CPU, and 52% in vanilla. All in one place, so on one thread |
| 864 TNT in four piles that set each other off | 0.9 s of CPU time in all, and 5 s in vanilla. About 1.1 ms for each |
| 60 players mining in one place | 14.5% of one CPU, 2.6% when they stand still. The tables for all drops take about 0.1 MB |
| Ticking an empty server | 0.1% of one CPU |
| 1,000 players moving in 16 places | 1.1 ms for their packets and 10.5 ms for the tick, on one thread. 1.4 and 3.4 ms on 28 CPUs. Packets took 0.7 ms before blocks had shapes |
| 1,000 players moving in one place | 32 ms for the tick on one thread, 6 ms on 28 CPUs. Nearly all of it is telling them of each other. Pushing each other adds 1 to 2 ms |
| One player after walking 900 chunks | 14 MB for the whole process, and level |
| Saved chunks | About 4 KB of disk each |
| Loading 4,225 saved chunks | 62 ms on 28 CPUs. Making them takes 122 ms |
| Stopping | 0.5 s with 4,225 new chunks to save, 3.3 s with 400 players |
| 8 players flying apart, everything saved | 38 MB for the whole process, 36 MB without saving. Half as much CPU time again |
| The same on 28 CPUs, everything saved | 48 MB. 41 MB before players watched one more ring of chunks, which light needs |
| Joining meanwhile | 7 ms until they are in the world, 115 ms at worst. 4 and 9 ms without saving |
| Online mode | about 2 MB for the whole process. A full join takes 10 ms more, to encrypt it |
| Each extra worker | about 0.75 MB once it has worked |

CPU time is misleading on machines that slow down idle cores: the same work spread over more threads
can show three times the CPU time. Compare time from start to finish as well.

## Known limits

- `src/net.blood` needs `SO_REUSEPORT`, which Blood refuses on Windows. Use WSL2 there.
- The listener is IPv4 only.
- Every known difference in what players see of each other is listed in `docs/players.md`.
- Chunks are lit, encoded and compressed again for every player who comes near, about 70 µs of a worker's time. Keeping the
  finished packet, about 750 bytes, would avoid it, but it must be dropped when it or a chunk next to it changes.
- A cheating client can still fly, as long as it sinks slightly, at up to 10 blocks a tick. Vanilla allows
  this too. That can cost up to about 260 new chunks a second, a quarter of one worker's time.
- Every known difference from vanilla's online mode is listed in `docs/online.md`.
- Every known difference from vanilla's movement is listed in `docs/ticking.md`.
- Every chunk anyone comes near is saved, about 4 KB each, so a cheating client flying at top speed can fill 1 MB of
  disk a second. Chunks stay in memory while the disk is full.
- Every known difference in what is saved is listed in `docs/saving.md`.
- Every known difference from vanilla's building is listed in `docs/building.md`, and in what blocks do by themselves in `docs/blocks.md`.
- Memory freed by workers goes back to the allocator, not the system, so usage stays near its peak.
- **Terrain isn't vanilla's**, so a seed gives a different world. Matching it is wanted, but later: the
  owner decided on 2026-12-30 that it isn't critical now.
- `Section.compact` exists but nothing calls it, so edits can leave unused palette entries.
- Every known difference in light is in `docs/light.md`.

## Earlier project

McCPP (https://github.com/banishlight/McCPP) is the same owner's C++ server. Use it for facts:
packet layouts, IDs and what a real client accepts. Don't copy its structure, which is built on
singletons and `shared_ptr`. `docs/network-protocol.md` there is a full copy of the 1.21 protocol.
