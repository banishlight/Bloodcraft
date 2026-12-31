# What blocks do by themselves

Water flows, sand falls, grass spreads and withers, concrete powder hardens, ice melts, copper ages, soul sand makes bubbles, and blocks react to what changes
next to them. All of it was read from vanilla 1.21's own code and is compared with a real vanilla server. The
rules are in `src/react.blood`, `src/water.blood` and `src/falling.blood`.

## In a tick

Each area does this, in vanilla's order:

1. What was scheduled for blocks: sand starts to fall, bubbles rise, leaves look for a log.
2. What was scheduled for water: it flows.
3. Random ticks: grass, ice, snow, leaves, copper, mushrooms, amethyst and nylium.
4. Everyone hears what started falling, then of blocks that changed, then of each other.
5. Blocks in the air fall a bit further, and maybe land.
6. Players have their turn.

What players do comes between ticks, and is told to neighbours at once. Whatever that causes waits for its tick.

## Reactions

`react.set` is vanilla's `setBlock`. The new block does what it does on arrival, the six blocks around it hear
that something changed, and then they see what it looks like now. Those two go around in different orders.
Updates that cause more updates go before what was already waiting, but in the order they came up (`Updates`).
The order decides which way water flows, so don't tidy it up.

A block that changes because of what it sees, such as a fence that connects, shows that to its neighbours, but they don't
hear of it. One that can't stay breaks, with particles and sound for everyone near (`Area.heard`), and that they do hear.

`Area.set` only changes the block. Use it for nothing but worlds that are being made, and tests.

**Support.** Something that stands or hangs looks only at the block that holds it, and only when that one changes. Coral, mushrooms and a few others look
whenever anything next to them does. Candles look only when they are placed, so they float once their floor is gone. Lichen
loses one side at a time. Snow of more than one layer doesn't give way to blocks, yet sand falls through it.

## Rails

`src/rail.blood` follows vanilla step by step, because rails change each other while they are being placed. Two things are easy to get wrong:

- What a rail hears is which block *was* there. A block of redstone put into air therefore doesn't turn a crossing of
  three rails, but taking it away does.
- A rail that turned while `react.set` placed it has already told everyone, so `react.set` stops there.

Powered and activator rails carry power for eight more rails.

## Power

`src/power.blood` says whether there is power at a block. It comes from a block of redstone, a lever, a button or a detector rail next to it. It also
comes through a full block, but only from whatever holds on to that block. Blocks of redstone give none through others, and glass lets none
through.

Nothing remembers whether it has power except in how it looks. A door, trapdoor or gate that hears of a change next to it asks again, and only acts if the
answer differs from how it looks. So one opened by hand stays open until its power changes, and one that has power can be closed by
hand. Doors ask for both halves, and don't listen to their own kind.

Levers and buttons tell everything around them, and around the block that holds them. That is how a door on the other side of a block
hears of it. They do that too when they are taken away while on.

`src/click.blood` has what these blocks do. `docs/building.md` has what players do with them.

## Scheduled ticks

Water and bubbles wait 5 ticks, sand 2, leaves 1, soul sand and magma 20, and pressed buttons 20 or 30. `src/later.blood` keeps what is waiting, in each chunk that has any. The same
thing never waits twice in one place, and something only happens if the kind of block it was meant for is still
there, in any state.

Things due in the same tick happen in the order they were scheduled, across chunks too. Those that were saved go
first, in the order of vanilla's file. That is the order Java's `PriorityQueue` happens to have them in, so
`Queue` moves them around just as Java does. A test compares it with what Java printed.

**Only near players.** As in vanilla, things happen up to 11 chunks from a player and blocks fall up to 10
chunks from one, or within 2 and 1 chunks of 0, 0 without anyone. Grass needs a player within 128 blocks.
Elsewhere everything waits, however long that takes. The eight chunks around must be loaded too
(`Area.is_ready`), since water and updates reach into them.

## Water in blocks

Slabs, stairs, fences and others can hold a source. It flows out where their shape leaves a side open, and water gets in the
same way, but only a source stays. Whether two shapes close a side is in `src/facts.blood`.

