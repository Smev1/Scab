# Working on Scab

Scab is a multi-edition Minecraft server built on a fork of Bloodcraft. The game core is Bloodcraft's Minecraft
26.4.1 server in Blood 0.0.19 (pinned in `workspace.blood`); new code adds cross-edition codecs, an edge process and
plugins. Blood is pre-alpha: run `blood guide`, `blood guide list` and `blood map --sig 'std.Vec.*'` instead of guessing
at syntax or `std` names. `docs/crossplay.md` describes the architecture and honest limits.

## Commands

```sh
blood pkg fetch

# Pure codec tests
blood test pkg/editions

# Standalone edge: check, build, smoke test
blood check apps/edge
blood build edge.main --release --opt s -o scab-edge
./scab-edge --eagler 8080 --bedrock 19132 --core 127.0.0.1:25565 &
python3 tools/edge_smoke.py 8080 19132

# Eaglercraft bridge join test (needs a running Bloodcraft core on --core)
python3 tools/bridge_smoke.py 8080

# Bedrock ping plugin (WASM)
blood build bedrock --release --opt s --target wasm32-unknown-unknown --emit cdylib -o plugins/bedrock.wasm

# Upstream core (needs about 7 GB of free RAM; CI builds this)
blood build bloodcraft.main --release -o bloodcraft
```

`blood test pkg/editions` runs the package's tests. `blood check apps/edge` is the fast compile check for the edge. If
you change core Bloodcraft packages, run the matching upstream tests and, where possible, `blood check && blood lint`.

Local plugin runtime: the built `bedrock.wasm` and `libwasmtime.so` go in the server's `plugins/` folder. The upstream
release binary run from `/tmp/bc-run` was used when the full core could not be compiled in this workspace.

## Rules

- Product code is Blood only. Do not add another runtime language.
- `pkg/editions` is pure: bytes in, bytes out, no sockets or files, no dependencies outside `std`.
- New network protocols go in `pkg/editions` with known-byte tests (`editions_tests.blood`). The edge and plugins call
  those codecs; they should not re-implement fields.
- WASM plugins use `pkg/plugin` and `pkg/plugin_wire` and declare their exports in `package.blood`.
- Never claim a client can join an edition until a bridge exists and a real client has been tested. Today the
  EaglercraftX bridge exists and a synthetic 1.8.8 client was verified to join a running Bloodcraft core
  (`tools/bridge_smoke.py`), but no real EaglercraftX client was tested and translation is partial; Bedrock is
  ping-only.
- Keep the upstream MIT license and credit. The original Bloodcraft README is in `docs/bloodcraft-readme.md`; upstream
  architecture notes are in `docs/architecture.md`.
- Do not commit build outputs, `plugins/`, worlds, or files from `.blood/`.
