#!/usr/bin/env bash
# Runs inside the isolated Docker container defined by pipewire-noble.Dockerfile.
set -euo pipefail
export XDG_RUNTIME_DIR=$(mktemp -d)
export XDG_STATE_HOME=$(mktemp -d)
export XDG_CONFIG_HOME=$(mktemp -d)
mkdir -p "$XDG_CONFIG_HOME/pipewire/pipewire-pulse.conf.d"
cp /src/config/90-audio-bridge-pulse.conf "$XDG_CONFIG_HOME/pipewire/pipewire-pulse.conf.d/"
pipewire >/tmp/pipewire.log 2>&1 &
wireplumber >/tmp/wireplumber.log 2>&1 &
pipewire-pulse >/tmp/pulse.log 2>&1 &
for i in {1..40}; do if pactl info >/dev/null 2>&1; then break; fi; sleep .1; done
pactl info >/dev/null
pactl load-module module-null-sink sink_name=fallback >/dev/null
pactl set-default-sink fallback
bin=$(mktemp -d)
printf '%s\n' '#!/bin/sh' 'case "$1" in' 'info) printf "Paired: yes\\nConnected: yes\\n";;' '--timeout) exit 0;;' '*) exit 1;;' 'esac' > "$bin/bluetoothctl"
chmod +x "$bin/bluetoothctl"
export PATH="$bin:$PATH"
mac=02:00:00:00:00:01
synthetic=bluez_output.02_00_00_00_00_01.1
add_bt() { pactl load-module module-null-sink "sink_name=$synthetic" sink_properties=api.bluez5.profile=a2dp-sink; }
id=$(add_bt)
sleep .4
route=/src/scripts/bluetooth-reconnect.sh
"$route" --init-audio
"$route" --select "$mac" || { pactl -f json list sink-inputs; pactl -f json list sinks; pactl -f json list modules; exit 1; }
"$route" --check
/src/scripts/audio-test.sh
test "$(pactl get-default-sink)" = fallback
pactl unload-module "$id"
sleep .4
if "$route" --check 2>/dev/null; then echo 'Unexpected active route'; exit 1; fi
pactl -f json list sink-inputs | python3 -c 'import sys,json; assert not any(x["properties"].get("media.name")=="AudioBridgeBT" and x.get("sink") != 4294967295 for x in json.load(sys.stdin))'
id=$(add_bt)
sleep .4
"$route"
"$route" --check
"$route" --disconnect "$mac"
test ! -e "$XDG_STATE_HOME/audio-bridge/speaker"
if "$route" --check; then echo 'Unexpected route after disconnect'; exit 1; fi
echo 'PASS: stable Pulse sink, exact route, sample playback, lost device never routed to fallback, reconnect, explicit disconnect.'
