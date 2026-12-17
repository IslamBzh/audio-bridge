#!/usr/bin/env bash
set -euo pipefail
[[ "$(uname -s)" == Linux ]] || { echo 'Linux PipeWire test; use the Mac web mock for UI.' >&2; exit 1; }
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
"$base/bluetooth-reconnect.sh" --check
sample="$(mktemp --suffix=.wav)"
trap 'rm -f -- "$sample"' EXIT
python3 - "$sample" <<'PY'
import math, struct, sys, wave
with wave.open(sys.argv[1], 'wb') as f:
    f.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
    f.writeframes(b''.join(struct.pack('<h', int(1600 * min(i / 1000, (24000-i) / 1000, 1)
                      * math.sin(2 * math.pi * 440 * i / 48000))) for i in range(24000)))
PY
paplay --device=audio_bridge_spotify "$sample"
