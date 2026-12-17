#!/bin/bash
set -euo pipefail
umask 077

usage() {
  printf '%s\n' "Usage: $0 [--version | --smoke]" \
    '  (no flag)  Start the native Spotify Connect receiver until Ctrl+C.' \
    '  --version  Verify availability and print the librespot version.' \
    '  --smoke    Verify the local Zeroconf getInfo endpoint, then stop.' \
    'Optional: LIBRESPOT_BIN=/absolute/path/to/librespot and AUDIO_BRIDGE_NAME=Audio Bridge (Mac)'
}

case "${1:-}" in
  ''|--version|--smoke) (( $# <= 1 )) || { usage >&2; exit 2; } ;;
  -h|--help) usage; exit ;;
  *) usage >&2; exit 2 ;;
esac
[[ "$(uname -s)" == Darwin ]] || { echo 'Run this launcher on macOS.' >&2; exit 1; }
work="$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/audio-bridge-mac.XXXXXXXX")"
receiver_pid=''
cleanup() {
  if [[ -n "$receiver_pid" ]]; then
    kill -TERM "$receiver_pid" 2>/dev/null || true
    wait "$receiver_pid" 2>/dev/null || true
  fi
  /bin/rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -n "${LIBRESPOT_BIN:-}" ]]; then
  [[ "$LIBRESPOT_BIN" == /* && -f "$LIBRESPOT_BIN" && -x "$LIBRESPOT_BIN" ]] || {
    echo 'LIBRESPOT_BIN must be an absolute path to an executable.' >&2; exit 1;
  }
  binary="$LIBRESPOT_BIN"
elif binary="$(command -v librespot 2>/dev/null)" && [[ "$binary" == /* && -f "$binary" && -x "$binary" ]]; then
  :
else
  [[ "$(uname -m)" == arm64 ]] || {
    echo 'No pinned Intel bottle. Supply a trusted native librespot via LIBRESPOT_BIN.' >&2; exit 1;
  }
  major="$(/usr/bin/sw_vers -productVersion | /usr/bin/cut -d. -f1)"
  case "$major" in
    27) hash=28bb8d675fe59691e4bee6f1a31b682e68fe5252411ccfc5b710d434bcd4bfe1 ;;
    26) hash=7132ecdab43ddbf1ed6c0c79401fd335a20390c02b377b6d58cac6a81fec67d2 ;;
    15) hash=6146c0048e5addc89d937d7fec449f236f3cdea6252fff2231d493ccabcfdd5c ;;
    *) echo 'No pinned bottle for this macOS version. Set LIBRESPOT_BIN.' >&2; exit 1 ;;
  esac
  echo 'Downloading temporary, checksum-pinned Homebrew librespot 0.8.0…' >&2
  token="$(/usr/bin/curl -fsS --max-time 15 \
    'https://ghcr.io/token?service=ghcr.io&scope=repository%3Ahomebrew%2Fcore%2Flibrespot%3Apull' \
      | /usr/bin/plutil -extract token raw -o - -)"
  [[ -n "$token" ]] || { echo 'No anonymous GHCR pull token.' >&2; exit 1; }
  /usr/bin/curl -fLsS --max-time 60 -H "Authorization: Bearer $token" \
    "https://ghcr.io/v2/homebrew/core/librespot/blobs/sha256:$hash" -o "$work/librespot.tar.gz"
  unset token
  printf '%s  %s\n' "$hash" "$work/librespot.tar.gz" | /usr/bin/shasum -a 256 -c - >&2
  /usr/bin/tar -xf "$work/librespot.tar.gz" -C "$work" librespot/0.8.0/bin/librespot
  binary="$work/librespot/0.8.0/bin/librespot"
fi

# Do not inherit LIBRESPOT_* configuration, passwords, or caches from the host.
native=("/usr/bin/env" "-i" "HOME=$work" "TMPDIR=$work" "PATH=/usr/bin:/bin" "$binary")
if [[ "${1:-}" == --version ]]; then
  "${native[@]}" --version
  exit
fi

name="${AUDIO_BRIDGE_NAME:-Audio Bridge (Mac)}"
args=("--name=$name" --backend=rodio --device-type=speaker --bitrate=320 \
      --initial-volume=50 --disable-credential-cache --disable-audio-cache)
if [[ "${1:-}" == --smoke ]]; then
  command -v python3 >/dev/null || { echo 'python3 is required for --smoke.' >&2; exit 1; }
  port="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
  args+=("--zeroconf-port=$port")
  "${native[@]}" "${args[@]}" >"$work/receiver.log" 2>&1 &
  receiver_pid=$!
  for (( i=0; i<50; i++ )); do
    if /usr/bin/curl -fsS --max-time 1 "http://127.0.0.1:$port/?action=getInfo" \
         -o "$work/info.json" 2>/dev/null \
      && python3 -c 'import json,sys
with open(sys.argv[1]) as f: data=json.load(f)
sys.exit(0 if data.get("status") == 101 and data.get("remoteName") == sys.argv[2] else 1)' \
         "$work/info.json" "$name"; then
      printf 'Zeroconf getInfo OK: %s (localhost:%s). No Spotify account or playback tested.\n' "$name" "$port"
      exit
    fi
    kill -0 "$receiver_pid" 2>/dev/null || break
    sleep 0.2
  done
  echo 'The native receiver did not respond to the getInfo probe.' >&2
  cat "$work/receiver.log" >&2
  exit 1
fi

printf 'Look for %s in Spotify on the same trusted LAN. Stop with Ctrl+C.\n' "$name"
"${native[@]}" "${args[@]}" &
receiver_pid=$!
wait "$receiver_pid"
