# Saving

Worlds are saved in vanilla's own format, in the folder given by `--world` (`world` unless you say otherwise).
A real vanilla 1.21 server can open one and sees the same blocks and players.

| File | Holds |
|---|---|
| `level.dat` | The seed, the time, and that Bloodcraft made it |
| `region/r.X.Z.mca` | Chunks, up to 32 by 32 in each file |
| `playerdata/UUID.dat` | By Mojang's UUID, or in offline mode by one made from the name. Where a player is, where they look, whether they fly, what they carry, which recipes they know, and which bed they come back to life in |
| `session.lock` | Locked while a server uses the world. Vanilla respects our lock, and we respect vanilla's |

`src/save.blood` knows what is in the files, `src/nbt.blood` how vanilla writes that down, `src/region.blood` how
chunks share a file, and `src/store.blood` when to do what.

## When

| What | Saved |
|---|---|
| A chunk that is new or was changed | Within 10 seconds, or when it is unloaded |
| A player | When they leave, and every 5 minutes |
| The time | Every 5 minutes |
| Everything | When the server stops, by Ctrl+C, `kill`, or its terminal closing |

So being killed, or losing power, costs at most about 10 seconds of building, and 5 minutes of where players went.

**Every chunk is saved, not only those someone changed.** We tried that. Vanilla then puts ores into finished chunks
next to ones it has to make, and our own worlds would change around what people built once our terrain changes.
It costs about 4 KB of disk for each chunk that anyone has come near.

**What is still to happen is saved with its chunk:** water about to flow, sand about to fall, sand in the air, and TNT that is lit. The last two are
in `entities`, a list that vanilla reads but no longer writes. It keeps its own in other files, which we don't read.

**Mobs are there too,** in vanilla's words. What we don't know about one that comes from elsewhere, such as its effects, is lost when its chunk is saved again.

**So are blocks that pistons move,** in `block_entities`, and they go on after a restart.

**So is what is on signs,** in `block_entities`. Vanilla lists beds and daylight detectors there too, with nothing about them, and comparators with the power they let out (`OutputSignal`). So do we.

**So is what is in chests and the like,** also in `block_entities`, with its name, its lock, and how long a hopper still rests. Furnaces also have how long they still burn, how far they are, and what they made. As in vanilla, how long the last fuel lasts in all isn't saved.

## Who does what

- **The tick** decides what is to be saved. It never touches a file. It leaves a copy of each chunk in `World.kept`,
  where it stays until it is on disk, so whoever wants that chunk meanwhile gets the newest version.
- **Workers** pack chunks for their files, which is most of the work. They also read chunks.
- **One thread does all the writing** (`store.serve`), in the order it was asked, so old never ends up over new. Workers
  may finish two versions of a chunk in the wrong order, so it skips any that isn't the newest.
- Network threads only pass on what a player has when they join.

**Joining waits for the player's file.** The connection is paused (`Phase.Arriving`) while the tick asks for it. If
the same player is still here, they are disconnected and saved first. Median 7 ms while 8 players
flew apart and kept the disk busy, 115 ms at worst.

**A crash in the middle of writing loses nothing old.** A chunk goes where no chunk is, and is on disk before the file
says that it is there. Its old place is used again only after that.

## When something is wrong

| What | Then |
|---|---|
| Writing fails, such as when the disk is full | It is kept in memory and tried again every 10 seconds, and 3 times when stopping |
| A chunk can't be read, but may be fine | Nobody gets it. It is never made again over what is there |
| A chunk is damaged | It is made again from the seed, and the log says so |
| A player's file is damaged | It is renamed to end in `_corrupted`, and they start anew |
| A player's file can't be read, but may be fine | They are disconnected |
| Another server uses the world | We refuse to start |
| Vanilla, or anything else, has used the world | We refuse to start, since we would lose what we don't know yet, such as its animals |

`level.dat` lists every kind of server that used a world (`ServerBrands`), which is how we know.

## Not like vanilla yet

- Effects, advancements and statistics aren't stored, since players have none here.
- Vanilla saves a chunk's light. We don't store any, so we say that and vanilla works it out.
- The nether and the end don't exist here. Vanilla makes its own.
- Chunks nobody has come near are made by whoever opens the world, so vanilla's terrain begins where ours ends.

## Checking

```sh
blood build bloodcraft.main -o ./bloodcraft
python3 tools/saving.py ./bloodcraft                             # 30 seconds
python3 tools/saving.py ./bloodcraft VANILLA_FOLDER server.jar   # also with vanilla, 2 minutes
```

It places nearly every block we can, with what needs support on top on ground that suits it, stops the server and looks again, then does so after killing it. With
vanilla (`docs/ticking.md` says how to set it up), that opens the same world and must see the same blocks and player. It
then adds 700 blocks in any state there is, and we must read those right.

It also gives a player more items than they can carry, of every sort, and throws some. They must all be there after a restart, and the same in vanilla.

It also stops while sand is falling, TNT burns and pistons move things, and all that must end up in the same places here and in vanilla. In turn, ours must go on with the water,
sand and pistons that vanilla leaves half way.

On 2027-01-01 all of it matched. What a returning player is told of their inventory was the same, byte for byte.

## The tables

`src/names.blood` has the names of all blocks and items, since files use those instead of numbers. `tools/Names.java`
prints them from vanilla's own registries. Set `CP` as `docs/building.md` says, then:

```sh
javac --release 21 -proc:none -cp "$CP" -d . tools/Names.java && java -cp "$CP:." Names
```
