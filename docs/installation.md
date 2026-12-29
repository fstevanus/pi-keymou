# Installation and operation

[Back to project overview](../README.md)

Turn a wired USB keyboard and mouse attached to a Raspberry Pi 3 into a Bluetooth keyboard and mouse for an Ubuntu PC and Windows laptop. Runs on Raspberry Pi OS Lite, with no monitor or desktop on the Pi and no client software on the computers. Each computer uses its own display.

**Status: prototype under hardware testing.** Keyboard and mouse input verified working on Ubuntu and one Windows host with a Pi 3, including Windows pairing and connection after the PSM 17 listener fix. Other Bluetooth stacks and Pi models are untested; expect to collect logs and possibly adjust BlueZ compatibility before daily use. This is Classic Bluetooth HID, not BLE. One computer receives input at a time; switching disconnects and reconnects, so it is not instantaneous.

## Hardware

- Raspberry Pi 3 with Raspberry Pi OS Lite (Bookworm or newer recommended), power supply, and network access for setup/dashboard. Ethernet is recommended for the Pi 3 because Wi-Fi shares its radio with Bluetooth.
- Wired USB keyboard and mouse connected to the Pi.
- Bluetooth on each computer; add a USB Bluetooth adapter to the desktop if necessary.
- Pi Zero W is a possible later target but needs an OTG USB hub and separate hardware verification. Start with the Pi 3.

Bluetooth controls the computers; Wi-Fi/Ethernet is only needed for administration and the dashboard. Wayland versus X11 does not matter for this design. OS login and administrator prompts should treat a successfully paired device as a physical Bluetooth keyboard, but must be tested. Do not rely on it for BIOS or pre-boot disk unlock.

## 1. Install on the Pi

Enable SSH when preparing Raspberry Pi OS Lite and keep an SSH session open during setup. The service exclusively captures USB keyboard/mouse input, including input that would normally go to the Pi console.

### From a release package

Download the latest `.deb` from GitHub Releases and install it:

```sh
sudo apt install ./pi-keymou_VERSION_all.deb
```

The package installs `/opt/keymou`, `keymou.service`, and `/usr/share/keymou/config.example.json`. On first install it creates `/etc/keymou.json` with a random dashboard token, enables the service, and starts it. Read the generated token with:

```sh
sudo python3 -c 'import json; print(json.load(open("/etc/keymou.json"))["token"])'
```

Continue at **2. Reserve the Bluetooth HID profile**, then restart Keymou with `sudo systemctl restart keymou`. To update, install the newer `.deb` the same way; your `/etc/keymou.json` is kept.

### From source

Clone the repository on the Pi (install `git` first if needed), then run these commands from its root directory:

```sh
git clone https://github.com/fstevanus/pi-keymou.git
cd pi-keymou
```

```sh
sudo apt update
sudo apt install bluez python3-dbus python3-gi python3-evdev
sudo mkdir -p /opt/keymou
sudo cp -r keymou /opt/keymou/
sudo install -m 600 config.example.json /etc/keymou.json
sudo install -m 644 deploy/keymou.service /etc/systemd/system/keymou.service
```

The daemon currently runs as root to access `/dev/input`, grab input devices, and manage Bluetooth sockets. Only deploy source you trust.

## 2. Reserve the Bluetooth HID profile

BlueZ's normal input plugin can conflict with running the Pi as a keyboard. Use `systemctl cat bluetooth` to see the existing `ExecStart` and preserve the executable path and existing options when adding `--noplugin=input`.

```sh
sudo systemctl edit bluetooth
```

For Raspberry Pi OS installations using `/usr/libexec/bluetooth/bluetoothd`, enter:

```ini
[Service]
ExecStart=
ExecStart=/usr/libexec/bluetooth/bluetoothd --noplugin=input
```

Some releases use `/usr/lib/bluetooth/bluetoothd`; use the path shown by your system. Restart Bluetooth:

```sh
sudo systemctl daemon-reload
sudo systemctl restart bluetooth
```

This dedicates the Pi's adapter to the bridge; it disables BlueZ's normal Bluetooth input-host plugin. Your wired USB keyboard and mouse remain available to Keymou.

## 3. Configure and start

