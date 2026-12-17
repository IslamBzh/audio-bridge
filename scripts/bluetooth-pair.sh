#!/usr/bin/env bash
set -euo pipefail
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[[ "$(uname -s)" == Linux ]] || { echo 'Requires Linux / BlueZ.' >&2; exit 1; }
[[ $# == 1 && "$1" =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]] ||
  { echo 'Usage: bluetooth-pair.sh AA:BB:CC:DD:EE:FF' >&2; exit 2; }
bluetoothctl power on
bluetoothctl --agent NoInputNoOutput --timeout 35 pair "$1"
bluetoothctl --timeout 10 trust "$1"
bluetoothctl --timeout 10 connect "$1"
exec "$base/bluetooth-reconnect.sh" --select "$1"
