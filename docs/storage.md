# Storage

Chests, trapped chests, ender chests, barrels, shulker boxes, hoppers, droppers and dispensers. Read from vanilla's own code (`HopperBlockEntity`, `DispenserBlock`,
`DispenseItemBehavior`, `ChestBlock`, `ContainerOpenersCounter`, `ShulkerBoxBlockEntity`), then checked against a real server.

## Where things are

What a block holds is a `Hold`, kept in a list next to its chunk, sorted by place. It lists what is in the slots up to the last that isn't empty, so an empty chest takes
64 bytes. `Area.put_held` and the like change one, but use a `Store` from `hold.behind`. It makes two chests one, and has comparators and viewers notice.

| File | Does |
|---|---|
| `src/hold.blood` | What is in a block, two chests as one, how full it is, shulker boxes as items, and how files have it |
| `src/hopper.blood` | Hoppers, and how items go from one block into another |
| `src/dispense.blood` | Droppers, dispensers, and what each item does when it comes out |
| `src/window.blood` | What players see of one: opening, clicking, closing |
| `src/lid.blood` | How many look into something: lids, sounds, the power of trapped chests, and shulker boxes that open and push |

## Hoppers

A hopper that is ready gives one item to what it leads to, then takes one from above, and rests for 8 ticks if it did either. Machines count on details that look like
accidents, and all of these are kept:

- Each hopper has its turn in every tick, in the order in which they came (`Hold.turn`), along with pistons and daylight detectors.
- One that was empty and gets something from another hopper rests for 8 ticks, or for 7 if it already had its turn. So the order doesn't change how fast a line of hoppers is.
- To find out whether an item fits below, a chest gives it away and takes it back. A comparator next to it sees that.
- It takes all of what lies above it at once, but only one item at a time out of a chest.
- An item that moves within a hopper's own block is taken at once, without waiting for the hopper's turn.
- A full block above keeps it from taking items that lie there, except for bee nests and hives.

## Droppers and dispensers

They go off 4 ticks after they get power, and feel power at the block above them too. They pick a slot at random, each that isn't empty as likely as the others.

Dispensers can light, pour and scoop, put on armor, place shulker boxes and pumpkins, light TNT, fill bottles, charge anchors, wax copper and turn dirt to mud. Whatever
else there is, they throw out. What needs something we don't have yet stays inside, with the sound of an empty one. `NOT_YET` in `src/dispense.blood` lists it.

## Looking into them

`window.click` lends the screen a copy of what is in the block, lets it do the click, and then does the same with the block. So a screen never owns what others see too. At the end
of each tick everyone who looks into something is told what changed in it, if `Hold.news` says that anything did.

A window closes when its block is gone or its player is too far away. Someone whom a command moved may have left theirs in another area, so `Game.close_afar` closes it
between areas' turns, as with signs.

A lid opens for the first who looks and closes after the last. Spectators don't count. Every 5 ticks it is counted anew who still does.

## Comparing

```sh
python3 tools/stores.py ./bloodcraft VANILLA_FOLDER server.jar --seed 1                       # one minute, starts its own servers
python3 tools/bags.py 25565 25566 25601 25602 anything --steps 250 --stores                   # clicks in chests, two players in each
```

`stores.py` has vanilla build 36 random machines of hoppers, chests, droppers and redstone, which ours and two vanilla servers then go on with from the same saved world. `/tick freeze`
and `/tick step` make that exactly the same number of ticks, and a clock of observers next to each machine tells in which tick something happened. Every
block change must come in the same tick, and everything must end up in the same slot. What the two vanillas don't agree on is up to chance. Droppers and dispensers are only in every
other machine, since they choose at random.

On 2027-01-01, 216 machines told the same story to the tick. Of the 200 in which both vanillas agreed on what was where in the end, 197 were the same in ours, and the other three had droppers in them.

It found one mistake: items that were made with no health at all were gone at once here, but vanilla only looks at it when something hurts them.

`bags.py --stores` has every two neighbours open and click in the same eight chests and the like, and compares everything each is told, sees and hears. Eight of nine runs of 260
steps with 16 players had no difference. The ninth had one that comes and goes when it is repeated: when someone becomes a spectator, a chest only notices the next time it counts,
and that can be just before or just after someone else opens it. It found one mistake:

A player only has one ender chest open as far as vanilla is concerned. Whoever clicks on one twice before they hear of the first closes the second in its place, so the first counts
them for a moment more, and the second can have fewer than none looking into it. Their window then belongs to no block, and stays open wherever they go (`Window.loose`).

## Cost

A full chest takes about 0.6 KB of memory. An empty hopper takes about 1 µs of every tick, and vanilla's takes as long. Areas run at the same time, so hoppers in different places
don't add up.

## Not like vanilla yet

- A comparator next to stacks larger than they can be, which only commands make, reads 15 at most. In vanilla it can read more, and redstone dust next to it then
  makes the server fail.
- **Treasure isn't put in.** A chest from a real world that says which treasure it gets keeps saying so, and is empty meanwhile.
- Dispensers don't shoot arrows, eggs, snowballs or fireworks, nor place boats, minecarts, armor stands, mobs, lava or fish. Bone meal does nothing, they light no fires, and they shear nobody.
- Hoppers put nothing into composters or brewing stands and take nothing out. Furnaces work, see `docs/crafting.md`. Minecarts with chests or hoppers don't exist.
- Crafters, decorated pots, chiseled bookshelves, jukeboxes and lecterns aren't there yet either.
- Nobody gets angry when a chest is opened, since there are no piglins. No cats sit on chests.