Generate a dashboard token:

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
sudo nano /etc/keymou.json
```

Replace `token` with that value. Leave `reconnect` enabled to reconnect to the last selected computer. Leave `hosts` empty for dashboard-based pairing; computers are added automatically. The dashboard binds to the local network on port 8080 with this example configuration. Use it on your trusted home network, do not forward the port to the internet. HTTP does not encrypt its token. For access through an SSH tunnel, set `listen` to `127.0.0.1` and run `ssh -L 8080:127.0.0.1:8080 pi@YOUR_PI_ADDRESS` on your computer.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now keymou
sudo systemctl restart keymou
sudo journalctl -u keymou -n 50 --no-pager
```

The running service advertises the HID service record required for the host to identify a keyboard and mouse.

## 4. Pair using the dashboard (recommended)

Open the dashboard, enter its token, and click **Pair a new computer**. The Pi becomes discoverable for two minutes. Select **Keymou** in the computer's Bluetooth settings, then respond to any confirmation or passkey prompt on the dashboard and computer. Only approve your own computer. Successful pairing automatically saves its name/address, assigns the next F-key shortcut, selects it, and closes pairing mode. No SSH or manual Bluetooth-address editing is needed.

The last selected computer is saved in `/etc/keymou.json`. With `reconnect` enabled (the default), Keymou retries that computer approximately every 15 seconds when disconnected, including after reboot. It does not switch to other computers that wake up. Set `reconnect` to `false` to disable retries. The config file must remain writable by the service.

For a fresh installation, leave `hosts` empty. Existing configured hosts keep their shortcut order. Remove example placeholder addresses from older configurations before using automatic enrollment.

### Manual pairing fallback

The following SSH-based procedure is for troubleshooting. The built-in dashboard agent should normally handle pairing instead; do not run another default agent at the same time.

## 4a. Pair both computers manually

From an SSH terminal on the Pi:

```sh
sudo bluetoothctl
```

At its prompt:

```text
power on
system-alias Keymou
agent KeyboardDisplay
default-agent
pairable on
discoverable on
```

On Windows, open **Settings → Bluetooth & devices → Add device → Bluetooth** and select **Keymou**. On Ubuntu, open **Settings → Bluetooth** and select **Keymou**. Pair one computer at a time. Answer authentication prompts in the `bluetoothctl` SSH session. If a host presents a passkey, enter that passkey in the agent prompt on the Pi when requested. Keep a working laptop keyboard or other input available during initial pairing.

At the Pi's `bluetoothctl` prompt, list paired devices and trust only your computers:

```text
 devices Paired
 trust AA:BB:CC:DD:EE:01
 trust AA:BB:CC:DD:EE:02
 discoverable off
 pairable off
 quit
```

Older BlueZ versions use `paired-devices` instead of `devices Paired`. Use the real Bluetooth addresses from that output in `/etc/keymou.json`, with your preferred names. Pairing may succeed while the host initially shows disconnected: Keymou accepts input connections only for the selected target.

```sh
sudo nano /etc/keymou.json
sudo systemctl restart keymou
```

Select a computer with the shortcut or dashboard. If desired, set `connect_on_start` to `true` to try connecting to the first configured computer on boot. If a computer is asleep or out of range, the reconnect worker retries the last selected computer; selecting it again also requests an immediate attempt.

## Updating

For a package install, download the newer `.deb` and run `sudo apt install ./pi-keymou_VERSION_all.deb`; your live configuration is kept.

From your repository checkout, review changes before installing them. Back up the live config somewhere private; do not place it in the repository.

```sh
git pull --ff-only
python3 -m unittest discover -s tests -v
sudo cp -a /etc/keymou.json /etc/keymou.json.backup
sudo systemctl stop keymou
sudo cp -r keymou /opt/keymou/
sudo install -m 644 deploy/keymou.service /etc/systemd/system/keymou.service
sudo systemctl daemon-reload
sudo systemctl start keymou
```

Do not overwrite your live configuration with the example during an update. Check the changelog for configuration changes. To roll back code, restore a known working checkout and reinstall its `keymou` directory; restore your private config backup only if needed.

## LCD status display (optional)

A standard HD44780 1602 LCD on a PCF8574 I2C backpack shows the current date/time on line 1 and the active computer (or `No connection`, `Switching…`, `Paused`, `Pairing mode on`) on line 2.

