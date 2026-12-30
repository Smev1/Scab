#!/bin/bash
# Starts the Bloodcraft core and the Scab edge in one Pterodactyl container.
# The egg runs this script as: bash start.sh
set -u

cd /home/container || exit 1

CORE_PORT="${SERVER_PORT:-25565}"
EAGLER_PORT="${EAGLER_PORT:-8080}"
BEDROCK_PORT="${BEDROCK_PORT:-19132}"
WORLD_NAME="${WORLD_NAME:-world}"
# An empty value means online mode; only an unset variable gets the default.
if [ -z "${CORE_FLAGS+x}" ]; then CORE_FLAGS="--offline"; fi

./scab-edge --eagler "$EAGLER_PORT" --bedrock "$BEDROCK_PORT" --core "127.0.0.1:$CORE_PORT" </dev/null &
EDGE_PID=$!

# The core keeps the container's stdin so that console commands from the panel reach it.
# shellcheck disable=SC2086
./bloodcraft "0.0.0.0:$CORE_PORT" --world "$WORLD_NAME" $CORE_FLAGS <&0 &
CORE_PID=$!

STOPPING=0
stop() {
    STOPPING=1
    # The core catches SIGTERM and saves the world before it exits. The edge has no handler.
    kill -TERM "$CORE_PID" 2>/dev/null || true
    kill -TERM "$EDGE_PID" 2>/dev/null || true
}
trap stop INT TERM

# Wait until one process exits. A trapped signal makes wait return early while both
# processes may still be shutting down, so the loop then waits again.
while true; do
    DONE_PID=""
    wait -n -p DONE_PID "$CORE_PID" "$EDGE_PID"
    STATUS=$?
    # wait -p unsets DONE_PID when a signal interrupts it; ${DONE_PID:-} keeps set -u happy.
    if [ "${DONE_PID:-}" = "$CORE_PID" ] || [ "${DONE_PID:-}" = "$EDGE_PID" ]; then
        break
    fi
done

EXIT=$STATUS
if [ "${DONE_PID:-}" = "$CORE_PID" ]; then
    # The core exited first: a console `stop` or our stop signal.
    kill -TERM "$EDGE_PID" 2>/dev/null || true
    wait "$EDGE_PID" 2>/dev/null || true
else
    # The edge exited first. On a panel stop, report how the core ended; on a crash of
    # the edge, keep the edge's status.
    if kill -0 "$CORE_PID" 2>/dev/null; then
        kill -TERM "$CORE_PID" 2>/dev/null || true
    fi
    wait "$CORE_PID"
    CORE_STATUS=$?
    if [ "$STOPPING" -eq 1 ]; then EXIT=$CORE_STATUS; fi
fi
exit "$EXIT"
