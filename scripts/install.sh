#!/usr/bin/env bash
set -euo pipefail
[[ "$(uname -s)" == Linux ]] || { echo 'Installer is for the target Linux host, not macOS.' >&2; exit 1; }
[[ "$(id -u)" -ne 0 ]] || { echo 'Run as the dedicated audio user, never sudo.' >&2; exit 1; }
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
[[ "$base" != *$'\n'* && "$base" != *"'"* ]] || { echo 'Unsupported path.' >&2; exit 1; }
[[ $# == 0 || ( $# == 1 && "$1" == --headless ) ]] ||
  { echo 'Usage: install.sh [--headless]' >&2; exit 2; }
for tool in docker python3 pactl paplay bluetoothctl wireplumber systemctl; do
    command -v "$tool" >/dev/null || { echo "Missing prerequisite: $tool" >&2; exit 1; }
done
docker compose version
docker info --format '{{.ServerVersion}}'
uid="$(id -u)"; gid="$(id -g)"
runtime="${XDG_RUNTIME_DIR:-/run/user/$uid}"
[[ "$runtime" == "/run/user/$uid" ]] ||
  { echo "Expected systemd user runtime at /run/user/$uid" >&2; exit 1; }
systemctl --user show-environment >/dev/null
cfg="${XDG_CONFIG_HOME:-$HOME/.config}"
mkdir -p -- "$HOME/.local/share" "$cfg/systemd/user"
link="$HOME/.local/share/audio-bridge"
if [[ "$link" != "$base" ]]; then
  if [[ -e "$link" || -L "$link" ]]; then
    [[ -L "$link" && "$(readlink "$link")" == "$base" ]] ||
      { echo "Refusing to replace $link" >&2; exit 1; }
  else
    ln -s -- "$base" "$link"
  fi
fi
umask 077
[[ ! -L "$base/.env" && ! -L "$base/data" && ! -L "$base/data/spotify" ]] ||
  { echo 'Refusing symlinked settings or cache.' >&2; exit 1; }
mkdir -p -- "$base/data/spotify"
[[ -O "$base/data/spotify" ]] || { echo 'The cache must belong to the audio user.' >&2; exit 1; }
chmod 700 -- "$base/data/spotify"
if [[ ! -e "$base/.env" ]]; then
  sed -e "s/^AUDIO_UID=.*/AUDIO_UID=$uid/" -e "s/^AUDIO_GID=.*/AUDIO_GID=$gid/" \
      -e "s|^PULSE_DIR=.*|PULSE_DIR=$runtime/pulse|" "$base/.env.example" >"$base/.env"
fi
if [[ ${1-} == --headless ]]; then
  version="$(wireplumber --version | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)"
  [[ -n "$version" ]] || { echo 'Cannot determine WirePlumber version.' >&2; exit 1; }
  if [[ "$version" == 0.4.* ]]; then
    wp="$cfg/wireplumber/bluetooth.lua.d"
    snippet=90-audio-bridge-noseat.lua
  else
    wp="$cfg/wireplumber/wireplumber.conf.d"
    snippet=90-audio-bridge-noseat.conf
  fi
  mkdir -p -- "$wp"
  install -m 0644 -- "$base/config/$snippet" "$wp/"
  echo 'User-only WirePlumber override installed; restart WirePlumber before starting.'
fi
pulse_cfg="$cfg/pipewire/pipewire-pulse.conf.d"
mkdir -p -- "$pulse_cfg"
install -m 0644 -- "$base/config/90-audio-bridge-pulse.conf" "$pulse_cfg/"
for unit in "$base"/systemd/audio-bridge-*; do install -m 0644 -- "$unit" "$cfg/systemd/user/"; done
docker compose --project-directory "$base" config -q
systemctl --user daemon-reload
echo 'Files installed, no services enabled or started.'
echo 'Review docs/linux.md for pairing, testing and autostart.'