Wiring (typical backpack): VCC to 5V, GND to GND, SDA/SDL to the Pi's matching pins on the 40-pin header. Enable I2C (`sudo raspi-config nonint do_i2c 0`, then reboot) and install the driver:

```sh
sudo apt install python3-smbus2 i2c-tools
sudo i2cdetect -y 1   # backpack usually appears at 0x27 or 0x3F
```

Keymou probes 0x27 and 0x3F on startup. If neither responds, it logs `LCD disabled` and keeps running. Use the dashboard's **Enable LCD** / **Disable LCD** button to start or stop the display without restarting the service; the choice is saved to `/etc/keymou.json`. Set `"lcd": false` in the configuration to disable startup detection. A failed update disables the LCD for the current session rather than breaking input forwarding.

## Token-free intranet access

Set `"token": ""` in `/etc/keymou.json` and restart Keymou to open the dashboard without a login. The dashboard detects this automatically. Anyone who can reach port 8080 can then switch hosts, pause input, and approve pairing. Keep access limited to your trusted network (including IPv6/firewall rules); do not expose it publicly. Cross-site browser writes are rejected, but this is not a substitute for network access controls. Restore a random token of at least 24 characters to enable authentication again.

## Controls

| Action | Control |
| --- | --- |
| Select first computer | Ctrl + Alt + F1 |
| Select second computer | Ctrl + Alt + F2 |
| Select additional computers (up to 10) | Ctrl + Alt + F3 … F10 |
| Pause/resume forwarding | Ctrl + Alt + Esc |
| Dashboard | `http://YOUR_PI_ADDRESS:8080` |

The dashboard accepts the configured token and shows captured USB devices, connection status, errors, and computer buttons. A phone on your home Wi-Fi can open it too. The token stays in browser memory and must be entered again after reloading.

Switching releases keyboard keys and mouse buttons on the old connection, then connects to the selected host. Release held keys and press them again after switching. Ctrl/Alt modifier presses can reach the old computer before the F-key is detected, but the switching F-key is consumed. Pause releases the captured USB devices so keyboard and mouse input goes to the Pi locally; resume grabs them again and sends input to the selected computer. Keep SSH available for recovery if a device cannot be ungrabbed.

Automatic device discovery captures USB devices exposing keyboard keys or a left mouse button, and detects newly attached devices every two seconds. To restrict capture, put stable paths in `devices`, for example:

```json
"devices": [
  "/dev/input/by-id/usb-YOUR_KEYBOARD-event-kbd",
  "/dev/input/by-id/usb-YOUR_MOUSE-event-mouse"
]
```

Use `ls -l /dev/input/by-id/` to get real paths. Standard keyboard keys, modifiers, function keys, media controls (mute, volume, play/pause, stop, next/previous track, play, pause, record, rewind, fast-forward, and eject), five mouse buttons, relative motion, and vertical scrolling are supported. Horizontal scrolling, keyboard LED feedback, and more than six simultaneous non-modifier keys are not supported. Use one physical keyboard and mouse; merging multiple keyboards holding the same key is not implemented.

## Verification and troubleshooting

Development checks (no Pi or third-party Python modules needed for report tests):

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q keymou
```

On hardware, verify pairing on each OS, typing including shifted characters and arrows, mouse movement/clicks/scrolling, both switching directions with held keys, pause/resume, USB unplug/replug, host sleep/wake, and Pi restart. Check login and Windows elevation separately before relying on them.

```sh
sudo journalctl -u keymou -f
sudo journalctl -u bluetooth -n 100 --no-pager
systemctl status keymou bluetooth
```

If the service fails to bind or register its HID profile, confirm the input plugin is disabled and no other HID bridge is running. If pairing fails, remove the pairing on **both** sides and retry with the service running. Capture `sudo btmon` alongside service logs when diagnosing protocol compatibility. Logs/captures can include Bluetooth device identifiers.

To undo the setup, stop and disable `keymou`, remove only the Bluetooth override you added (normally `/etc/systemd/system/bluetooth.service.d/override.conf`), then run `sudo systemctl daemon-reload` and `sudo systemctl restart bluetooth`. Remove `/opt/keymou`, `/etc/keymou.json`, and `/etc/systemd/system/keymou.service` if no longer needed. For a package install, `sudo apt purge pi-keymou` removes the service, code, and `/etc/keymou.json`.
