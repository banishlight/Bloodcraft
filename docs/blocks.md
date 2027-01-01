# What blocks do by themselves

Water flows, sand falls, grass spreads and withers, concrete powder hardens, ice melts, copper ages, soul sand makes bubbles, and blocks react to what changes
next to them. All of it was read from vanilla 1.21's own code and is compared with a real vanilla server. The
rules are in `src/react.blood`, `src/water.blood` and `src/falling.blood`.

## In a tick

Each area does this, in vanilla's order:

1. What was scheduled for blocks: repeaters and torches turn, sand starts to fall, bubbles rise, leaves look for a log.
2. What was scheduled for water: it flows.
3. Random ticks: grass, ice, snow, leaves, copper, mushrooms, amethyst and nylium.
4. Note blocks play, and pistons go out or in.
5. Everyone hears what started falling, then of blocks that changed, then of each other.
6. Blocks in the air fall a bit further, and maybe land.
7. What pistons move goes on by half a block, and pushes whoever is in the way. Hoppers carry items, and shulker boxes open further. Once a second, daylight detectors look at the sky. Each of these has its turn in the order in which they came.
8. Players have their turn, and step on pressure plates.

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

`src/power.blood` says how much power there is at a block, from 0 to 15. Each block gives power to what is next to it (`given`), and some
give it to a full block so strongly that it passes it on (`driven`): a lever to the block that holds it, a repeater to the one in
front, a torch to the one above. Blocks of redstone give none through others, and glass lets none through.

Nothing remembers whether it has power except in how it looks. A door, trapdoor or gate that hears of a change next to it asks again, and only acts if the
answer differs from how it looks. So one opened by hand stays open until its power changes, and one that has power can be closed by
hand. Doors ask for both halves, and don't listen to their own kind.

Levers and buttons tell everything around them, and around the block that holds them. That is how a door on the other side of a block
hears of it. They do that too when they are taken away while on.

`src/click.blood` has what these blocks do. `docs/building.md` has what players do with them.

## Redstone

`src/dust.blood` has dust, and `src/redstone.blood` the rest.

**Dust** loses 1 with each block. When its power changes, it tells the six blocks around it and all around those, and each piece of dust among them
works out its own. So a long line changes one piece at a time, most of them several times over, and everything along it hears of every step. That is slow, but
machines depend on it, so don't make it smarter. The order in which it tells them depends on where in the world it is: vanilla keeps those seven places in
a Java `HashSet`. `in_order` puts them in the same order.

**Torches** go off 2 ticks after their block gets power. One that has gone off 8 times within 60 ticks burns out, and looks again after 160. Each area remembers that (`Area.worn`).

**Repeaters** wait 2 to 8 ticks, and make short pulses as long as that. One with power from another at its side stays as it is. **Comparators** wait 2. Their power isn't part
of how they look, so the chunk keeps it (`Area.output`). They read whatever `reads` in the facts says, also through one full block: cake, composters, cauldrons, bulbs and so on.

**Observers** give a pulse of 2 ticks when what they look at changes. **Lamps** go on at once and off after 4 ticks. **Copper bulbs** change each time power comes.

**Note blocks** sound like what is below them, or like a head on top. They play at the end of the tick (`run_doings`), and only once however often they were told to.

**Pressure plates** feel whoever moves on to them, and falling blocks if they are of wood or count. They look again after 20 ticks, or 10 if they count, for as long as something is on them.

**Daylight detectors** look every 20 ticks of the world. A click turns one around.

## Pistons

`src/piston.blood` has pistons, their heads and blocks on the move.

**When.** A piston looks for power whenever it is placed or hears of a change: on its sides and back, and also next to the block above it, which it only
notices once something makes it look. It doesn't act at once. It asks for its turn at the end of the tick (`redstone.plan`), where blocks go one
after another, those that are only asked for meanwhile too. By then the power may be gone, and then nothing happens.

**What moves.** `plan` works out what goes along: up to 12 blocks in a line, and with slime or honey whatever sticks to them, but those two don't stick to
each other, and nothing sticks to glazed terracotta. Each block has a `push` in the facts: it moves, breaks, stays, or can only be pushed. If anything is in the way that
stays, nothing moves at all. Blocks that a move leaves behind hear of it in the order of a Java `HashMap`, which `in_order` repeats.

**On the move.** Every block that moves turns into a `MOVING_PISTON` where it is going, with a `Moving` in its area that knows what it was. That takes
2 ticks of half a block each, and in the third it becomes a block again, if it can be there. Until then clients draw it by themselves: they are told only that the
piston acts, and the same piston on their side does the rest.

