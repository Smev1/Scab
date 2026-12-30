# Cross-platform architecture

Scab targets three client families with one game core:

```
 Java 26.4.1 clients ──TCP──▶  Bloodcraft core (apps/bloodcraft)  ◀──WASM plugins (pkg/plugin)
                               world, players, chat, packets

 EaglercraftX 1.8.8 ──WebSocket──▶  scab-edge (apps/edge) ──TCP client, protocol 779──▶ core
   status, MOTD, Eagler handshake, Java 1.8.8 <-> 26.4.1 bridge (bridge.blood)

 Bedrock clients ──UDP RakNet──▶  examples/bedrock plugin (ping answered today)
                                      and/or scab-edge UDP ping
```

## Layers and contracts

| Layer | Lives in | Job | State |
|---|---|---|---|
| Core | `apps/bloodcraft` + `pkg/*` | Owns the world, the 20 Hz tick, players, login, saves and the 26.4.1 protocol. | Complete upstream Bloodcraft. Unmodified. |
| Codecs | `pkg/editions` | Pure byte codecs with no I/O: WebSocket upgrade/frames, EaglerX handshake, MOTD, offline UUID, RakNet ping/pong/MOTD, protocol-779 frames, 1.8.8 packets and the block-state mapping. | Implemented and covered by `editions_tests.blood`. |
| Edge | `apps/edge` | Small standalone Blood process for protocol front doors that need TCP/WebSocket or UDP, and that should run even when the full core is not rebuilt. `main.blood` owns sockets and timers, `client.blood` the WebSocket session, `bridge.blood` the Java game bridge. | Serves EaglercraftX status, handshake and a bridge that joins the core as a normal offline player; serves Bedrock ping. |
| Plugins | `examples/*`, `pkg/plugin` | WASM sandbox beside the core: game events, packet filters, UDP listeners, virtual clients. | Upstream API. `examples/bedrock` adds Bedrock ping. |

Design rules:

- Product code is Blood only.
- `pkg/editions` does no I/O and has no dependencies, so both the edge and WASM plugins can use it.
- The edge never owns game state. It terminates a foreign transport, then either serves status or hands a session to a
  game bridge.
- Plugins stay the extension point for gameplay changes, permissions and packet translation. Anything needing TCP or
  WebSocket must go through the edge (or a future core stream API).

## Why not a plugin alone

Bloodcraft's packet-filter half can:

- watch and replace packets of a real or virtual 26.4.1 connection;
- open a UDP socket (`plugin.listen_at`) and send datagrams;
- create a virtual client (`plugin.connect`), vouch for it and drive it through handshake/login/configuration/play.

It cannot open a TCP listener or speak WebSocket, and it has no Bedrock crypto/encryption primitives on the host. That
rules out a plugin-only EaglercraftX or Bedrock join. A plugin can still answer UDP protocols such as Bedrock RakNet
ping, which `examples/bedrock` does.

## Current behavior in detail

### EaglercraftX (`apps/edge`)

1. Plain HTTP requests receive `426 Upgrade Required` with a short landing page.
2. WebSocket upgrades are validated with RFC 6455 `Sec-WebSocket-Accept`.
3. A text message beginning with `accept: motd` gets the Eaglercraft JSON MOTD (brand, counts, lines, UUID, version)
   and a close frame.
4. A joining client completes `CSLogin` -> `SCIdentify`, `CSUsername` -> `SCSyncUuid`, `CSSetSkin` + `CSReady` ->
   `SCReady`. Version is checked for network 3 / game 47; the name is checked for 1-16 ASCII letters, digits or `_`;
   the UUID is the offline `OfflinePlayer:<name>` v3 UUID.
5. The next Java 1.8.8 handshake and Login Start start the game bridge. The edge opens a TCP connection to the
   Bloodcraft core (`--core HOST:PORT`, default `127.0.0.1:25565`), sends a normal handshake and offline Login Start,
   answers the core's login (`LoginFinished`, compression) and configuration (`ClientKnownPacks`, keep alive, ping,
   resource-pack decline, `FinishConfiguration`), and sends the client 1.8.8 Login Success (`0x02`) and Join Game
   (`0x01`). In play it forwards Player Position and Look (`0x08`) and answers the core's teleport with
   `AcceptTeleportation` and `PlayerLoaded`; sends the core's 20 Hz `ClientTickEnd`; translates nearby
   `LevelChunkWithLight` packets (radius 1, sections 4..19 to 1.8.8 y 0..255, block states mapped to 1.8.8 block ids,
   full sky light) into 1.8.8 Chunk Data (`0x21`); forwards time, health, spawn, keep alive and pong, and sends
   1.8.8 chat and keep alive back to the core. A core disconnect becomes a 1.8.8 Disconnect (`0x40`) with a JSON
   reason, then a WebSocket close.
