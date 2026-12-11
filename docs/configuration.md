# Configuration reference

The service reads `/etc/keymou.json`. Start with [`config.example.json`](../config.example.json), not a copy of someone else's live configuration. JSON does not support comments.

| Key | Default if omitted | Meaning |
| --- | --- | --- |
| `adapter` | `hci0` | BlueZ adapter name |
| `listen` | `127.0.0.1` | Dashboard bind address; example uses `0.0.0.0` (all IPv4 interfaces) |
| `port` | `8080` | HTTP port |
| `token` | empty | Empty disables authentication; nonempty must be at least 24 characters. The example placeholder is rejected |
| `reconnect` | `true` | Retry the last selected host while disconnected |
| `last_host` | absent | Saved Bluetooth address of last selected host; normally managed automatically |
| `hosts` | `[]` | Ordered list of `{ "name": "Computer", "address": "AA:BB:CC:DD:EE:01" }`; maximum ten |
| `devices` | `[]` | Explicit evdev paths; empty automatically captures USB keyboard/mouse interfaces |
| `connect_on_start` | `false` | Legacy option: select first host at startup if no `last_host` is stored |

The service saves newly paired hosts and the last selected host back to this file. Writes use a temporary file and replacement with mode `0600`. Do not edit the file while a pairing or host selection is saving it. Stop the service first for manual changes, then start it again.

```sh
sudo systemctl stop keymou
sudo nano /etc/keymou.json
sudo chmod 600 /etc/keymou.json
sudo systemctl start keymou
```

## Access choices

- **Trusted LAN with token:** use a random token and firewall port 8080 to trusted clients. HTTP still exposes the token to network observers.
- **SSH tunnel:** set `listen` to `127.0.0.1`, then use `ssh -L 8080:127.0.0.1:8080 YOUR_USER@YOUR_PI_ADDRESS` and open `http://127.0.0.1:8080`.
- **Token-free intranet:** set `token` to `""`. This grants all reachable clients control over switching and pairing. Isolation is your responsibility.

Generate a token with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Never commit the live configuration.

## Host order and removal

Host order determines F1–F10 shortcuts. Dashboard enrollment appends a new host; re-pairing a known address updates its name without changing its slot. There is no dashboard delete/reorder UI yet.

To remove a host, stop Keymou, delete its entry from `hosts`, clear `last_host` if it refers to that host, and restart. If you also want to revoke the Bluetooth bond, run `sudo bluetoothctl remove HOST_BLUETOOTH_ADDRESS` and forget Keymou on the computer. Reordering entries changes shortcuts.

## Input selection

Use `ls -l /dev/input/by-id/` to find stable keyboard and mouse event paths. Explicit paths bypass the USB-only filter, but the device must still advertise keyboard keys or a left mouse button. Keymou is designed for one physical keyboard and one mouse; multiple interfaces on a composite device may be captured.
