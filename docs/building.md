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

**Placing.** The new block replaces the one that was clicked if that is air, water or something that gives way,
such as short grass, or the other half of the same slab, and otherwise goes next to the face that was clicked. Its shape can't share space with any player, including the one placing it, or with a block that is falling. Both blocks are
always sent back, whether it worked or not. Everyone else within 16 blocks of it hears it.

**Telling others.** `Area.set` notes each change. Once a tick, before players take their turns, each section's
changes go to everyone who has that chunk: one block alone as Block Update, more as Section Blocks Update.

A network thread may have asked for a chunk that is still being packed. Changes to it wait there until it has
been sent (`Player.change` in `src/play.blood`), because the copy may be older than they are.

Anyone near who is in another area is told after all areas are done, since a player whose own chunk hasn't
loaded yet belongs to none.

**Saving.** A changed chunk is on disk within 10 seconds: see `docs/saving.md`.

## Which blocks

`src/item.blood` has the 788 blocks that can be placed. Placing anything else is refused, and the client takes its guess
back.

| Kind | How it is placed |
|---|---|
| Full blocks, also ice, slime, honey, soul sand, magma and copper | As they are |
| Logs, hay and other pillars, chains | Along the face that was clicked |
| Slabs | In the half that was clicked. A second one fills the block |
| Stairs | Turned as the player looks, in the half that was clicked. They make corners with stairs before or behind them |
| Fences, walls, panes, iron bars | Connected to what is around them. Walls also look at what is on top |
| Flowers, grass, ferns, mushrooms, carpets | Only on what holds them |
| Torches | On what was clicked, or else on whatever is near and closest to where the player looks |
| Ladders | On a wall, but not on the front of another ladder that was clicked |
| Lanterns | Standing or hanging, whichever the player looks towards |
| Amethyst buds | On the side that was clicked |
| Glow lichen, sculk veins | On the side the player looks at. More of the same adds sides |
| Candles, sea pickles, pink petals | More of the same go into the same block, up to 4 |
| Snow | In layers, up to 8. Another goes on top of what was clicked from above |
| Sunflowers, tall grass, small dripleaves | Two blocks high, so there must be room |
| Coral | Alive or dead. The kind that lies flat goes on walls too |
| Seagrass | Only in water that fills the block |
| Signs | Standing on a block, turned to the player, or on a wall |
| Hanging signs | Under a block, on one chain or two, or next to a block or between two. See below |
| Doors | Two blocks high, away from the player. The hinge goes beside full blocks, away from another door, or else to the side that was clicked |
| Trapdoors | On the side that was clicked, in that half, or turned to the player |
| Fence gates | Across the way the player looks, and lower between walls |
| TNT | As it is, and it is lit at once if there is power |
| String | As a tripwire, joined to string and hooks around it |
| Tripwire hooks | On the side of a block, facing away from it |
| Pistons | Facing the player, also from above and below |
| Levers, buttons | On what was clicked, or else on whatever is near and closest to where the player looks |
| Redstone dust | On what holds it, as a cross or joined to what is around it |
| Redstone torches | Like torches |
| Repeaters, comparators | Turned away from the player, on what holds them |
| Observers | Looking the way the player looks |
| Redstone lamps | Lit if there is power |
| Note blocks | With the instrument of what is below. Heads go on top if that is what was clicked |
| Pressure plates | On what holds them, or on fences |
| Daylight detectors, targets, copper bulbs | As they are |
| Beds | The foot where it was clicked, and the head beyond it |
| Cake | On anything solid |
| Rails | Along the way the player looks, until they join with others |
| Leaves | They know how far away a log is, and never wither |
| Huge mushrooms | Without skin where they touch their own kind |
| Glazed terracotta | Facing the player |
| Concrete powder | As concrete, in water or next to some |
| Grass, podzol, mycelium | Snowy under snow |

