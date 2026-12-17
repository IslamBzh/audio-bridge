# Audio Bridge Bluetooth panel

Demo on macOS: `python3 web/server.py --mock`, then open `http://127.0.0.1:8765`. The two fixtures are demo devices; no macOS Bluetooth access, changes, or persisted state. Run the tests with `python3 -m unittest discover -s web -v`.

Linux: run `python3 web/server.py` from the same unprivileged audio user's session as PipeWire and the bridge routing scripts. Python 3.10+, BlueZ bluetoothctl; Ubuntu 24.04 ships the 5.72 command family. Discovery searches Bluetooth Classic, then shows devices BlueZ knows about (some may be remembered rather than nearby). The speaker must be in pairing mode. The UI uses explicit pairing (no PIN entry supported), optional trust, then Connect. Successful Connect invokes the project's A2DP selector; Disconnect removes the remembered route if it is the selected speaker. An error from the routing script may leave Bluetooth connected without an active audio route.

Listen address is always loopback. From another computer use an SSH local tunnel under your normal server account, e.g. `ssh -N -L 8765:127.0.0.1:8765 audio-user@linux-host` and open the same numeric local URL. Do not publish this unauthenticated UI via a reverse proxy or forward it to the LAN. Any account with local access to that listener can operate it. Port changes use `--port 8765`.

[Ubuntu 24.04 bluetoothctl manual](https://manpages.ubuntu.com/manpages/noble/man1/bluetoothctl.1.html) · [BlueZ 5.72 command implementation](https://github.com/bluez/bluez/blob/5.72/client/main.c)
