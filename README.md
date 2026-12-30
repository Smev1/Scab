# Scab

A multi-edition Minecraft server architecture written in [Blood](https://github.com/anomalyco/blood), built on
[Bloodcraft](https://github.com/GabeHirakawa/bloodcraft). Scab keeps Bloodcraft's complete Java 26.4.1 server as its
game core and adds wire codecs, an edge process and plugins for the other editions.

Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.

## Status

| Edition | What works now | What is not done |
|---|---|---|
| **Java 26.4.1** | The full Bloodcraft server: world, survival, creative, mobs, redstone, commands, saves, plugins. | Nothing new here; it is the upstream core. |
| **EaglercraftX 1.8.8** | HTTP 426 landing page, WebSocket upgrade (RFC 6455), server-list MOTD (`accept: motd`), the Eaglercraft handshake, and the game bridge: after Java 1.8.8 Login Start, the edge opens a normal offline protocol-779 client to the Bloodcraft core, finishes login and configuration, and sends Login Success, Join Game, Player Position, nearby chunks (radius 1, y 0..255, state ids mapped to classic block ids), time, health and keep alive. 1.8.8 chat and keep alive go back to the core. | Gameplay translation is partial: client movement and settings, block updates, entities, inventory and system chat are not forwarded; building is not playable yet. Verified with a synthetic EaglercraftX client only, not a real one. |
| **Bedrock** | Bedrock server-list ping over RakNet UDP, both in the standalone edge and as a Bloodcraft plugin. The MOTD advertises protocol `0` / `0.1.0-status`, so clients show the entry as not joinable. | No join yet: no RakNet reliable transport, Bedrock login or game translation. |

Verified with synthetic clients and with the upstream Bloodcraft release binary. A synthetic EaglercraftX client
completed the EaglercraftX and Java logins through `scab-edge` and entered the world of the running Bloodcraft release
binary (Login Success, Join Game, Position, 9 chunks, `Alex joined` in the core log). It was **not** tested with a real
Java, EaglercraftX or Bedrock client.

## Start by checking the plugin-only route

The first question was whether one Bloodcraft plugin could add full cross-platform support. It cannot:

- The plugin packet API can listen for **UDP datagrams** (`plugin.listen_at`), send them, filter packets and open virtual
  game connections. It has **no TCP listener** and no WebSocket support, which EaglercraftX needs.
- It has no Bedrock crypto/encryption primitives (P-384 ECDH, ES384 JWT, AES-GCM) and no way to run a RakNet reliable
  transport.
- Plugins cannot make HTTPS requests from the host.

What plugins **can** do is reach UDP protocols and filter or translate game packets. Scab uses that:

- [examples/bedrock](examples/bedrock/bedrock.blood) is a real WASM plugin that answers Bedrock RakNet pings. Built
  with Blood 0.0.19 and loaded into the upstream Bloodcraft release binary, it answered a
  Bedrock ping while the Java status ping stayed healthy.
- The upstream `doorway` example shows the virtual-client path (UDP text guest -> 26.4.1 packets -> game core).

Eaglercraft needs a TCP/WebSocket front door, so Scab adds one at the edge. The full plan and remaining gaps are in
[crossplay.md](docs/crossplay.md).

## What is in the repository

- **`apps/bloodcraft`** - the Bloodcraft game server (forked from upstream). Java 26.4.1, protocol 779, data version 5141.
- **`pkg/editions`** - pure-Blood, no-I/O codecs shared by the edge and plugins: RFC 6455 WebSocket upgrade and frames,
  EaglercraftX handshake and MOTD JSON, offline UUIDs, RakNet unconnected ping/pong and MOTD. Shared names, ports and
  version labels live in `brand.blood`. Tests: `pkg/editions/editions_tests.blood`.
- **`apps/edge`** (`scab-edge`) - a small standalone Blood process that serves the EaglercraftX status/handshake and
  Bedrock ping front door. `main.blood` owns sockets, buffers and timers, `client.blood` owns the WebSocket session and
  `bridge.blood` translates the Eaglercraft Java session to a TCP client of the Bloodcraft core (`--core HOST:PORT`).
  It builds and runs without the heavyweight game core.
- **`examples/bedrock`** - a WASM plugin that answers Bedrock server-list pings from inside Bloodcraft.
- **`tools/edge_smoke.py`** - a stdlib-only smoke test for `scab-edge` status, and **`tools/bridge_smoke.py`** - a
  synthetic EaglercraftX client that joins through the bridge to a running core.
- **`pterodactyl`** - a Pterodactyl egg (`egg-scab.json`) and `start.sh` that install a Scab release and run the
  Bloodcraft core with `scab-edge` in one container. Steps: [pterodactyl/README.md](pterodactyl/README.md).
- **`docs/crossplay.md`** - architecture, contracts and the roadmap for real Eaglercraft/Bedrock game bridges.
- Upstream docs, tests and the complete Bloodcraft source are kept so the core can still be developed normally.

## Build and run

Blood **0.0.19** is pinned in `workspace.blood`. With it on `PATH` and `BLOOD_TOOLCHAIN=0.0.19`:

```sh
blood pkg fetch

# Pure codec tests
blood test pkg/editions

# Standalone edge
blood test pkg/editions
blood check apps/edge
blood lint pkg/editions apps/edge examples/bedrock
blood build edge.main --release --opt s -o scab-edge
./scab-edge --eagler 8080 --bedrock 19132 --core 127.0.0.1:25565
python3 tools/edge_smoke.py 8080 19132

# Bedrock ping plugin (WASM)
mkdir -p plugins
blood build bedrock --release --opt s --target wasm32-unknown-unknown --emit cdylib -o plugins/bedrock.wasm
# Put plugins/bedrock.wasm and plugins/libwasmtime.so in the server's plugins/ folder, then run Bloodcraft.

# Full game core (upstream build; needs about 7 GB of free RAM)
blood pkg fetch
blood build bloodcraft.main --release -o bloodcraft
./bloodcraft 0.0.0.0:25565          # or: ./bloodcraft 0.0.0.0:25565 --offline --world world

# With the core and edge both running, join through the bridge with a synthetic EaglercraftX client
python3 tools/bridge_smoke.py 8080   # add the player name check in the core log, e.g. "Alex joined"
```

`scab-edge` ports: EaglercraftX WebSocket on TCP **8080**, Bedrock RakNet ping on UDP **19132**. Use `--eagler` and
`--bedrock` to change them. `--core HOST:PORT` (default `127.0.0.1:25565`) is the Bloodcraft core that EaglercraftX
players join. The upstream Java server listens on its own port (default 25565 / the address you pass).

### Memory note

The full Bloodcraft build is memory-heavy: its README asks for about 7 GB of RAM. This workspace's VM had 3.9 GB and the
compiler was killed during both a normal and a dev build of `bloodcraft.main`. A Bloodcraft release binary (`build-1048`,
run from `/tmp/bc-run` with `--offline --world world`) provided the running core for verifying the Bedrock plugin and
the Eaglercraft bridge. `pkg/editions` and `apps/edge` build and were tested within the VM limits. On a machine with
enough RAM, the exact core build steps are `blood pkg fetch` and `blood build bloodcraft.main --release -o bloodcraft`.

## Pterodactyl

[pterodactyl/egg-scab.json](pterodactyl/egg-scab.json) is a Pterodactyl egg (PTDL_v2) that installs `bloodcraft`
and `scab-edge` from a release of this repository and runs both in one container. The Java core listens on the
server's primary port (`SERVER_PORT`); `scab-edge` uses the `EAGLER_PORT` (TCP, default 8080) and `BEDROCK_PORT`
(UDP, default 19132) variables, so create extra allocations with those ports in the panel. The install script
downloads `scab-linux-<arch>.tar.gz` from a release, so publish one first: push a `v*` tag or run the **Release**
workflow with a tag. [pterodactyl/README.md](pterodactyl/README.md) has the import steps, variables and the honest
status of each edition (the EaglercraftX bridge is verified with a synthetic client only; Bedrock is ping-only).

## License and credit

Scab is a fork of [GabeHirakawa/bloodcraft](https://github.com/GabeHirakawa/bloodcraft), MIT licensed. The original
license and upstream README are kept in [LICENSE](LICENSE) and [docs/bloodcraft-readme.md](docs/bloodcraft-readme.md).
New Scab files (editions codecs, edge, bedrock plugin, crossplay docs) are provided under the same MIT license.