**Short pulses.** A sticky piston that loses its power while its block is still on the way lets go of it, and the block arrives at once. Machines rely on that.

**Who is in the way** gets pushed, a hundredth of a block further than the block goes, and at most 0.51 in a tick however many blocks push. Whoever stands on honey rides along.
Slime throws sand. Players are left alone by it, since their own client does that. All players near something on the move are copied out for that time and written back after
(`Pushed`), as an area's blocks and players can't be changed at the same time.

**Their shape.** Vanilla makes a new one from as few boxes as it can for each block on the move, and who is inside a block can stand on the edges between those. So
`Made` in `src/physics.blood` makes them the same way, each time someone is near. We first moved the usual shape along, and someone in a cauldron was lifted half a block.

**What blocks can hold on to** comes from `piston.kind`, not from `facts.of`, since a block on the move can already hold some things.

`react.set_as` tells what kind of change it is, as vanilla's flags do: `LOUD` if neighbours hear of it, `HUSHED` if clients don't, and `CARRIED` if a piston did it. Most blocks that
are carried off skip what they do when they are broken. Observers don't.

## TNT

`src/blast.blood` has TNT as a block and its explosions, and `src/falling.blood` what it is while it burns.

**Lighting it.** Power does, and so do flint and steel, fire charges, and other TNT that goes off. The block is gone at once and a thing takes its place, in the same list as falling sand, since
those act in the order they appeared. It hops a bit in a random direction, burns for 80 ticks, and can be pushed, by water too. Lit by other TNT it burns for 10 to 29.
Clients hear how long is left each tick, because vanilla tells them.

**Going off.** 1,352 rays leave the middle, each with a strength of its own, and lose some in every 0.3 blocks of whatever they meet. What they still reach is gone. How much each block takes is `blast` in the facts. Before any
block goes, everything near is pushed: players, sand and other TNT. How far depends on how much of them can be seen from the middle. Then blocks go in random order, and those next to
them react to each.

**Who hears of it:** everyone within 64 blocks, each with how they are pushed themselves, since their own client does that. Those who fly in creative mode aren't told, and we think they moved until they say otherwise, as
vanilla does.

**Call `Part.meet_falling` after anything that may light TNT.** It gives new things their numbers and tells those who see them. Then it sends what was heard.

**Nothing may depend on what goes off elsewhere.** What is waiting for a player is sent early only if they see the explosion, and sounds go out right after what made them. Before that, TNT in one place changed the
order of what players heard in another, and our test with many threads found it.

## Tripwires

`src/tripwire.blood` has string and the hooks it goes between. Two hooks that face each other, up to 41 blocks apart with nothing but string between them, attach, and power what holds them while anyone or
anything is in the string.

**Who is in it** is checked when they move in, and then every 10 ticks. Attached string is thin and a bit off the ground, other string half a block high. Everyone in the area counts, so all of them must be there when one moves:
`Chunk.has_plates` sees to that, for pressure plates too.

**It comes back.** String that is taken away pulls once. Then the hooks let go of each other, and with that vanilla puts every string back as it was, without looking whether it is still there. With shears it comes back
too, marked as cut: it then attaches again and never feels anyone. A comparison with vanilla shows all of this, so it must stay.

## Scheduled ticks

Water and bubbles wait 5 ticks, sand 2, leaves 1, soul sand and magma 20, and pressed buttons 20 or 30. `src/later.blood` keeps what is waiting, in each chunk that has any. The same
thing never waits twice in one place, and something only happens if the kind of block it was meant for is still
there, in any state.

Things due in the same tick happen in the order they were scheduled, across chunks too. Repeaters and comparators go before all others, and some of them
before others (`Due.rank`), so that a repeater that leads into another turns first. Those that were saved go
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
| 16 clocks that turn 64 dust each on or off every other tick, in one place | 43% of one CPU. Vanilla takes 52% | |
| 128 sticky pistons that each push two blocks out and pull one back all the time | 11% of one CPU. Vanilla takes 27 to 34% | |
| 864 TNT in four piles that set each other off | 0.9 s of CPU time in all, over in 1.9 s. Vanilla takes 5 s and falls behind, so it needs 3.7 | |
| Memory for a chunk where nothing waits | 20 bytes | |

## Not like vanilla yet

