# Items

What players carry, the inventory screen, what they wear, and what lies on the ground. Read from vanilla's own code
(`AbstractContainerMenu`, `InventoryMenu`, `Inventory`, `ItemEntity`, `BundleContents`), then checked against a real server.

## What an item is

A `Stack` is an item, how many of it, and whatever sets it apart from others of its kind: its name, its wear, its enchantments, what is
in it, and so on. Vanilla calls those components. There are 57 kinds, and we keep every one of them, known to our rules or not.

They are kept as bytes, the way packets have them, sorted and without what is usual for that item. So two items are alike if their bytes are, and a plain
item needs none. A client doesn't say how long a component is, so we have to know how each is built.
`FORMS` in `src/parts.blood` says so in a short notation of its own, and one reader goes by it for packets, files and commands.

What is usual for each item, such as how much of it fits in a slot or how long it lasts, is in `src/traits.blood`.

## The inventory screen

Clients work out by themselves what a click does, and tell us what they think changed. We do the same click here, compare, and
send only what they got wrong. If they clicked before they heard of an earlier change, they are sent everything.
`src/screen.blood` has every kind of click: taking, putting, halves, shift, number keys, dragging, double clicks, dropping, and
copying in creative mode. Bundles fill and empty by clicking too.

- **Never trust what a client says it has.** Its claims only decide what we send back. Creative players may make any item, as in vanilla, as long as it can be.
- Clicks wait for the tick, like everything else a player does. Changes go out at the end of it.
- Closing the screen puts what was on the mouse pointer or in the crafting grid back, or throws it if nothing fits.

## What is worn

Others are shown all six: both hands, and helmet to boots. What someone wears or holds also changes what they are able to do, such as
how fast they attack or how much armor they have. `Stack.boosts` works that out, including what enchantments add.

Whether two stacks look the same to others depends on everything about them, so damage to a sword is news as well.

## On the ground

An item that is thrown, or that `/give` finds no room for, is a `Falling`, like sand and TNT, with a `Lying` for what only items have. Everything happens in
vanilla's order:

1. Water pushes it, then gravity pulls it. In water it floats up slowly instead.
2. If it is inside of a block, it goes the shortest way out.
3. It moves. If it lies still, that is done only on every fourth tick.
4. Every other tick while it moves from block to block, and every 40th otherwise, it joins others like it nearby. The smaller
   stack goes to the bigger one, if all of it fits.
5. After five minutes it is gone.

Players pick up what is within a block of them, half a block up or down, once its delay is over: 2 seconds for what
somebody threw, half a second for the rest. Explosions, cactus and the void destroy items. A nether star survives explosions. Boxes and bundles that are
destroyed spill what was in them.

Quirks kept on purpose:

- Items slow down by the block a whole block below them, while everyone else goes by the one half a block below.
- An item that is given to someone also flies out of them for a moment. It is only for show.
- Something lying on pressure plates, tripwires and the like sets those off.

**Everyone must hear of a new item at once,** not when something else happens to be sent. Otherwise, what goes on in another area decides
whether players ever hear of one that is blown up in the same tick. `Part.meet_falling` and `Game.announce` do that.

## What it costs

Measured on the 28-CPU machine.

| What | Cost |
|---|---|
| 200 players with empty bags | 29 MB for the whole process |
| The same with 33 swords each | 30.5 MB, or about 5 KB for each player |
| The same, but each sword has a name and two enchantments | 36 MB, or about 35 KB for each player. Half of it is what we remember that the client knows |
| 2,000 items on the ground in one place, 20 players near | 15% of one CPU. Vanilla, tried once, took more than a minute for a single tick and shut itself down |
| One `/give @a` with 400 players who stand together | 0.6 s of CPU time and 15 MB while it is sent. Each of them sees all 400 items fly |

Items that lie still keep telling players their speed, about 1.5 times a second each, because gravity pulls at them between the ticks when they are moved.
Vanilla does the same. With 1,700 of them in one place and 400 players, that is most of what the server sends.

## Buckets

