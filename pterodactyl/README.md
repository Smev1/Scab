# Pterodactyl egg

[egg-scab.json](egg-scab.json) is a Pterodactyl egg (PTDL_v2) that runs Scab in one container: the Bloodcraft core
(`bloodcraft`) and the cross-edition edge (`scab-edge`).

The egg installs binaries from a release of `Smev1/Scab`. Releases are built by
[`.github/workflows/release.yml`](../.github/workflows/release.yml) for `x86_64` and `aarch64`.

## Publish a release

Before the first install, publish a release of this repository: push a tag such as `v0.1.0`, or open
**Actions -> Release -> Run workflow** and enter the tag. The workflow builds `scab-edge` and `bloodcraft` and
attaches `scab-linux-x86_64.tar.gz` and `scab-linux-aarch64.tar.gz`. The egg downloads the archive for the node's
architecture.

## Import and create a server

1. In the panel, open **Admin -> Eggs -> Import Egg** and upload `egg-scab.json`.
2. Create a server from the egg. Give it at least 1 GB of memory (the native core used about 45 MB at startup).
3. Ports: the primary allocation (`SERVER_PORT`) is the Java 26.4.1 core. Create two more allocations and enter
   their ports in the server's Startup tab:
   - `EAGLER_PORT` (TCP, default `8080`): EaglercraftX status, handshake and game bridge.
   - `BEDROCK_PORT` (UDP, default `19132`): Bedrock server-list ping.
   The edge starts even without those allocations, but players can reach it only through allocations that the
   panel forwards.
4. Start the server. On first start the core creates `world/` (flat terrain) and `server.properties`. On a
   reinstall, the installer replaces the binaries, `start.sh` and README, and keeps the world and settings.

The install log shows the downloaded release. The console shows both processes:
`edge: EaglercraftX status and handshake on ws://0.0.0.0:8080` and
`bloodcraft: Minecraft 26.4.1 server on 0.0.0.0:25565`.

## Variables

| Variable | Default | Meaning |
|---|---|---|
| `VERSION` | `latest` | Release tag to install, for example `v0.1.0`, or `latest` for the newest release. |
| `EAGLER_PORT` | `8080` | TCP port of `scab-edge` for EaglercraftX status, handshake and the game bridge. |
| `BEDROCK_PORT` | `19132` | UDP port of `scab-edge` for Bedrock server-list ping. |
| `WORLD_NAME` | `world` | World folder inside the server directory. |
| `CORE_FLAGS` | `--offline` | Extra arguments for `bloodcraft`, for example `--survival`, `--max-players 20` or `--server-jar server.jar`. `--offline` is needed for EaglercraftX joins because the bridge logs in without Mojang authentication. Clear it to use online mode for Java only; EaglercraftX joins then fail. |

`--server-jar PATH` points at a Minecraft server jar that the operator uploads; without it the world uses flat
terrain. Put extra plugin files in `plugins/`; they are kept across reinstalls.

## Process handling

`start.sh` runs both processes. The panel stop button (`^C`) asks the core to save and stop and stops the edge.
Console commands typed in the panel (for example `stop` or `op Alex`) reach the core's console. If either process
exits, the other one stops too and the server is shown as offline.

## What works now (honest status)

- **Java 26.4.1**: the full Bloodcraft server on the primary port.
- **EaglercraftX 1.8.8**: status, handshake and the minimal game bridge (login, join, position, nearby chunks,
  time, health, keep alive, chat from the client). Verified with a synthetic client (`tools/bridge_smoke.py`)
  against a running core only. No real EaglercraftX client was tested, and gameplay translation is partial: client
  movement and settings, block edits, entities and inventory do not work yet. See
  [docs/crossplay.md](../docs/crossplay.md).
- **Bedrock**: server-list ping only. The MOTD marks the server as not joinable. There is no Bedrock login or game
  bridge yet.

## Files

- `egg-scab.json`: the egg to import in the panel.
- `start.sh`: the program the egg starts; the release archive includes it.
