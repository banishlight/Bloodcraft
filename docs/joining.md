# Next milestone: a player stands in the world

Goal: an unmodified 1.21 or 1.21.1 client joins in offline mode, lands on the terrain and stays
connected for ten minutes.

**Done:** the whole sequence below, tested with `tools/ping.py` but not yet with a real client. Chunks
also go in batches, which the table leaves out: Batch Start (0x0D), up to 32 chunks, Batch Finished
(0x0C, VarInt count). The next batch waits for the client's Batch Received (0x08, a float).

Packet IDs and layouts below were read from McCPP's source. Check anything surprising against `docs/network-protocol.md` in McCPP. Numbers are big-endian.

## Sequence

"In" is from the client, "out" is from the server.

| # | Phase | Dir | ID | Packet |
|---|---|---|---|---|
| 1 | Login | in | 0x00 | Login Start: name, UUID |
| 2 | Login | out | 0x02 | Login Success: UUID, name, 0 properties, strict error handling `false` |
| 3 | Login | in | 0x03 | Login Acknowledged. The phase is now Configuration |
| 4 | Config | in | 0x00 | Client Information: locale, view distance (byte), ... |
| 5 | Config | out | 0x0E | Known Packs: `minecraft`, `core`, version |
| 6 | Config | in | 0x07 | Known Packs reply |
| 7 | Config | out | 0x07 | Registry Data, one packet per registry |
| 8 | Config | out | 0x0D | Update Tags. McCPP needs the `minecraft:fluid` tags for lava to look right |
| 9 | Config | out | 0x03 | Finish Configuration |
| 10 | Config | in | 0x03 | Acknowledge Finish. The phase is now Play |
| 11 | Play | out | 0x2B | Login (play) |
| 12 | Play | out | 0x56 | Default Spawn Position |
| 13 | Play | out | 0x40 | Synchronize Player Position |
| 14 | Play | out | 0x22 | Game Event 13, value 0.0: wait for chunks |
| 15 | Play | out | 0x54 | Center Chunk: VarInt x, VarInt z |
| 16 | Play | out | 0x27 | Chunk Data, nearest first |
| 17 | Play | in | 0x00 | Confirm Teleportation |
| 18 | Play | both | out 0x26, in 0x18 | Keep Alive: a long, echoed back. The client gives up without it |

Between steps 10 and 11 the server looks up where the player was and what they had (`docs/saving.md`), and reads nothing
more from them until it knows. It also sends the slot they hold (0x53) and what they carry (0x13).

Movement arrives as 0x1A (position), 0x1B (position and rotation) and 0x1C (rotation). Ignore other
Play packets for now, rather than disconnecting. The client also sends plugin messages (0x02) during
Configuration.

Set Compression (0x03, VarInt 256) goes out just before step 2, and every packet after it uses the
compressed format. McCPP is online-mode only: it sends an Encryption Request after step 1. Offline mode
skips that. Vanilla ignores the UUID the client sends in offline mode and derives a version 3 UUID
from the MD5 of `OfflinePlayer:NAME`. `std.crypto` has MD5.

## Registry data

`src/registry.blood` sends names only, and the client fills in the contents from its own files. That
relies on both sides agreeing on a known pack in step 6. Its version should have to match the client's
exactly, so step 5 offers both `1.21` and `1.21.1`, and the client answers with the one it has. The
names come from the 1.21 `server.jar`. That 1.21.1 has the same ones is assumed, not checked.

**If a real client refuses this**, fall back to sending full NBT. McCPP does that, extracted from a
vanilla `server.jar` the user supplies. It is known to work, but needs a zip reader, a JSON-to-NBT
converter and that file. Don't commit Mojang's files.

**`enchantment` is left out on purpose.** Vanilla 1.21 syncs it (checked in `server.jar`), but its
entries refer to item tags, which we don't send. McCPP leaves it out too and real clients accept that.
Add it, with the item tags, when items can be enchanted.

Order matters: Login (play) and chunks refer to dimension types and biomes by their position in the
list that was sent.

## Chunk Data body

1. Chunk x and z, as ints
2. Heightmaps as network NBT (the root has no name): `MOTION_BLOCKING`, a long array of 37. Each
   column is 9 bits, 7 per long, never split across longs, at index `z * 16 + x`. The value is
   `top_y + 64 + 1`
3. VarInt byte length of the section data, then 24 sections, bottom first. Each one has:
   - non-air block count, as a short
   - blocks: a paletted container
   - biomes: `0`, VarInt biome, VarInt `0`
4. VarInt number of block entities: `0`
5. Light masks: sky, block, empty sky, empty block. Each is a VarInt count of longs, then the longs.
   There are 26 sections: one below the world, the 24 real ones and one above
6. Sky arrays, then block arrays: a VarInt count, then VarInt `2048` and 2048 bytes for each

**Paletted container.** One kind of block: `0`, VarInt state, VarInt `0`. That last zero is required.
Otherwise: bits per block, VarInt palette length, the palette as VarInts, VarInt number of longs, then
the longs.

**This is where our storage pays off.** `chunk.blood` already packs cells from the low bit up in
`y, z, x` order, as the protocol does. So:

| Stored bits | On the wire |
|---|---|
| Uniform | Single value |
| 1 or 2 | Widen to 4, the protocol's minimum |
| 4 or 8 | Send the stored words as they are |
| 16 | No palette: 15 bits per block, 4 per long |

Until light is built, send full sky light (`0xFF`) for all 26 sections so the world isn't black.

**Light is most of the packet**, 53 KB of 64 KB, but it is all `0xFF` and compresses to almost nothing.
Real light won't, so measure again when it is built.

## Threads

- A network thread owns the player's connection and state.
- On joining or crossing a chunk border, it queues the missing chunks for the workers, nearest first.
- A worker generates the chunk if needed, encodes the packet, and sends the finished bytes back to
  the network thread that asked. That thread must be woken from `Poll.wait`: look at `std.sys.Waker`.
- Cap the chunks in flight per player, so one player can't fill the queue or a slow client's `tx`.
- An encoded chunk is the same for everyone. Consider sharing the bytes between players, but measure
  what that costs in memory first.

## Order of work

1. ~~Login and Configuration in `session.blood`, with per-phase frame and time limits~~ Done
2. ~~NBT writer, only what heightmaps need~~ Done, inside the encoder
3. ~~Chunk encoder, with a test that decodes the bytes and compares every block~~ Done: `src/encode.blood`
4. ~~Play phase with the spawn chunks sent straight from the network thread~~ Done, with Keep Alive.
   **Try a real client here**
5. ~~Move encoding to the workers~~ Done: `src/work.blood`
6. ~~Movement (now checked: see `ticking.md`), and loading and unloading chunks (unload is 0x21: **z, then x**)~~ Done
7. ~~Extend `tools/ping.py` to decode chunks~~ Done

## Mistakes already found in McCPP

- It decides whether an incoming packet is compressed from the compressed size. Use the data-length
  field: `0` means uncompressed, and anything else is the decompressed size.
- `deserializeString` trusted the client's length and read past the buffer.
- The status ping reads the number little-endian and writes it big-endian. Echo the bytes instead.
