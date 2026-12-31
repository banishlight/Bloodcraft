# Settings

The server is set up the way vanilla is: with a file called `server.properties`. It is made at the first start, in the folder
you start the server from, or in the one that `--home` names. The world goes next to it, in a folder called
whatever `level-name` says.

`src/settings.blood` reads it. The file is Java's kind, and we follow Java's rules for it: spaces, colons, backslashes, lines that
go on, and Latin-1 for files that aren't UTF-8. `settings_tests.blood` has what Java's own reader makes of the same text.

As in vanilla, the file is written again at every start:

- Every setting is in it, sorted, with vanilla's usual value for any that was missing.
- A value that makes no sense is replaced by the usual one, so `max-players=abc` becomes `max-players=20`.
- Settings we don't know are kept.
- Comments are lost.

If the file is there but can't be read, the server doesn't start, since it would write over it.

## Which settings do something

| Setting | Does |
|---|---|
| `server-port`, `server-ip` | Where to listen. The address must be IPv4 |
| `online-mode` | Whether Mojang is asked who players are. See `docs/online.md` |
| `motd`, `enable-status` | What the server list shows, and whether it gets an answer |
| `max-players` | How many can play at once |
| `gamemode` | What new players start in. Those who were here before keep theirs, unless `force-gamemode` is on |
| `difficulty` | Clients are told, and it is saved. Nothing depends on it yet |
| `view-distance` | How far players see, from 2 to 32 chunks |
| `simulation-distance` | How far from players water flows and sand falls, from 2 to 32 chunks |
| `level-name` | The world's folder |
| `level-seed` | For a new world. A number, or words that become the number Java makes of them. Any seed if it is empty |

The server says at each start which settings were changed although they do nothing yet.

## Differences from vanilla

- A file that we make says `gamemode=creative`, since nobody can break or place anything in survival mode yet.
- `network-compression-threshold` does nothing. Packets of 256 bytes or more are compressed, which is the usual value. Packets
  are made in many places that don't know the settings, so changing this would cost more than it is worth.
- Vanilla stops with an error if a `\u` in the file isn't followed by four digits. We read it as nothing.
- A `server-port` of 0 is refused. Vanilla takes any free port.

## Options on the command line

Our tools use these, and they are handy for a quick try. They count instead of what the file says, and aren't written to it:
`--port`, `--view`, `--seed`, `--mode`, `--online`, `--max-players`, and `--world`, which is a path of its own.
`--home` is the folder with `server.properties`.
`--radius`, `--net-threads`, `--workers`, `--session-server` and `--random-ticks` have no setting in vanilla's file.
