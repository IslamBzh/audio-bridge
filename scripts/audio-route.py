#!/usr/bin/env python3
"""Manage only the Spotify-only playback sink and its chosen A2DP route."""
import argparse
import fcntl
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

SINK = "audio_bridge_spotify"
MARKER = "media.name=AudioBridgeBT"
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")
NODE = re.compile(r"[A-Za-z0-9_.:-]+")
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "audio-bridge"

def run(*cmd, timeout=5):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"{cmd[0]}: {exc}") from exc
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or
                           f"{cmd[0]} exited with status {proc.returncode}")
    return proc.stdout

def pulse_list(kind):
    return json.loads(run("pactl", "--format=json", "list", kind))

def selected():
    try:
        value = (STATE / "speaker").read_text().strip()
    except FileNotFoundError:
        return None
    if not MAC.fullmatch(value):
        raise RuntimeError("Invalid saved speaker address")
    return value

def save(address):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as out:
        name = out.name
        out.write(address + "\n")
    try:
        os.replace(name, STATE / "speaker")
    finally:
        Path(name).unlink(missing_ok=True)

def ensure_sink():
    if not any(i["name"] == SINK for i in pulse_list("sinks")):
        run("pactl", "load-module", "module-null-sink",
            f"sink_name={SINK}", "sink_properties='device.description=AudioBridgeSpotify priority.session=1'")

def routes():
    # Noble's pactl JSON omits module indices; the tab-separated short form includes them.
    result = []
    for line in run("pactl", "list", "short", "modules").splitlines():
        cols = line.split("\t", 3)
        if len(cols) < 3:
            continue
        index, name, argument = cols[:3]
        if (index.isdecimal() and name == "module-loopback"
                and f"source={SINK}.monitor" in argument.split()
                and MARKER in argument):
            result.append({"index": int(index), "argument": argument})
    return result

def remove_routes(entries):
    for entry in entries:
        run("pactl", "unload-module", str(entry["index"]))

def profile_name(card):
    profile = card.get("active_profile")
    return profile if isinstance(profile, str) else (profile or {}).get("name", "")

def matching_card(cards, address):
    prefix = "bluez_card." + address.replace(":", "_")
    return next((card for card in cards if card["name"].upper() == prefix.upper()), None)

def a2dp_sink(address):
    card = matching_card(pulse_list("cards"), address)
    active_a2dp = card and profile_name(card).startswith("a2dp-sink")
    prefix = "BLUEZ_OUTPUT." + address.replace(":", "_")
    for sink in pulse_list("sinks"):
        node = sink["name"]
        if not NODE.fullmatch(node) or not node.upper().startswith(prefix + "."):
            continue
        props = sink.get("properties", {})
        profile = str(props.get("api.bluez5.profile", ""))
        if profile.startswith("a2dp-sink") or (not profile and active_a2dp):
            return node
    return None

def request_a2dp(address):
    card = matching_card(pulse_list("cards"), address)
    if not card or profile_name(card).startswith("a2dp-sink"):
        return
    profiles = card.get("profiles", {})
    if isinstance(profiles, list):
        profiles = {v["name"]: v for v in profiles}
    options = sorted(p for p, v in profiles.items() if p.startswith("a2dp-sink")
                     and NODE.fullmatch(p) and v.get("available") != "no")
    if options:
        prefer = "a2dp-sink" if "a2dp-sink" in options else options[0]
        run("pactl", "set-card-profile", card["name"], prefer)

def route_matches(entries, node):
    index = next((s["index"] for s in pulse_list("sinks") if s["name"] == node), None)
    if index is None:
        return []
    inputs = {str(i.get("properties", {}).get("pulse.module.id", i.get("owner_module")))
              for i in pulse_list("sink-inputs") if i.get("sink") == index
              and i.get("properties", {}).get("media.name") == "AudioBridgeBT"}
    return [m for m in entries if str(m["index"]) in inputs
            and f"sink={node}" in m["argument"].split()]

def connect_route(address, *, explicit):
    # Do not detach a working old speaker while probing a new candidate.
    sink = a2dp_sink(address)
    if not sink or explicit:
        info = run("bluetoothctl", "info", address)
        if not re.search(r"^\s*Paired:\s+yes\s*$", info, re.M):
            raise RuntimeError("Pair this device first.")
        if not re.search(r"^\s*Connected:\s+yes\s*$", info, re.M):
            run("bluetoothctl", "--timeout", "6", "connect", address, timeout=8)
        request_a2dp(address)
        for _ in range(5):
            sink = a2dp_sink(address)
            if sink:
                break
            time.sleep(0.4)
    if not sink:
        raise RuntimeError("The speaker has no active A2DP playback sink.")
    ensure_sink()
    entries = routes()
    # Never use set-default-sink: no other user applications should move.
    matching = route_matches(entries, sink)
    if matching:
        remove_routes([entry for entry in entries if entry != matching[0]])
    else:
        # WirePlumber 0.4 delays non-Bluetooth linking for ~2s after a BT
        # node disappears. It can destroy the loopback's monitor leg in that
        # window. Retry both legs with their original exact targets.
        for attempt in range(3):
            remove_routes(routes())
            if a2dp_sink(address) != sink:
                raise RuntimeError("The selected A2DP sink disappeared before linking.")
            run("pactl", "load-module", "module-loopback", f"source={SINK}.monitor",
                f"sink={sink}", "source_dont_move=true", "sink_dont_move=true",
                f"sink_input_properties='{MARKER} node.dont-fallback=true'",
                "source_output_properties=node.dont-fallback=true")
            for _ in range(6):
                if route_matches(routes(), sink):
                    break
                time.sleep(0.25)
            else:
                continue
            break
        else:
            remove_routes(routes())
            raise RuntimeError("PipeWire could not link the chosen A2DP sink.")
    if explicit:
        save(address)
    return sink

def action(args):
    if args.init_audio:
        ensure_sink()
        return
    if args.forget or args.disconnect:
        address = args.forget or args.disconnect
        if selected() == address:
            (STATE / "speaker").unlink(missing_ok=True)
            remove_routes(routes())
        if args.disconnect:
            run("bluetoothctl", "--timeout", "6", "disconnect", address, timeout=8)
        return
    address = args.select or selected()
    if args.check:
        sink = a2dp_sink(address) if address else None
        if not sink or not route_matches(routes(), sink):
            raise RuntimeError("No selected A2DP playback route is active.")
        print(sink)
    elif address:
        try:
            print(connect_route(address, explicit=bool(args.select)))
        except RuntimeError:
            if not args.select:
                remove_routes(routes())
            raise

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--select", metavar="MAC")
    opts.add_argument("--forget", metavar="MAC")
    opts.add_argument("--disconnect", metavar="MAC")
    opts.add_argument("--init-audio", action="store_true")
    opts.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for attr in ("select", "forget", "disconnect"):
        value = getattr(args, attr)
        if value:
            value = value.upper()
            if not MAC.fullmatch(value):
                parser.error("invalid Bluetooth address")
            setattr(args, attr, value)
    os.umask(0o077)
    if not args.init_audio and not args.select and not args.forget and not args.disconnect and not args.check and not STATE.exists():
        return
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with (STATE / "route.lock").open("a") as lock:
            # Give a concurrent operation a bounded window to finish.
            for _ in range(32):
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("The Bluetooth route is busy. Try again.")
            action(args)
    except (RuntimeError, ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Audio Bridge: {exc}\n")

if __name__ == "__main__":
    main()