Slabs, stairs, fences, walls, panes, chains, grates, leaves and mangrove roots keep the water they are placed in, if it is
a source. How they fit together is in `src/fit.blood`.

**What holds what.** `src/facts.blood` says for each state what it can bear (`bears`), and for whatever stands or hangs
where its support is and what that must bear (`held` and `needs`). `fit.stays` puts these together. Neither lists any blocks in our
code: vanilla's own classes and tags decide.

**Tall plants.** Vanilla breaks the lower half first if a creative player digs the upper one. The upper half then breaks because of that,
so whoever did it hears that one too.

As in vanilla, a player can't take more of an item than fits in one slot, which the same file knows for every item.

`tools/BlockItems.java` prints the tables from vanilla's own registries. With vanilla's jar given its real
names (see `docs/ticking.md`) as `named.jar`, and its libraries in `libraries`:

```sh
CP=named.jar:$(find libraries -name '*.jar' | tr '\n' ':')
javac --release 21 -proc:none -cp "$CP" -d . tools/BlockItems.java && java -cp "$CP:." BlockItems
```

## Signs

`src/sign.blood` has what is on signs. A sign's words belong to its chunk (`Chunk.signs`), so they are copied, sent and saved with
it. Every sign block has an entry there, even a blank one, because clients only draw a sign once they were told what is on it.
`Area.set` adds and removes them.

**Writing.** Whoever places a sign may write on its front, and clicking on one opens the side they are on. Only one player
at a time can write on a sign, until they are done, leave, or are more than 9 blocks away. What anyone else sends for it is ignored. Codes that color text are
taken out. Lines are JSON, as in vanilla.

**Tools.** Dye colors one side and glow ink makes it glow, but only if something is written there and it changes anything. Ink
undoes the glowing. Honeycomb waxes the whole sign, and then nobody can change it. Whoever sneaks with anything in either hand
places that instead.

**Hanging signs.** Under a block that fills its lower side, a sign hangs on two chains and turns a quarter at a time. Under anything narrower, or if the
player sneaks, it hangs on one and turns freely. Next to a block it goes on a bar, across the way the player looks. Once it is there, that bar
needs nothing to hold on to.

`--game sign` plays with all of this, and `tools/saving.py` has vanilla read our signs and us read vanilla's. Java writes emoji in
files in a way of its own, which isn't UTF-8. We read that, and write them spelled out, as `\ud83d\ude00`, which means the same.

## Clicking

`src/click.blood` has the blocks that do something when a player clicks on them. Whoever sneaks with anything in either hand places that
instead. Adventure players can use all of these except cake.

| Block | What a click does |
|---|---|
| Doors, trapdoors, fence gates | They open and close, but not iron ones. A gate opens away from whoever opens it |
| Levers | Power goes on or off. Everyone hears it, also whoever did it |
| Buttons | They give power for 20 ticks if they are of stone, and for 30 if of wood |
| Repeaters, comparators | The delay goes up by one, or the comparator starts or stops subtracting |
| Redstone dust | A lone piece turns from a cross to a dot and back |
| Note blocks | One note higher, and it plays. Hitting one only plays it |
| Daylight detectors | They measure the dark instead, or the light again |
| Cake | One bite is gone, and after seven all of it. A candle goes on a whole one, and comes off with the first bite |
| TNT | Flint and steel or a fire charge lights it |
| Beds | From now on, the player comes back to life there. Nobody sleeps yet |

**Two halves.** A door is two blocks and so is a bed. When one half changes, the other sees that and follows, and it breaks if its other half is
gone (`click.follow`). That is why nothing here ever changes both. In creative mode the lower half of a door and the head of a bed go
first, as with tall plants.

**Beds are like signs to clients:** they only draw one if they were told that there is more to it, though there is nothing to say. We
store nothing for that, and look for beds when a chunk is sent or saved.

What power does to these blocks is in `docs/blocks.md`.

## Facts

