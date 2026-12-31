# Light

Players get exactly the light vanilla would send, and we never store any. `src/light.blood` works it out when a chunk
is sent, and again when blocks change at the edge of what someone sees.

## The rules

All read from vanilla 1.21's own code.

- Light at rest depends only on the blocks around, not on the order in which they changed. It fades within 15 blocks, so
  a chunk's light depends on the 3x3 chunks around it and nothing else. This is why it needn't be stored.
- Sunlight is 15 from the top of the world down to the first block that takes any light. From there, and from lamps, it
  loses 1 with each step, or what the block takes if that is more.
- Of vanilla's 26,684 block states, 14,616 take nothing, 9,552 take 1 (water, leaves) and 2,516 take all of it. Nothing
  lies in between.
- Slabs, stairs and the like take nothing themselves, but light can't pass where their face and the one it meets close the
  whole side. This is true of 5,322 states.
- Light has 26 sections in a chunk, one below the world and one above. Vanilla keeps it only for sections that aren't
  all air and those that touch one, even at a corner. So a first pane of glass matters, though light goes through it.
- When blocks change, clients work out the light by themselves. Only players at whose edge a chunk is, who have it but not all eight
  around it, are told (Update Light, 0x2A), since they can't.

## What makes it fast

1. **It isn't kept.** No memory, nothing to save, and nothing to do in the tick when a block changes in the
   middle of what players see, which is nearly always. Vanilla updates its light each time.
2. **64 blocks at a time.** Blocks that light passes are bits, so sunlight falls a whole layer with a few
   `and`s. Then only the edge of what is lit spreads, one level at a time, by shifting bits. Brightness is four more bits for
   each block, in planes.
3. **Four chunks at once.** A row through 4x4 chunks is 64 blocks: one number. It has all that the 2x2 chunks in the
   middle depend on, so those share the work. Light too weak to reach them is dropped.
4. **Closed sides are bits too.** Sections with slabs or stairs get three more bits for each block: whether light can go
   east, south and up from it. All others skip this.
5. **Only as deep as light goes.** Each chunk remembers the lowest layer that the sun falls to (`Chunk.low`) and which
   sections may have lamps (`Chunk.glow`). What is further down is dark, and isn't looked at or even copied.
6. **Not in the tick.** It copies the blocks, which takes about 2 µs a chunk, and workers do the rest.

The same tricks sped up the rest of the packet. Counting blocks, finding the highest ones and widening the numbers now
handle 16 to 64 blocks at a time.

| µs for one chunk, one thread | Before | Now |
|---|---|---|
| Copy it and what lights it | 1 | 2 |
| Work out light | none, all was bright | 8 to 15 |
| The same with slabs or stairs on every fifth block of ground | | 57, or 120 with 80 kinds of them |
| Write the packet | 45 to 64 | 13 to 17 |
| Compress it | 56 to 65 | 30 to 36 |

Vanilla's own light engine took 105 to 110 µs a chunk for the same terrain in three worlds, and 562 µs in one with a
lot of water, where ours took 8. That is its best of 100 to 500 rounds, on one thread, without the
rest of the server. It does that once and stores the result, while we do ours for each player who comes near. Even so, about seven
players have to load the same chunk before vanilla's way takes less time.

## The way of a chunk

1. A player watches one more ring of chunks than they see, like in vanilla. The network thread has workers load those
   that nobody has yet, and asks the tick for the chunk (`Act.Look`).
2. The tick waits until all 3x3 are there, or can't be read (`Land.is_settled`).
3. It copies what matters of the 4x4, for everyone who wants one of the 2x2 (`mail.Batch`). At most 64 of these are
   out at a time, to bound memory. The rest wait in line.
4. A worker works out the light, packs each chunk and mails it.

A worker that has done something tells the tick, unless one already did since it last looked (`Office.curious`).

## When blocks change

`Area.set` notes changes that may matter in `Area.dimmed`, with what was there before. For each chunk nearby that is at someone's edge, a worker
gets a copy and those changes. It works out the light now, puts the old blocks back, works it out again, and
sends the sections that differ. One worker at a time does this for a chunk, so that no old light arrives last. What changes
meanwhile waits for the next turn.

## Not like vanilla yet

- When light arrives isn't compared, only that it is right in the end. Vanilla's runs on a thread of its own, so
  there it varies too.
- `react.is_bright`, for grass, looks at blocks one by one. It is rarely asked.
- Files say that chunks have no light, so vanilla works it out when it opens our world.

## Checking

`light_tests.blood` compares everything with a slow version that goes from block to block, on terrain with holes,
roofs, glass, water, lamps, slabs and stairs. It reads the packets back as a client would.

`tools/compare.py --game light` compares with a real vanilla server: 10.4 million light levels as the world is made, and again
after players dug, built roofs and placed lamps. Others stand where that is at their very edge, and must know the same light as
someone who just joined. Run ours with `--view 7` if vanilla's is 6, since vanilla shows one chunk more than it says.

On 2026-12-31 not one level differed, in four worlds, and again with every block that can be placed. This found a mistake that our own tests had missed: light starts
being kept when glass is the first block somewhere, and we didn't tell players at the edge.
