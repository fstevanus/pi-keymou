# Architecture and API

## Data path

1. `keymou/app.py` discovers evdev devices and grabs them exclusively.
2. Keyboard events update a six-key HID report; consumer media keys use a separate Consumer Control report; queued relative mouse axes are combined before transmission. Click boundaries flush movement first.
3. `keymou/hid.py` builds reports and the matching keyboard, Consumer Control, and mouse HID descriptor without hardware dependencies.
4. `keymou/bluetooth.py` registers a Classic HID SDP record through BlueZ and sends reports over L2CAP.

BlueZ owns the HID control listener (PSM 17), while Keymou owns the interrupt listener (PSM 19). Outbound selection connects both channels. A GLib thread dispatches D-Bus callbacks; separate workers handle host switching, reconnection, and incoming interrupt connections. Locks and a generation counter protect transport changes. This remains prototype concurrency code, not a formal correctness guarantee.

## Pairing and persistence

A BlueZ `Agent1` advertises `KeyboardDisplay`. The dashboard opens a two-minute discoverable/pairable window. Pending confirmations and PIN/passkey entry are exposed through the API. A successful `Paired` property change during that window triggers host enrollment and selection. BlueZ stores bonds under its own system directory; Keymou stores host names/addresses and selection in its configuration.

The last-selected host is retried while disconnected. Reconnection does not choose other hosts automatically. Pairing mode suspends automatic retries; selecting another host remains an explicit action.

Per-host `connection_mode` controls outbound reconnect behavior: `auto`/`device` allow Pi-initiated connect attempts; `host` ("Wait for computer") does not repeatedly force outbound reconnects and avoids retry loops while that target is already selected/disconnected waiting for the computer to initiate. This is a pragmatic mode for platforms with unreliable host-side acceptance of Pi-initiated HID reconnection (Windows behavior is currently uncertain and not guaranteed).

## HTTP API

Implemented using Python's `ThreadingHTTPServer`; not intended for internet exposure. The browser UI is `keymou/dashboard.html` with no external script dependencies.

When a token is configured, all API requests require `Authorization: Bearer TOKEN`. POST requests require `Content-Type: application/json` and a JSON object no larger than 1024 bytes. Cross-site browser writes are rejected. Successful action requests return HTTP 202; this means accepted, **not** that Bluetooth connection or pairing has completed. Read status afterward.

| Method | Path | Body / result |
| --- | --- | --- |
| GET | `/` | Dashboard HTML |
| GET | `/api/status` | Target, connection/error state, pause/switch state, hosts, input names, pairing state |
| GET | `/api/paired` | BlueZ paired devices |
| POST | `/api/switch` | `{ "slot": 0 }` (legacy zero-based index) or `{ "address": "AA:BB:CC:DD:EE:FF" }` (preferred stable ID) |
| POST | `/api/host/shortcut` | `{ "address": "...", "shortcut": 1 }` (1–10). Reassigns a shortcut; occupied slots are swapped. |
| POST | `/api/host/mode` | `{ "address": "...", "mode": "auto"|"host"|"device" }`. Validates and saves per-host connection mode. |
| POST | `/api/host/forget` | `{ "address": "..." }`. Revokes BlueZ bond when present, disconnects only if active target, removes saved host, clears matching `last_host`. Rejected while a switch is in flight/queued. |
| POST | `/api/pause` | `{}`; toggles pause, not idempotent |
| POST | `/api/pair/start` | `{}`; opens pairing window |
| POST | `/api/pair/stop` | `{}`; closes pairing window |
| POST | `/api/pair/answer` | `{ "accept": true, "passkey": "123456" }`; passkey only when requested |

Pairing status includes `active`, `seconds_left`, `message`, `pending`, and `display`. Pending prompts identify a device and request kind; never approve an unfamiliar device. API structure is experimental and not versioned.

## Known implementation boundaries

- Six simultaneous non-modifier keys; rollover releases current state rather than implementing NKRO.
- Keyboard LED output is acknowledged but not propagated to the physical keyboard.
- Horizontal scrolling, clipboard, and display switching are not supported.
- Dropped input events trigger release handling; complete evdev state resynchronization is not implemented.
- Multiple keyboards holding the same key are not independently tracked.
- Some HID control requests and boot protocol are unsupported; interoperability needs more testing.
- Daemon shutdown relies on process/socket teardown; automatic reconnect and pairing have no exhaustive integration test suite yet.
