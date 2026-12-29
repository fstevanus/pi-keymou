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
| `hosts` | `[]` | List of host objects (max ten). Each host has `name`, Bluetooth `address`, a `shortcut` number from 1–10 (F1–F10), and `connection_mode` (`auto`, `host`, or `device`; default `auto`). Legacy configs missing `shortcut` or `connection_mode` are normalized on load. |
| `lcd` | `true` | Show status on an I2C 1602 LCD if a backpack is attached; the dashboard can enable or disable it at runtime |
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

## Host shortcuts, connection mode, and removal

Each host has an explicit `shortcut` field (`1`–`10`, mapped to Ctrl+Alt+F1–F10). Shortcuts are independent of list order. When a new host is paired, Keymou assigns the first free shortcut automatically. Existing configs that predate shortcuts are migrated on load by keeping the current list-position mapping.

Each host also has a `connection_mode`:

- `auto` (default): Keymou may initiate outbound reconnection attempts for the selected/last host (current behavior).
- `host`: "Wait for computer" / host-initiated mode. Keymou selects the target but does not repeatedly force outbound reconnect attempts; it waits for the computer to connect back to the Pi. This is useful on platforms where the computer side must initiate HID reconnection.
- `device`: "Pi initiates". Keymou keeps using outbound connect attempts when switching/reconnecting.

The dashboard order defines shortcuts: the first card is Ctrl + Alt + F1, the second F2, and so on. Click a computer card to connect to it. Drag cards to reorder them; shortcuts update to match the new order (occupied slots are not swapped—order wins). Reordering is rejected while a switch is queued. The dashboard also has a **Forget** action (with confirmation) that revokes the BlueZ bond when present, disconnects only if that host is the active target, removes the saved host, and clears `last_host` when it referred to that host. Forgotten devices can be paired again. Forget is rejected while a switch is in flight/queued (safe default).

For manual removal, stop Keymou, delete the host entry from `hosts`, clear `last_host` if it refers to that host, and restart. If needed, also run `sudo bluetoothctl remove HOST_BLUETOOTH_ADDRESS`.

**Windows note:** Windows pairing, connection, and HID input are verified working on one tested host. Reconnection behavior can still vary by Windows build and Bluetooth driver state. If `auto`/`device` mode does not reconnect reliably after switching away and back, set that host to `host` ("Wait for computer") and initiate the connection from Windows Bluetooth settings/devices UI.

## Input selection

Use `ls -l /dev/input/by-id/` to find stable keyboard and mouse event paths. Explicit paths bypass the USB-only filter, but the device must still advertise keyboard keys or a left mouse button. Keymou is designed for one physical keyboard and one mouse; multiple interfaces on a composite device may be captured.
