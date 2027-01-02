# Mobs

What cows and zombies do, how we know that it is what vanilla's do, and where it isn't. Read from vanilla 1.21's own code, then compared with that code to the last bit by
`tools/mobs.py`, and with what a real server tells its players by `tools/herd.py`.

**So far there are cows and zombies.** They come out of spawn eggs and by `/summon`. Cows also have calves, and zombies call others for help. None appear by themselves yet.

## What a mob is

A mob is a `Falling`, like items and sand in the air: that has where it is, how fast, and what clients know of that. `Falling.mob` has the rest.

| File | Does |
|---|---|
| `src/mob.blood` | What each kind is like, and what happens to its body: breathing, burning, freezing, walking, falling, getting hurt |
| `src/brain.blood` | What it wants: its goals, which of them may run together, and where it looks and steps |
| `src/path.blood` | The way it takes. Vanilla's search, step for step, since of two ways as good as each other it must take the same |
| `src/luck.blood` | Java's random numbers. Every mob has its own |
| `src/sight.blood` | What clients are told of it |
| `src/spawn.blood` | What chance gives a new one, such as armor with magic on it, how dangerous it is where it comes, and zombies that come to help |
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

Scenes are random: blocks of nearly every kind, water, powder snow, honey, cacti, fire underneath, dozens of cows and zombies, players in armor who walk about, carry wheat, hit and feed them, hold up shields and die,
things to pick up, doors, turtle eggs, day and night, pistons, and TNT. A scene has cows, zombies or both.

