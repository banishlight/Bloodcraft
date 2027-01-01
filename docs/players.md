# Players seeing each other

What players know about one another, and how it stays the same as in vanilla 1.21. Read from vanilla's own code
(`ServerEntity`, `ChunkMap.TrackedEntity`, `LivingEntity`), then checked against a real server.

## What happens

- **Joining:** everyone hears it in chat and gets a new line in their list of players. The newcomer gets the
  whole list, then themselves. Someone with the same name who was already playing is disconnected first.
- **Coming into sight:** a bundle with the body, what isn't usual about it (skin, pose, main hand), what it is able to
  do, and what is in its hands. The place is the one others were last told, not where the player is now, so
  that later steps add up.
- **Every other tick:** where it moved to and which way it looks, in the smallest packet that will do. The whole
  place is sent instead when it moved more than 8 blocks, left the ground or landed, or after 400 looks.
- **At once:** swinging an arm. A swing in the first half of another is ignored.
- **Every tick:** what is in its hands. Swapping hands is one small event if both changed places.
- **The tick after:** a jump's speed, sneaking, sprinting, swimming, and changed skin layers. The player hears these about
  themselves too.
- **Leaving:** chat, then the body goes, then the line in the list.

Someone is seen from up to 32 chunks away or as far as the watcher's view, whichever is less, measured across
and not up. The watcher's client must already have the chunk they are in. Nothing about a pair is looked at
again until one of the two moves.

Nobody sees spectators but other spectators, to whom they are invisible in vanilla's sense: see-through. Whoever becomes one vanishes for the
rest, and comes back with any other mode.

Quirks kept on purpose:

- Angles are rounded down, except in the packet with the whole place, where they are rounded toward zero.
- Pressing sprint again while sprinting tells everyone their speed again.
- Someone standing just above the ground is told to be on it and off it in turns, since the server lets
  them fall a little each tick and then puts them back.

## Threads

`Game.crowd` has one `Watcher` for each player: where they are and which chunks they have. It only
changes between areas' turns, so every area may read it. Those a command moved are dealt with before the areas' turns, see `docs/commands.md`.

In an area with 128 or more players, everyone looking at everyone is the slowest part of a tick, so it is split
too. First each thread takes some of those who are seen, and notes who starts or stops seeing them and what is
new. Then each takes some of those who see, and puts together what they hear. No thread changes anything
another one reads.

| One tick, all of them moving | One thread | 28 CPUs |
|---|---|---|
| 1,000 players in 16 places | 10 ms | 3 ms |
| 1,000 players in one place | 32 ms | 6 ms |

News for everyone goes to each network thread once, as `What.All`. With a copy for each player, 400 players leaving
at once took 81 MB. Now it takes nothing extra.

## Not like vanilla yet

- **Who sees whom is worked out once a tick.** Vanilla does it after every movement, so two players who move at the edge
  of sight in the same tick can vanish and come back at once. We leave that out. It also means that someone who swaps hands in the very tick
  they come into sight may be shown with their hands the wrong way round when vanilla shows them right, or the
  other way about. It lasts until they next change what they hold.
- Nobody pushes anybody, and there are no footsteps, splashes or landing sounds and particles.
- Armor isn't shown, and neither is anything special about an item, such as its enchantments.
- Weapons don't change how fast their holder attacks. That matters once there is combat.
- There is no air to run out of, and there are no advancements.
- A new player's head doesn't start at a random angle of up to 6 degrees for their first tick.
- Changing the view distance after joining is ignored.
- The server list shows how many are playing, but not who.

## Comparing

`tools/compare.py --game meet` has players walk, fly in and out of sight, sneak, sprint, swing, swap, and change skin layers and
what they hold. Every two seconds they stand still, and everything each client then believes about everyone
must be the same on both servers. Run ours with the same view distance as vanilla, such as `--view 6`.

On 2026-12-31, 45 players in three games compared 14,003 things about each other with no difference. The
total number of each kind of packet was close too. The rest of the difference is the first point above, which the tool counts by
itself.