- Whatever breaks or loses its support drops nothing. Only sand that lands where it can't be a block does.
- Mushrooms go by the light there is now. Vanilla's lags behind by up to a tick.
- Explosions drop nothing and hurt only items, and hitting TNT does nothing more than break it. Flint and steel don't wear out and fire charges aren't used up, even in survival mode.
- No fire, so nothing but TNT can be lit, and no lit arrows to do it.
- No crafters, lecterns, sculk sensors or lightning rods yet. They can't be placed, and do nothing in worlds that have them. `docs/storage.md` says what is missing of chests, hoppers and dispensers.
- Nothing hits targets, and players' heads on note blocks make no sound.
- A composter that is put there with 7 layers, by a command, doesn't get its eighth. Nothing else fills one yet.
- Torches remember how often they went off per area. Vanilla does per world, which comes to the same.
- Detector rails detect nothing, since there are no minecarts.
- While a block that isn't a full one moves, nothing can hold on to it. In vanilla some sides of a few can for a tick.
- Nobody gets stuck in powder snow, so pistons push those in it less far than in vanilla.
- A piston that had power but hadn't moved yet when the server stopped stays as it is. Vanilla forgets that too.
- Vanilla goes through the 65,536 things due first and leaves the rest for the next tick. We do all of them.
- A cactus that can't stand where it is stays, since none can be placed.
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

`--game redstone` has players build small circuits, use them, and walk over pressure plates. On 2027-01-01 its last three games,
with 24,800 steps, had no difference. In an earlier one the tool's own visitor had pressed a plate in only one of the two worlds.

`tools/circuits.py` goes further. It fills spaces of 8x8x3 blocks at random with dust and a few other kinds of block, puts power in three places and takes it away again, and
compares every change tick by tick, and every sound. It also compares daylight detectors under random roofs at all times of day. On 2027-01-01, 864
circuits changed 55,000 blocks with no difference. Those that never come to rest are only compared until they turn out to be such.

We then broke rules on purpose, one at a time. It noticed when dust told its neighbours in another order, when repeaters had no turn of their own,
when repeaters lost short pulses, when comparators took equal power at the side for too much, and when lamps went off a tick early. It didn't notice when only repeaters that lead
into others lost their turn, when only comparators did, or when observers looked again while on. Those three rest on reading vanilla's code.

**Pistons** are in two of three of those circuits, sticky or not, with slime, honey, sand and observers. On 2027-01-01, 1,200 circuits in which pistons moved at least 3,700 times had no
difference that came back. With a limit of 13 blocks instead of 12, or slime looking for what sticks to it in another order, it found some within 48 circuits. It never noticed when places left behind heard
of it in another order, so a unit test compares that with what Java printed.

`tools/shoves.py` stands players on, in and next to what pistons move, at random, and compares where each server says they are when they leave, to the last digit. On 2027-01-01 that was the same for
all of 1,584 players, 709 of whom got pushed. Someone in the air falls a bit further each tick before they are put back, so some of them end in one of several places, in
vanilla too. Those are tried again with other delays, and count only if the two servers never agree.

**Tripwires** are in two of five circuits, with sand that falls through them, and in all of them with `--strings`. On 2027-01-01, 336 such circuits and 192 others had no difference. In
`--game string` players put them up themselves, walk in and out, and cut them. 60 players got 109,500 answers and no difference. It first found that whoever stood still didn't hear
it, and wasn't counted. String looks again after exactly 10 ticks, so nobody comes or goes about then, or one late tick would change what happens.

**TNT** has `tools/blasts.py`, since explosions are random. It sets off 16 copies of the same scene at once, several times, and compares how often each block goes, how long everything burns, what clients are told, and
how players are pushed, which isn't random. On 2027-01-01 none of 17 scenes differed, one of which was played 2,400 times. `blast_tests.blood` is stricter: given the same random numbers,
12 explosions must take exactly the blocks that vanilla's own class takes, and push exactly as far.

`--game grass` compares speeds, since what grass does is random. In three worlds, about as much had grown back
and withered as in vanilla after every 5 seconds, and the number of covered blocks that never wither was the
same. Ice, snow, leaves, copper, amethyst, nylium, mushrooms and dying coral aren't compared, only read and tested on our side. This was by day. At night only our own tests check how much light there is.

`tools/saving.py` stops ours while sand is falling and TNT burns, and vanilla must let it land in the same places. It also
leaves 6,900 things waiting in vanilla, most of them water around odd blocks, and ours must bring them to the
same end.