```sh
blood build bloodcraft.rehearsal.main -o rehearse
python3 tools/mobs.py ./rehearse VANILLA_NAMED_JAR LIBRARIES --seed 1
python3 tools/mobs.py ./rehearse VANILLA_NAMED_JAR LIBRARIES --seed 1 --only pistons   # or blasts, eggs, house, dark
python3 tools/mobs.py ./rehearse VANILLA_NAMED_JAR LIBRARIES --seed 1 --kinds zombie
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

And with zombies:

- What changes an attribute is kept in a hash map, and added up in the order that gives, not in the order it came. The last bit of how well a zombie stands depends on that.
- Someone's half second of safety after a hit counts down in the order players joined, and the rest of their turn comes after all mobs. So whether a second hit counts depends on who joined first.
- A zombie that fell more than 2.5 blocks can't see through powder snow until it has landed, since the snow would catch it. Nor can one in leather boots that stands on it.
- When its door breaks, a zombie looks for another way at once, before it takes its next step.
- Whoever died and came back is someone else to a zombie, even if they come back right in front of it.

What can go wrong in such a comparison is the tool: vanilla works out light on another thread, a moment later. `tools/Mobs.java` waits for it. Vanilla also rolls dice of its own where two stand in
exactly the same place, and when a zombie that was called for help decides in its first tick whom to go after. And rails join up at once when a scene is laid out. If a scene differs, play it again with
`--scene` and see if vanilla does the same twice.

**When you add a kind or a goal,** add it to `tools/mobs.py` first. Then make it agree.

## Zombies

- **Whom they go after:** whoever hurt them last, or else the nearest player they see within 35 blocks, less if that one sneaks, and half as far if they wear the head of a zombie. Cows aren't fooled by that. They forget someone they haven't seen for 3 seconds, or 15 if it was personal.
  Others of their kind who have nobody to go after help.
- **On hard, one that is hurt may call another,** which appears 7 to 40 blocks away where it is dark enough. How likely that is differs for each, and goes down for both each time. It needs `doMobSpawning`.
- **They burn by day** if the sky is above them, unless they have something on their head, which wears out instead. Those that burn may set someone on fire with their bare hands.
- **One in twenty is small,** faster and as strong. Some carry an iron sword or shovel, wear armor, can pick up what lies around, or break wooden doors, all more often the more dangerous it is there. That goes by the
  difficulty, how old the world is and the moon. How long players were near doesn't count yet.
- **They break turtle eggs,** if `mobGriefing` is on.
- On 31 October by the computer's clock, one in four has a pumpkin on its head.
- In peaceful they vanish at once. Otherwise they do when nobody is within 128 blocks, or by chance after half a minute with nobody within 32. Those with a name stay, and those that picked something up.

## Areas and threads

Every mob belongs to the area it is in, and has its turn there. It reads nothing from elsewhere and its random numbers are its own, so areas can run at the same time without changing anything.

- `Area.folk` has the players that mobs can see, and is brought up to date between turns. It also has those in other areas whom a mob here is after or was hurt by, as they were when the tick began. Otherwise a zombie
  would think that someone who was teleported away had left the game.
- `Area.left` has whoever left since the last tick, or came back to life, as they last were. A zombie that only thinks by halves in that tick still looks at them and runs there, as vanilla's does.
- `Area.mates` has those whom an animal courts from 16 blocks away or more, as they were when the tick began. It takes a command to part two like that, and they may be in two areas then.
- Mobs and players push each other. What mobs do to players waits in `Area.shoves` until all have had their turn.
- To find who is near without looking at everyone, mobs and players are sorted from west to east (`land.Row`) before their turns. Without it, 3,000 cows were too many for one CPU, and now they take half of one.
- Blocks that change while a mob has its turn are noted in `Area.told` and `Area.reshaped`, since the mob isn't in the list at that moment.
- `path.Memory` belongs to an area. It takes 36 KB, and only areas with mobs have one. In vanilla it is one for the whole world, so mobs far away from each other make each other forget.
  The test with one thread and many turns it off for that reason.

## Seen and saved

`tools/herd.py` has pairs of players do the same to cows, or to zombies with `--kind zombie`, on both servers: summon them with all sorts of data, send them places, hit them with every kind of weapon, feed, milk and name them. It
compares all that is heard of it. Most of those cows have `NoAI`, since where one goes is up to its luck. On 2027-01-02, 688 cases in nine runs had no difference. With zombies, all that differed in more than 300 cases was up to chance: which armor is left, thorns, and which way someone flies who stands exactly where the one who hit them does. Before that it found that

- vanilla tells everything about a new mob twice,
- a mob that is cold is slowed down anew in every tick, and all are told of it each time,
- players whom a mob pushes are told of to others, and
- `/damage` by a mob starts a fight,
- players in creative mode can hurt even mobs that are `Invulnerable`,
- what a mob wears hurts whoever hits it if there are thorns on it, and
- when a piece of its gear wears down, all are told again what that piece does, but not what the others do.

Thorns work by chance, so cases with those may differ. To look at them more closely, give them level 7 in a copy of the tool: then they always do, and only how much they hurt differs.

Clients are told of mobs every 3 ticks, or at once if anything about them changed. They are saved with their chunk, in the same words as vanilla, which opens them.

`/summon`, `/tp`, `/damage`, `/kill` and selectors such as `@e[type=cow,limit=1]` know them.

## Not like vanilla

- Cows can't be led or ridden, and have no effects. Nothing else has any yet.
- Zombies only know players. They don't go after villagers, iron golems, snow golems or turtles, don't come with raids, and none ride chickens.
- A zombie that is under water for long enough shakes, but never turns into a drowned. It goes on shaking.
- **None appear by themselves.**
- Of the data in `/summon`, this is left out: `Tags`, `Team`, `Passengers`, `Leash`, effects, loot tables, and attributes other than those that chance gives it. What is unknown is lost when a chunk is saved.
- What spawn eggs say about the mob (`entity_data`) is ignored, apart from its name.
- `/summon` only knows cows, zombies, items, experience, falling blocks and TNT. Others "can't be summoned". Nothing can be summoned or sent to where nothing is loaded, apart from players.
- A sweeping sword hits players first and then mobs. Vanilla takes them in the order they got there. Explosions and pistons do the same to players and things.
- Items, experience and sand in the air don't lie on powder snow after a long fall, as they would in vanilla.
- Light changes at once here. In vanilla a cow may still think for a moment that it is dark.
- A mob that `/tp` takes more than 64 blocks away from where it was going no longer looks for a way there.
- Two areas that become one keep only one memory of blocks.
- Nobody reads in the log that a mob with a name died. Vanilla writes that with the name of one of its classes.
- Clients hear what a mob says a moment before they see that it was hurt, and in vanilla after. It all arrives at once either way.
- After the one who hurt it left the game, a mob still holds that against them for up to 5 seconds.
