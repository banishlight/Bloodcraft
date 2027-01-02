# Chat and commands

What players say, what they and the server's owner can order, and who may order what. Read from vanilla 1.21's own code and from
Brigadier, its library for commands, then compared with a real server by `tools/talk.py`.

## Who may do what

Everyone has a level from 0 to 4. Operators have the one that `ops.json` gives them, which for new ones is `op-permission-level`. Everyone
else has 0. The server itself has 4.

| Level | Commands |
|---|---|
| 0 | `help` `list` `me` `msg` `tell` `w` |
| 2 | `clear` `damage` `defaultgamemode` `difficulty` `experience` `fill` `gamemode` `gamerule` `give` `kill` `recipe` `say` `seed` `setblock` `setworldspawn` `spawnpoint` `summon` `teleport` `tp` `time` `xp` |
| 3 | `ban` `ban-ip` `banlist` `deop` `kick` `op` `pardon` `pardon-ip` `setidletimeout` `tick` `whitelist` |
| 4 | `save-all` `save-off` `save-on` `stop` |

Operators may also build near the spawn point (`spawn-protection`), get in when a whitelist is on, and aren't thrown out for
spam. They see what other operators do, unless `sendCommandFeedback` is off.

There are three ways to give commands:

- In the game, with a slash.
- By typing at the server itself, without one. What the server says and what players say is logged there, worded as vanilla words it.
- From another program, by RCON: `enable-rcon`, `rcon.port` and `rcon.password`. It isn't encrypted, so keep it away from the internet.

The first operator has to be made by typing `op NAME` at the server.

## The lists of players

`ops.json`, `whitelist.json`, `banned-players.json`, `banned-ips.json` and `usercache.json` are vanilla's files, next to `server.properties`.
Each is read at the start, and written whenever a command changes it. `whitelist reload` reads that one again. `whitelist on` and
`setidletimeout` change `server.properties`, as in vanilla.

In online mode, a command about someone who was never here asks Mojang who has that name. The command waits for the answer, and nobody
else does. What Mojang said is kept in `usercache.json` for a month.

## How it works

| File | Does |
|---|---|
| `src/typed.blood` | Reads words, numbers and quotes, and says what is wrong with them |
| `src/tree.blood` | Commands as a tree: reading them, suggestions, `/help`, and the packet that tells clients of them |
| `src/pick.blood` | Selectors, such as `@a[distance=..10]` |
| `src/orders.blood` | Which commands there are |
| `src/command.blood` | What each does |
| `src/talk.blood` | Chat, and everything else that comes between areas' turns |
| `src/chat.blood` | The packets that show something in the chat |
| `src/text.blood`, `src/phrases.blood` | Text with colors and the like, and the English of what clients translate by themselves |
| `src/guests.blood` | The lists of players |
| `src/console.blood` | The line in the terminal where commands are typed |
| `src/rcon.blood` | Other programs. One thread for all of them |

Commands can do anything anywhere, and everyone hears what is said. So the tick handles them one at a time, in order, between areas' turns
(`Game.heed`). What players did before a command is done before it, and what they did after it comes after.

A command can put players into another area than those who see them, and what two areas say has no order between them. So `Game.part_jumpers`
tells everyone whom they stopped seeing because of that, before any area's turn. Anything that moves a player this way must set `Watcher.jumped`.

**To add a command,** put what can be typed in `orders.all`, with an ending for `Do`, and what it does in `Game.run_order`. Checks,
suggestions, help and clients follow from the tree. Then add it to `tools/talk.py`.

Numbers in commands can be anything, and Blood stops the whole server when a calculation overflows. The test "no command can stop the server" tries
hundreds of thousands. Put new words into its `PIECES`.

## At the terminal

Commands are typed in the last line of the terminal, and whatever is logged goes above it. The arrow keys bring back earlier commands, and Tab
finishes words or shows how they could go on. Enter does nothing if nothing was typed: some terminals send two characters for it, and the second looked like
an empty command. Vanilla's console has none of this. Its window has a separate line, but no Tab.

`console.Above` wraps `std.sys.Stdio`, so every thread's output goes through it. It clears the line, writes, and draws the line again. The tick reads the keys,
so they show up within 50 ms. We change the terminal's settings ourselves, because Blood's raw mode also turns off Ctrl+C. While the server runs in the
background it leaves the terminal alone, since the system stops programs that don't.

Without a terminal, such as under systemd or with `server < file`, lines are read and written as they are. `tools/console.py` checks all of this.

## Checking it

```sh
python3 tools/talk.py ./bloodcraft VANILLA_FOLDER VANILLA_JAR --part everyone
```

Four players of levels 0, 2, 3 and 4 say the same things and give the same commands here and on a real vanilla server. It compares every packet that has to do
with them, the blocks that changed, what RCON answers, what both servers log, and the lists of players in the end. The parts are `everyone`,
`Ann`, `Rcon`, `Bob`, `out` and `random`, which takes a `--seed`. They can run at the same time, with a `--port` four apart for each.

It leaves out what can't be the same:

- The order of messages when someone is thrown out. In vanilla that depends on which thread is faster.
- Suggestions that clients work out by themselves and never ask for.

## Different from vanilla

Chat:

- **Nothing is signed.** Vanilla has clients sign what they say in online mode, so that it can be reported to Mojang. Ours shows every message as not secure,
  and clients say at the start that chat can't be verified. `enforce-secure-profile` does nothing.
- There is no filter for what is said (`text-filtering-config`).

Commands:

- Those that need something we don't have are missing: `execute`, `effect`, `weather`, `scoreboard`, `worldborder` and many more.
- There are no tags, such as `#minecraft:logs`. Blocks may have NBT after them, as in `chest{Items:[...]}`, but not in what `/fill ... replace` is to replace. Those are errors. Items may have components in `/give`, but not in `/clear`.
- Selectors don't know scores, teams, tags, advancements, predicates or NBT. `@e` and `@n` find players, mobs, items, experience, sand in the air and lit TNT, which is all that we have.
- `/summon` knows only those, and cows and zombies are the only mobs. It and `/tp` refuse to put them where nothing is loaded.
- **In offline mode, names aren't looked up.** Vanilla asks Mojang even then, and for a name nobody has it makes the letters small, so that whoever has
  a capital in theirs never becomes an operator that way. We take the name as it was typed.
- `/fill` leaves out chunks between its corners that aren't loaded. Vanilla loads them.
- `/tick` only knows `freeze`, `unfreeze` and `step`. `query`, `rate` and `sprint` are missing, and no times are suggested.

Game rules are all there, and are saved. These do something: `commandModificationBlockLimit`, `doDaylightCycle`, `doEntityDrops`, `doTileDrops`, `logAdminCommands`, `randomTickSpeed`,
`reducedDebugInfo`, `sendCommandFeedback` and `waterSourceConversion`. `blockExplosionDropDecay`, `doImmediateRespawn`, `doLimitedCrafting`, `drowningDamage`, `fallDamage`, `keepInventory`, `naturalRegeneration`, `showDeathMessages`, `spawnRadius` and `tntExplosionDropDecay` work too. The rest wait
for what they are about.

Other:

- If one of the lists is damaged, the server doesn't start, and says which. Vanilla goes on without it, and soon writes over it. `usercache.json` is
  only a memory, so there we do as vanilla does.
- RCON takes several requests that arrive at once. Vanilla only looks at the first.
- Footsteps and the sounds of getting hurt are missing, as everywhere else.