What a block is like is never decided in the rules themselves. `src/facts.blood` says it for each of vanilla's 26,684
states: its shape, what it takes of light, how slippery it is, whether water gets in, which faces hold things, and so on. This
includes blocks nobody can place yet. States that are alike share an entry, so there are 1,331 of them, with 320
shapes. The table is part of the program, takes 2 bytes a state, and no memory of its own.

A shape is a grid of full and empty cells with uneven edges, as in vanilla, because its rounding depends on them. Two faces that
meet can together close a side, such as an upper and a lower slab's. That decides where light and water get through.
Light and water don't agree on the shape of everything, so each has its own.

`tools/Facts.java` prints the tables the same way as above. It also checks for every pair of shapes that our way to compare
faces says what vanilla says.

## Not like vanilla yet

- Every other block and item does nothing: chests and furnaces, saplings and crops, buckets, tools, spawn eggs, bone meal.
- Lily pads and frogspawn can't be placed, since those look for water along the player's eyes.
- Words with colors of their own, which only commands and other tools can put on a sign, can't be written over. In vanilla they can if they are plain otherwise.
- Clicking on a sign with a command in it doesn't run it.
- **Nobody sleeps.** At night a bed only says where someone comes back to life, and that is saved. By day it does all that vanilla's does.
- Nobody dies yet, so nobody comes back to life either.
- Candles can't be lit, and those lit in other worlds can only be put out by hand on a cake. The candle that comes off a cake is lost, since there are no items on the ground.
- Nobody is ever hungry, so only creative players eat cake.
- Arrows don't press wooden buttons. There are none.
- Pumpkins can't be carved, and copper can't be waxed or scraped, since tools do nothing.
- Only creative players can break anything, since survival needs mining times, drops and inventories.
- Extra data on an item, such as a name, a stored block state or its own stack size, is ignored.
- Dropping items does nothing.
- When a creative player changes a slot, vanilla sends the same item back (0x15). We don't. The client has it already.
- A client that says it stopped breaking a block gets no cracks removed for others. There are none yet.

## Comparing

Both worlds start the same. Pairs of
players take turns to break, place, swap and move, some of them at the top of the world. Everything they are told about blocks
must be the same and, at the end, so must both worlds.

Everyone has a few favorite blocks, since fences only show how they connect next to other fences.

On 2026-12-31, six games with every kind of block took 58,000 steps, got 189,000 answers and changed 6,200 blocks, with no
difference. One of them left 375 states of 142 kinds of block behind, and in another every write to disk took half a second.

With all that needs support and rails among it, eleven more had none either. Four of those were `--game rail`, in which everyone
lays rails and blocks of redstone on 5x5 blocks. The tool also compares how far rain falls in every chunk.

On the same day, four games of `--game sign` had no difference in 103,000 answers. It also noticed when we broke our rules on
purpose for which side is the front, who may write, and from how far. In an earlier one vanilla stood still for a moment and
nearly everything differed. The same game, played again, had no difference.

`--game use` is for everything in "Clicking". A few blocks stand close together, and players mostly click on those. On 2026-12-31 nine
games had no difference in 1.3 million answers. We then broke six small rules on purpose, one at a time. It noticed five, but not
that blocks beside the *upper* half of a door count for its hinge. Since then a third of its players build doors between full blocks,
and it notices that too. How high doors sound is random, so it only checks that this is in range.

Playing all the other games again with these blocks among the rest found one more: anything takes the place of a sculk vein, though
vanilla's list of what can be replaced leaves it out. Two games had stumbled on that, each at the same step every time.

Don't run these while the computer is busy with something else, such as compiling. A server that stands still for a second looks like a difference.

Once, all three of our servers went quiet at the same moment for about a second, just after they were built, and the games ended there. The same
games then ran without a difference. We didn't find out why. A slow disk alone doesn't do it.

Whether someone moving at that moment is near enough to hear a block depends on whose packet a server
reads first. The tool counts those apart.
