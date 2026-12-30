# Ticking

How the game loop works, and what vanilla 1.21 really does. Everything here was read from vanilla's own
code, not from memory.

## A tick

`src/tick.blood` does this 20 times a second:

1. `World.turn`: chunks that workers finished join the world, and abandoned ones leave it. This never
   happens at any other time, so a chunk can't appear in the middle of a tick and join two areas.
2. Every 20th tick, Update Time to everyone.
3. Split players by area, and run each area's part. Inside a part, players go in the order they joined.
4. Send what players must be told.
5. Until the next tick is due, handle what players do as it arrives, in order. This is also what vanilla
   does, so an answer doesn't wait for the next tick.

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
| Movement only, as it is now | 0.17 ms | - | 0.16 ms |
| 30 times the work, like mobs might be | 3.1 ms | 0.9 ms | 0.6 ms |

## Movement

The client decides where it goes. `src/mover.blood` checks each packet the way vanilla does:

- NaN coordinates, or a look direction that isn't finite: disconnect. Infinite coordinates are only
  clamped, to 30,000,000 across and 20,000,000 up.
- Nothing counts until the last teleport is confirmed. It is sent again after 20 ticks.
- **Too fast:** more than 10 blocks from where the tick began. With `n` packets this tick it is the
  square root of `100 n`, but from the sixth on `n` counts as 1 again.
- **Moved wrongly:** we try the same move with collisions, up or down first, then the longer of x and z.
  Ending more than a quarter block away across means going back, unless they were already stuck.
- **Inside something new:** ending in a block they weren't in before also means going back.
- **Floating:** more than 80 ticks with only air within about half a block below, without going down by
  at least 0.03125 in the last packet, disconnects them.

Quirks kept on purpose:

- The check on height differences is always true, so a wrong height is never a reason to send someone
  back. Clipping up or down through a thin floor works, as it does in vanilla.
- Whether someone starts swimming depends on where their eyes were one tick ago.

## Not like vanilla yet

- Vanilla also runs the player's own falling and drifting between packets, then keeps only the speed and
  whether they are on the ground. Speed raises the 10-block limit slightly, to 10.8 at most, at the end of
  a very long fall. We always count it as 0. Build it together with mob movement, which uses the same code.
- Falling through water in one long packet doesn't reset fall distance until the next tick. Nothing uses
  fall distance yet except sneaking.
- Every block that isn't air or water counts as a full cube (`src/block.blood`). That is true of what our
  terrain makes, but slabs, stairs, fences and most plants need real shapes before they can exist.
- There is no world border, no other entities to bump into, and no lava, ladders or cobwebs.
- A player who does more than 256 things between two ticks has the rest wait for the next tick.
- Keep Alives come every 10 seconds with 30 to answer. Vanilla uses 15 and 15.

## Reading vanilla's code

Mojang publishes the real names for each version: follow `server_mappings` in the version's file from
`https://piston-meta.mojang.com/mc/game/version_manifest_v2.json`. Use them with `javap -c` on the class
files inside `server.jar`. Keep both out of this repository. Running the server needs the owner to accept
Mojang's EULA first.