Above soul sand, water turns to bubbles that lift, and above magma to ones that pull down, up to the first block that isn't a
source.

## Falling blocks

Sand in the air is not a block but a thing with a number of its own. Clients are told where it starts, move it
by themselves, and hear of it again once a second and when it is gone. Players' numbers go up from the bottom
and these go down from the top. Areas share one counter for them, so those numbers are the one thing that
threads can change. `tick_tests.blood` allows for that.

## Grass

It withers under anything that takes all light, or under full water. It spreads to dirt nearby if the light
above it is at least 9. We store no light (`docs/light.md`), so `is_bright` works it out when it matters: light loses at least 1
with each block, so it can't have come from more than 6 blocks away.

Each area remembers which sections may have grass, or anything else that changes at random (`restless`), at 4 bytes a chunk. Looking through every chunk each
tick took 1.4% of a CPU for one player, and now it takes 0.5%.

## Ice, snow, leaves, copper and what grows

Ice melts when blocks around it, not the sky, light it with 11 or more. Leaves that are 7 from a log wither, unless a player placed them. Copper ages a
step at a time, sooner among older copper and never near younger. Snow melts like ice. Amethyst grows on all sides of a budding block, mushrooms spread until five are near, and
nylium turns to netherrack in the dark. Grass lives under one layer of snow, but not under more.

Coral that has no water next to it dies after 60 to 99 ticks. That is scheduled, not random, except for how long it takes.
 As with grass, `--random-ticks` sets how fast.

`--random-ticks` is vanilla's `randomTickSpeed`, 3 unless you say otherwise.

## What it costs

| Measured on 28 CPUs | One thread | Many |
|---|---|---|
| Water and sand let loose in 16 places, one tick | 4.4 ms | 1.3 ms |
| One player standing in a grassy world | 0.5% of one CPU | |
| Memory for a chunk where nothing waits | 20 bytes | |

## Not like vanilla yet

- Sand that lands where it can't be a block, such as on a torch, vanishes. Vanilla drops an item, and we have
  none.
- Whatever loses its support drops nothing either.
- Mushrooms go by the light there is now. Vanilla's lags behind by up to a tick.
- Power comes from nothing else yet: no redstone dust, torches, repeaters or pressure plates.
- Detector rails detect nothing, since there are no minecarts.
- Vanilla goes through the 65,536 things due first and leaves the rest for the next tick. We do all of them.
- Magma hurts nobody. Honey and bubbles make no particles, and sliding down honey no sound.
- Leaves that wither drop nothing.
- No lava, so no obsidian, and no buckets. Only blocks in `src/item.blood`, water, and what our terrain makes do
  anything. In worlds with others, those stay as they are, and what was scheduled for them is dropped.
- Nothing is hurt by falling blocks.
- Falling blocks are saved in their chunk. Vanilla reads them from there, but keeps its own in other files,
  which we don't read.

## Comparing

`tools/compare.py --game flow` has players dig along the shore and drop sand, gravel and powder. Every block,
and everything about what falls, must be told on the same tick by both servers, and both worlds must be the same
once all is at rest. On 2026-12-31 eight games in a row had no difference at all. Their players got 277,000
answers, and saw a block fall 21,000 times. With slabs, fences and the rest
among it, three more games the same day had none either.

Players who share a shore take turns. If two change the same place in the same tick, which goes first depends on
whose packet arrives first, on vanilla too. We first took that for a bug.

`--game grass` compares speeds, since what grass does is random. In three worlds, about as much had grown back
and withered as in vanilla after every 5 seconds, and the number of covered blocks that never wither was the
same. Ice, snow, leaves, copper, amethyst, nylium, mushrooms and dying coral aren't compared, only read and tested on our side. This was by day. At night only our own tests check how much light there is.

`tools/saving.py` stops ours while sand is falling, and vanilla must let it land in the same places. It also
leaves 6,900 things waiting in vanilla, most of them water around odd blocks, and ours must bring them to the
same end.
