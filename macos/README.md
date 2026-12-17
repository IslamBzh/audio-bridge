# Quick test on macOS

This is a native librespot/CoreAudio test, not an emulation of Ubuntu, BlueZ or PipeWire.

```sh
bash macos/run.sh --version
bash macos/run.sh --smoke
bash macos/run.sh
```

The launcher prefers a trusted installed `librespot` (or an explicit absolute `LIBRESPOT_BIN`). If absent, on Apple Silicon macOS 15, 26 or 27 it downloads the matching official [Homebrew bottle](https://formulae.brew.sh/formula/librespot) of 0.8.0 into a private temporary directory, verifies the pinned SHA-256, and deletes only its own files on exit. No `brew install`, admin privileges, persistent login, or changes to Bluetooth settings. `--smoke` needs Python 3 and checks the receiver's local discovery HTTP endpoint, not visibility on your phone or actual playback.

1. Use a trusted LAN with both devices on the same network. Start the receiver. If macOS requests Local Network access, review the permission yourself; the script does not alter privacy settings.
2. In Spotify on your phone, select **Audio Bridge (Mac)** in Connect and start a song with your Premium account. Track playback, not merely seeing the receiver, is the acceptance check.
3. For a real Bluetooth audio test on Mac, pair your speaker in macOS Settings, select it in **Sound → Output before starting the launcher**, and confirm sound from it. The Linux web panel's demo mode does not control macOS Bluetooth.
4. Stop the receiver using Ctrl+C. To inspect multicast discovery separately, use `dns-sd -B _spotify-connect._tcp local.` and stop that command when done. Do not expose the receiver to the Internet.

[librespot upstream](https://github.com/librespot-org/librespot) documents that some Premium accounts can fail audio key retrieval (`audio key error 0 1`). Local discovery can still pass; it does not establish account compatibility.
