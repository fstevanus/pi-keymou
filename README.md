# Pi Keymou

**A headless Raspberry Pi USB-to-Bluetooth keyboard and mouse bridge.**

[![Tests](https://github.com/fstevanus/pi-keymou/actions/workflows/tests.yml/badge.svg)](https://github.com/fstevanus/pi-keymou/actions/workflows/tests.yml)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

Plug a keyboard and mouse into a Raspberry Pi, pair computers with the Pi, and select a computer using a shortcut or local web dashboard. No desktop is needed on the Pi, and no Keymou client application is required on the computers.

```text
USB keyboard ─┐                          ┌─ Ubuntu computer
              ├─ Raspberry Pi ─Bluetooth─┤  (one active host)
USB mouse ────┘          │               └─ Windows computer
                         └─ Local web dashboard
```

## Project status

**Experimental prototype—not a production KVM replacement.**

| Component | Current evidence |
| --- | --- |
| Raspberry Pi 3 Model B | Runs headlessly on a Debian 13-based Raspberry Pi installation, BlueZ 5.82 |
| Ubuntu host | Keyboard, mouse, scrolling, and reconnection after service restart have worked |
| Windows host | Pairing, connection (host- and Pi-initiated), and HID input verified working on one tested Windows host after the PSM 17 listener fix |
| Mouse smoothness | Movement batching implemented; latency and radio interference still need evaluation |
| Pi Zero W / other boards | Not verified; Zero W also needs a suitable USB OTG hub |
| Login, UAC, BIOS, disk unlock | Not verified; do not rely on pre-boot support |

Pairing is not the same as a working HID connection. The Bluetooth HID listener and connection handling are the sensitive parts; see [known issues and troubleshooting](docs/troubleshooting.md).

## Features

- Classic Bluetooth HID keyboard, common consumer media keys, and five-button mouse (not BLE).
- Headless USB input capture with device hot-plug detection.
- Local dashboard for host selection, pause/resume, and timed pairing.
- Two-minute pairing window with confirmation/passkey prompts.
- Automatic host enrollment and up to ten shortcut slots.
- Persistent last-host reconnection and configurable retry interval.
- Optional dashboard token; trusted-intranet deployments can disable it explicitly.
- Optional 1602 I²C LCD status display: clock plus the currently connected computer, so no dashboard is needed for a glance.
- No video switching or clipboard sharing; each computer keeps its own display.

## Getting started

You need a Raspberry Pi 3, a keyboard and mouse, Bluetooth on the target computer, and SSH access to the Pi. Ethernet is recommended to reduce Bluetooth/2.4 GHz Wi-Fi contention.

Install the latest `.deb` from [Releases](https://github.com/fstevanus/pi-keymou/releases):

```sh
sudo apt install ./pi-keymou_VERSION_all.deb
```

Or clone the repository and follow the **[installation and pairing guide](docs/installation.md)**. It also covers BlueZ configuration, dashboard access, recovery, and the manual source install.

**Keep another working input device and SSH available during setup.** Keymou exclusively captures the selected USB input devices. Its system service currently runs as root.

### Controls

| Action | Shortcut |
| --- | --- |
| Select first / second computer | Ctrl + Alt + F1 / F2 |
| Select additional computers | Ctrl + Alt + F3 … F10 |
| Pause or resume forwarding | Ctrl + Alt + Esc |

The dashboard is available at `http://YOUR_PI_ADDRESS:8080` with the example network binding. Switching requires a Bluetooth reconnection and is not instantaneous. Pausing releases the USB input devices so they work on the Pi; resume to send input to the selected computer again.

## Documentation

- [Installation, pairing, updates, and uninstall](docs/installation.md)
- [Configuration reference](docs/configuration.md)
- [Architecture and HTTP API](docs/architecture.md)
- [Troubleshooting and compatibility](docs/troubleshooting.md)
- [Contributing and hardware test checklist](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Changelog](CHANGELOG.md)
- [License notes](docs/licensing.md)

## Security and privacy

Never expose the dashboard directly to the internet. It can switch input and approve Bluetooth pairing. With an empty token, **anyone who can reach it can control these actions**. HTTP does not encrypt a token; use an SSH tunnel for untrusted networks. Cross-origin checks are defense in depth, not authentication or a firewall.

Do not publish `/etc/keymou.json`, Bluetooth bond files, tokens, or raw Bluetooth captures. Packet captures may contain keystrokes and pairing material. See [SECURITY.md](SECURITY.md).

## Development

The hardware-independent tests use Python's standard library:

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q keymou
```

The daemon additionally requires Linux, BlueZ, `python3-dbus`, `python3-gi`, and `python3-evdev`. Unit tests do not demonstrate Bluetooth interoperability. Pull requests with anonymized hardware test results are especially welcome.

## License

Copyright (c) Pi Keymou contributors.

Licensed under **GNU GPL version 3 only (`GPL-3.0-only`)**. See [LICENSE](LICENSE) for the complete terms and [license notes](docs/licensing.md) for the rationale and dependency considerations. Provided without warranty.
