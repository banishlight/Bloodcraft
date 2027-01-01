# Online mode

Mojang confirms that players own the account they join with, and connections are encrypted. It is on unless you say `--online no`, as in
vanilla. Without it anyone can join under any name, so only do that among friends or for tests.

It needs OpenSSL 3 (`libssl.so.3`) when it runs, and the certificates that every Linux system has. Building needs neither.

As in vanilla, the two modes have different players: what someone built up in offline mode isn't theirs in online mode.

## What happens

| # | Dir | ID | Packet |
|---|---|---|---|
| 1 | in | 0x00 | Login Start: name, UUID. We ignore the UUID |
| 2 | out | 0x01 | Encryption Request: an empty string, our public key (DER, RSA with 1,024 bits), 4 random bytes, `true` |
| 3 | in | 0x01 | Encryption Response: a secret of 16 bytes and those 4 bytes, both encrypted with our key |
| 4 | | | Everything both ways is encrypted from here on: AES-128 in CFB8 mode, with the secret as key and as start |
| 5 | | | We ask `https://sessionserver.mojang.com/session/minecraft/hasJoined?username=NAME&serverId=HASH` |
| 6 | out | 0x03 | Set Compression |
| 7 | out | 0x02 | Login Success: Mojang's UUID, the name, their skin, `false` |

The client told Mojang between 2 and 3 that it is joining the server with that hash. Only the two of us can know it: it is the SHA-1 of the secret
and our key, written as Java writes a signed number, so it may start with a minus.

Mojang answers 200 with the UUID and skin, or 204 if nobody by that name joined here. As in vanilla the name stays as the client wrote it.
If Mojang can't be reached, takes over 5 seconds or has an error of its own, nobody gets in, and the server prints why, once a minute at most.

The skin goes to everyone, in the list of players (Player Info Update).

## How it is built

- `openssl.c` is the only C code. It loads OpenSSL when online mode starts, so offline servers don't pay for it or need it.
- `crypt.blood` has the key, the encryption of a connection, and TLS. Nothing outside it calls the C code.
- `session.blood` knows the steps but not the key. The network thread opens what the client sent, which takes 0.2 ms.
- `mojang.blood` is one thread that asks about up to 64 people at once, without waiting for any of them. So a slow answer, or someone who
  floods us with made-up names, holds up nobody else. Looking up Mojang's address is the one thing that does, every five minutes.
- A connection's bytes are encrypted in `flush` and decrypted in `receive`, each exactly once. `Cipher` counts which bytes that wait to be
  sent are encrypted already.
- Nothing may follow the Encryption Response until we answer. A client that sends more is dropped.
- A client that lies about the secret isn't told what was wrong. Saying so could help someone work out the secrets of others.

## What it costs

Measured on 2026-12-31 on the 28-CPU machine.

| | |
|---|---|
| Memory | About 2 MB: half is OpenSSL, half the system's certificates. Offline servers: 0.2 MB |
| Each question under way | About 100 KB |
| Encryption | About 30 ns a byte. That is 10 ms for the 331 KB of a full join, and 25 µs for a chunk |
| Asking Mojang | 0.15 to 0.25 s from here |
| 300 logins at once | 0.5 s, with a Mojang of our own |

CFB8 encrypts a whole block for every byte, and each needs the one before. So it is slow, and can't be split over
threads. Using the CPU's AES instructions ourselves gained at most a quarter, which wasn't worth having our own cryptography.

## Checking it

`python3 tools/online.py ./bloodcraft` plays both the client and Mojang. It starts the server with `--session-server`, which takes any
`HOST:PORT` that speaks as Mojang's does. That is always over TLS, and its certificate must be trusted. It needs Python's `cryptography`.

The real Mojang has turned away a made-up name. **That it lets in a real account is untested,** since that takes a real client.

## Different from vanilla

- Vanilla tells a client that takes over 30 seconds to log in that it was too slow. We only disconnect it.
- Vanilla asks each client for a key to sign chat with (`enforce-secure-profile`). We don't, so nothing anyone says is signed. See
  `docs/commands.md`.
- There is no `prevent-proxy-connections`, which is off in vanilla too unless asked for.