6. A failed core connection or a core protocol error sends the same 1.8.8 Disconnect instead of dropping at login.

Verified with `tools/bridge_smoke.py`, a synthetic EaglercraftX 1.8.8 client: it completes the EaglercraftX tricks and
Java logins, gets Login Success, Join Game, Player Position and 9 chunks, and the core logs the player joined. Not yet
verified with a real EaglercraftX client.

Fragmented WebSocket messages, ping/pong, close frames, masks, size limits, idle timeouts and nonblocking backpressure
are handled.

### Bedrock

- `pkg/editions/raknet.blood` builds and reads RakNet unconnected ping (`0x01`) and pong (`0x1C`) with the 16-byte
  magic and the `MCPE;name;protocol;version;online;max;server id;line2;mode;mode number;port;port6;` MOTD.
- `examples/bedrock` answers pings on UDP `0.0.0.0:19132` from inside Bloodcraft.
- `scab-edge --bedrock PORT` answers the same pings standalone.
- Shared names, ports and labels come from `pkg/editions/brand.blood`. The MOTD advertises protocol `0` and version
  `0.1.0-status`, so Bedrock clients show the entry as not joinable until a real Bedrock session bridge exists.

## Roadmap to real crossplay

### 1. A game bridge between the edge and the core (done, minimal)

The bridge lives in `apps/edge/bridge.blood` and `pkg/editions/core.blood`: the edge is a TCP client of the core on
behalf of each EaglercraftX player, completes login/configuration, and translates the Play subset listed above. This
keeps the core unmodified and lets the edge run without rebuilding it. A plugin stream API or an in-core WebSocket
listener could later move translation closer to the core, but is not required for a minimal join.

The full core build is memory-heavy (about 7 GB RAM; this workspace had 3.9 GB, so the bridge was run against the
upstream Bloodcraft release binary). Build steps on a larger machine: `blood pkg fetch` and
`blood build bloodcraft.main --release -o bloodcraft`.

### 2. EaglercraftX gameplay translation (still partial)

A joining Eaglercraft client speaks protocol 47 after `SCReady`. The minimal bridge now does Login Success, Join Game,
Player Position, nearby chunks, time, health, spawn, keep alive, ping/pong, Disconnect, and forwards chat and keep alive.
The remaining work is to translate both ways at minimum:

- client -> server: Position/Look and Position+Look (with 1.8.8 stance handling), Settings, Animation, Client Status,
  Plugin Message/Custom Payload, block digging/placing, held-item and interaction packets;
- server -> client: Player List Item (`0x38`), Abilities (`0x39`), Chat (`0x02` / `0x47`) and system chat, block
  changes (`0x22` / `0x23`), entities and spawn/despawn, inventory and windows, sound/particles, maps, boss bars,
  scoreboard and tab list, and a larger chunk radius once the outbox allows it;
- replace the radius-1 chunk filter with the core's view-distance center and `ForgetLevelChunk` handling;
- test with a real EaglercraftX client, then update the status tables honestly.

### 3. Bedrock join bridge

Full Bedrock play is a larger project:

1. RakNet reliable transport (datagram sequence/ACK/NACK, ordered channels, retransmission, fragmentation of large
   packets) on UDP.
2. Offline/open connection handshake (`0x05`/`0x06`/`0x07`/`0x08`/`0x09`/`0x10`) and connected ping.
3. Bedrock login: request network settings, P-384 ECDH key exchange, ES384 JWT, AES-GCM encrypted frame transport.
4. Bedrock resource pack negotiation, Start Game, item/block registries, chunk encoding and entity/player packets
   translated to and from the 26.4.1 core.
5. Test with a real Bedrock client.

Until these exist, Bedrock support is discovery only. EaglercraftX support reaches the world through the minimal
bridge, verified with a synthetic client; real-client gameplay still needs the translation work above.
