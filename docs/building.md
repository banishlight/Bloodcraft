# Building

How breaking and placing blocks works in creative mode, and what vanilla 1.21 really does. It was read from
vanilla's own code and is compared with a real vanilla server by `tools/compare.py --game build`. The rules
are in `src/build.blood`.

## What happens

The client shows its own guess at once and numbers it. The server says how every block it touched really
looks, then, at the start of that player's next tick, that everything up to that number is done. Only then
does the client drop its guess. So the news must always go out before the number.

**Breaking.** A creative player breaks a block at once. The block's box must be within 6 blocks of their eyes:
their reach of 5, and one more to be lenient. Too far is ignored without a word. Holding a sword, trident, mace
or debug stick breaks nothing. Everyone else within 64 blocks gets the particles and sound.

**Placing.** The new block replaces the one that was clicked if that is air or water, and otherwise goes next to
the face that was clicked. It can't share space with any player, including the one placing it. Both blocks are
always sent back, whether it worked or not. Everyone else within 16 blocks of it hears it.

**Telling others.** `Area.set` notes each change. Once a tick, before players take their turns, each section's
changes go to everyone who has that chunk: one block alone as Block Update, more as Section Blocks Update.

A network thread may have asked for a chunk that is still being packed. Changes to it wait there until it has
been sent (`Player.change` in `src/play.blood`), because the copy may be older than they are.

Anyone near who is in another area is told after all areas are done, since a player whose own chunk hasn't
loaded yet belongs to none.

**Saving.** A changed chunk is on disk within 10 seconds: see `docs/saving.md`.

## Which blocks

`src/item.blood` has the 286 blocks that can be placed. All are full cubes, as slippery as stone, that do
nothing by themselves and don't care about their neighbours. Logs and other pillars lie along the face that
was clicked, glazed terracotta faces the player, and grass, podzol and mycelium turn snowy under snow.
Placing anything else is refused, and the client takes its guess back.

As in vanilla, a player can't take more of an item than fits in one slot, which the same file knows for every item.

`tools/BlockItems.java` prints the tables from vanilla's own registries. With vanilla's jar given its real
names (see `docs/ticking.md`) as `named.jar`, and its libraries in `libraries`:

```sh
CP=named.jar:$(find libraries -name '*.jar' | tr '\n' ':')
javac --release 21 -proc:none -cp "$CP" -d . tools/BlockItems.java && java -cp "$CP:." BlockItems
```

## Not like vanilla yet

- **Nothing happens by itself.** Water doesn't flow into a hole, sand doesn't fall, and grass doesn't spread, or
  die when covered. This needs block ticks, which come next.
- Every other block and item does nothing: stairs, doors, torches, buckets, tools, spawn eggs, bone meal.
- Only creative players can break anything, since survival needs mining times, drops and inventories.
- Extra data on an item, such as a name, a stored block state or its own stack size, is ignored.
- Dropping items does nothing.
- When a creative player changes a slot, vanilla sends the same item back (0x15). We don't. The client has it already.
- Placed lamps light up only as far as the client works out by itself. No light is sent.
- A client that says it stopped breaking a block gets no cracks removed for others. There are none yet.

## Comparing

Both worlds start the same. Vanilla's is frozen with `/tick freeze`, so its water and sand stay put. Pairs of
players take turns to break, place, swap and move, some of them at the top of the world. Everything they are told about blocks
must be the same and, at the end, so must both worlds.

On 2026-12-30, 64 players took about 23,000 steps, got 173,000 answers and changed 3,300 blocks with no
difference.

Whether someone moving at that moment is near enough to hear a block depends on whose packet a server
reads first. The tool counts those apart.