Clients send two things when someone clicks with a bucket: which block they clicked on, which does nothing, and that they used what they hold. The second doesn't say on what. Vanilla
works that out again, from where they stand and look, and so does `src/aim.blood`, step for step. Otherwise a player sees water where there is none, or the other way round.

- They aim at **outlines**, not at what stops them: grass and torches are in the way, for example. `facts.outline` has those, 2 bytes for each state. Flowers,
  bamboo and dripstone lean to some side by up to a quarter of a block, and which depends on where they are (`aim.lean`).
- An empty bucket also stops at water and lava, but only where it doesn't flow.
- Water goes into the block they aim at if that can hold some, and next to it otherwise. Grass and the like in its place break. Candles and campfires go out.
- Everyone else hears it, but not whoever did it, since their client made the sound already.
- In creative mode the bucket stays as it is, and they get a full one if they have none.
- Powder snow is placed like any block, and leaves a bucket.

Players share what happens to blocks with dispensers (`dispense.pour` and `dispense.scoop`). `tools/mine.py --part buckets --players 24` has people click among random blocks. On 2027-01-02, about
1,500 clicks on each server put the same water in the same places, with the same buckets left and the same sounds.

## Not like vanilla yet

- What is missing of crafting is in `docs/crafting.md`.
- Many items do nothing when used: hoes, bows, potions and more.
- Buckets of lava do nothing, since lava doesn't flow, and neither do those with something alive in them. Lava can be picked up.
- Nobody can fill a cauldron, or empty it.
- In vanilla, how high water is for whoever aims at it with a bucket is worked out once, at the first water anyone aims at, and then holds for all water until the
  server stops: a whole block if that one had water on top, and 8/9 of one otherwise. Here it is always 8/9. Food, armor and shields do, see `docs/combat.md`.
- Tools, weapons, armor and shields wear out. `docs/mining.md` and `docs/combat.md` have how.
- What is in chests and the like is in `docs/storage.md`, with what is missing there.
- Of the data of an item, a block that is placed gets what it holds, its name and its lock. A stored block state has no effect.
- Items on the ground can't burn, since there are no fire and no lava. Cobwebs don't hold them.
- When a component is typed wrong, the error doesn't say what is wrong with it, only that it is. Enchantments and such must be given by name.
- `/clear` takes the name of an item, but no tag and no `[...]`.
- Once a world was saved, rules for what an item can break or be placed on that look at NBT are kept as we have them, not in vanilla's order.
- A click that vanilla fails at halfway, such as swapping with a slot outside of the screen, does nothing here. There it logs an error, and the player hears of no changes until
  they click again. No client sends one.

## Comparing

```sh
python3 tools/bags.py 25565 25566 25601 25602 anything --steps 250           # ours with RCON on port 25566 and the same password
python3 tools/bags.py 25565 25566 25601 25602 anything --steps 15 --catch
python3 tools/drops.py ./bloodcraft VANILLA_FOLDER server.jar --seed 1        # starts its own servers, one minute
```

`bags.py` has players click, drag, swap, drop and copy at random, with claims that are often wrong, and gives and takes items meanwhile. Every packet about
their own screen must be the same in the same order, and so must what others see and hear. With `--catch` they throw things at a
wall and pick them up again.

`drops.py` has vanilla build 36 small scenes with water, ice, slime, honey, plates and pistons, and put items and TNT in them while time stands still.
Then ours and two vanilla servers go on from the same saved world. What the two vanillas don't agree on is up to chance and isn't compared. Now and then they agree by chance, so
only what differs twice with the same seed is a mistake.

On 2027-01-01, 60 players did about 12,000 things on their screens with no difference, and after throwing things 900 times everyone had the same
in the same slots. Of 432 scenes, about 250 were certain, and none differed twice.

## The tables

With `CP` set as `docs/building.md` says:

```sh
javac --release 21 -proc:none -cp "$CP" -d . tools/Traits.java && java -cp "$CP:." Traits   # the end of src/traits.blood
python3 tools/tags.py 25601 > src/tags.blood                                                # tags of items and the like, from a running vanilla
python3 tools/parts.py 25601 25602 anything VANILLA/world                                   # for src/parts_tests.blood: every kind of component
```
