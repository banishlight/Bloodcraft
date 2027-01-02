# Mobs

What animals do, how we know that it is what vanilla's do, and where it isn't. Read from vanilla 1.21's own code, then compared with that code to the last bit by
`tools/mobs.py`, and with what a real server tells its players by `tools/herd.py`.

**So far there are cows.** They come out of spawn eggs, by `/summon`, and by having calves. None appear by themselves yet.

## What a mob is

A mob is a `Falling`, like items and sand in the air: that has where it is, how fast, and what clients know of that. `Falling.mob` has the rest.

| File | Does |
|---|---|
| `src/mob.blood` | What each kind is like, and what happens to its body: breathing, burning, freezing, walking, falling, getting hurt |
| `src/brain.blood` | What it wants: its goals, which of them may run together, and where it looks and steps |
| `src/path.blood` | The way it takes. Vanilla's search, step for step, since of two ways as good as each other it must take the same |
| `src/luck.blood` | Java's random numbers. Every mob has its own |
| `src/sight.blood` | What clients are told of it |
| `src/prey.blood` | What is left of one that died |
| `src/herd.blood` | What mobs and players do to each other |
| `src/stage.blood`, `src/rehearsal.blood` | Play scenes from a file, for `tools/mobs.py`. Not part of the server |

Its turn comes in `Part.live`, in its place among all else that falls or lies around, as in vanilla.

## To the last bit

A mob's life hangs on hundreds of small steps, and most of them ask its random numbers something. One question more or less, or two in another order, and it goes
somewhere else from then on. So comparing where cows are after a minute on two servers says nothing: they are never in the same place.

Instead, `tools/Mobs.java` runs vanilla's own code in a world of its own and gives each mob a seed. Ours starts with the same one. After every tick the tool
compares where each mob is, how fast, where it looks, its health, what it wants, its way, and **the state of its random numbers**. If all of that is the same after 400 ticks, then
it did everything that vanilla does, in the same order, with the same rounding.

Scenes are random: blocks of nearly every kind, water, powder snow, honey, cacti, fire underneath, dozens of cows, players who walk about, carry wheat, hit and feed them, pistons, and TNT.

```sh
blood build bloodcraft.rehearsal.main -o rehearse
python3 tools/mobs.py ./rehearse VANILLA_NAMED_JAR LIBRARIES --seed 1
python3 tools/mobs.py ./rehearse VANILLA_NAMED_JAR LIBRARIES --seed 1 --only pistons   # or blasts
```

`docs/ticking.md` says how to get that jar. Different seeds can run at the same time, each with its own `--folder`. `--scene N` plays one scene alone.

It found a great many things that reading didn't. Some of them:

- Pushes are added one by one, not as a sum. The last bit differs.
- Cows in a bubble column but above the water it is in can look for ways, though they aren't in water.
- Burning cows that fall into water sizzle twice, and ask for random numbers each time.
- A cow that doesn't move falls with a speed of -0.0, and that minus sign survives for a while.
- Java works out `a * 180.0F / (float)Math.PI` in another order than it looks like once it is compiled.
- **Mobs don't see what pistons move.** Vanilla remembers 4,096 blocks for finding ways (`PathTypeCache`), and forgets one when clients are told that it changed. They aren't told of what pistons
  move. So mobs walk into blocks that were pushed there, until they happen to forget. We do the same, in `path.Memory`.

What can go wrong in such a comparison is the tool: vanilla works out light on another thread, a moment later. `tools/Mobs.java` waits for it.

**When you add a kind or a goal,** add it to `tools/mobs.py` first. Then make it agree.

## Areas and threads

Every mob belongs to the area it is in, and has its turn there. It reads nothing from elsewhere and its random numbers are its own, so areas can run at the same time without changing anything.

- `Area.folk` has the players that mobs can see, and is brought up to date between turns.
- Mobs and players push each other. What mobs do to players waits in `Area.shoves` until all have had their turn.
- To find who is near without looking at everyone, mobs and players are sorted from west to east (`land.Row`) before their turns. Without it, 3,000 cows were too many for one CPU, and now they take half of one.
- Blocks that change while a mob has its turn are noted in `Area.told` and `Area.reshaped`, since the mob isn't in the list at that moment.
- `path.Memory` belongs to an area. It takes 36 KB, and only areas with mobs have one. In vanilla it is one for the whole world, so mobs far away from each other make each other forget.
  The test with one thread and many turns it off for that reason.

## Seen and saved

`tools/herd.py` has pairs of players do the same to cows on both servers: summon them with all sorts of data, send them places, hit them with every kind of weapon, feed, milk and name them. It
compares all that is heard of it. Most of those cows have `NoAI`, since where one goes is up to its luck. On 2027-01-02, 688 cases in nine runs had no difference. Before that it found that

- vanilla tells everything about a new mob twice,
- a mob that is cold is slowed down anew in every tick, and all are told of it each time,
- players whom a mob pushes are told of to others, and
- `/damage` by a mob starts a fight.

Clients are told of mobs every 3 ticks, or at once if anything about them changed. They are saved with their chunk, in the same words as vanilla, which opens them.

`/summon`, `/tp`, `/damage`, `/kill` and selectors such as `@e[type=cow,limit=1]` know them.

## Not like vanilla

- Cows can't be led or ridden, and have no effects. Nothing else has any yet.
- **None appear by themselves,** and none go away.
- Of the data in `/summon`, this is left out: `Tags`, `Team`, `Passengers`, `Leash`, effects, attributes other than how far it notices things, and loot tables. What is unknown is lost when a chunk is saved.
- What spawn eggs say about the mob (`entity_data`) is ignored, apart from its name.
- `/summon` only knows cows, items, experience, falling blocks and TNT. Others "can't be summoned". Nothing can be summoned or sent to where nothing is loaded, apart from players.
- A sweeping sword hits players first and then mobs. Vanilla takes them in the order they got there. Explosions and pistons do the same to players and things.
- Items, experience and sand in the air don't lie on powder snow after a long fall, as they would in vanilla.
- Light changes at once here. In vanilla a cow may still think for a moment that it is dark.
- A mob that `/tp` takes more than 64 blocks away from where it was going no longer looks for a way there.
- Two areas that become one keep only one memory of blocks.
- Nobody reads in the log that a mob with a name died. Vanilla writes that with the name of one of its classes.
- Clients hear what a mob says a moment before they see that it was hurt, and in vanilla after. It all arrives at once either way.
- After the one who hurt it left the game, a mob still holds that against them for up to 5 seconds.
