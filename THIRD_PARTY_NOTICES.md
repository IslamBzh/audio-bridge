# Third-party components

The code written for Audio Bridge is MIT-licensed (see `LICENSE`).
Referenced tools, Docker images, and OS packages are not relicensed under MIT.

| Component | Upstream licensing | How it is used |
| --- | --- | --- |
| [librespot](https://github.com/librespot-org/librespot/blob/dev/LICENSE) | MIT (project; dependencies are separately licensed) | Spotify Connect receiver, not an official Spotify product. |
| [GioF71/librespot-docker](https://github.com/GioF71/librespot-docker/blob/main/LICENSE) | Apache-2.0 for the upstream wrapper; the running image includes other packages under their own licenses | A separately pulled image; this repo does not rebrand or redistribute it. |
| [PipeWire](https://github.com/PipeWire/pipewire/blob/master/LICENSE) | Primarily MIT, with exceptions listed by upstream | Host audio subsystem. |
| [WirePlumber](https://github.com/PipeWire/wireplumber/blob/master/LICENSE) | MIT | Host audio routing. |
| [BlueZ](https://github.com/bluez/bluez) | Multiple licenses, including GPL/LGPL; see notices for the actual installed components | Host Bluetooth stack, not copied into this repository or the receiver container by this project. |
| [Python](https://docs.python.org/3/license.html) | PSF and bundled notices | Host interpreter for the local control panel. |

A public release contains project sources and deployment definitions only. Never
include a real `.env`, device identifiers, cached credentials, user logs or
saved audio. If publishing a derived receiver image rather than referencing
upstream, review notices and any source obligations for the exact image first.
The name and branding are independent. MIT does not grant access to Spotify
accounts, music, or audio keys, and it does not grant Spotify trademark rights.
