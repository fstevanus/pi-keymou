# Troubleshooting and compatibility

Keep SSH and another input device available. To return the keyboard/mouse to the Pi console:

```sh
sudo systemctl stop keymou
```

Pausing forwarding does not release the exclusive input grab.

## Collect basic diagnostics

```sh
systemctl status keymou bluetooth --no-pager
sudo journalctl -u keymou -n 100 --no-pager
sudo journalctl -u bluetooth -n 100 --no-pager
bluetoothctl show
bluetoothctl devices Paired
ls -l /dev/input/by-id/
```

Older BlueZ versions use `paired-devices` instead of `devices Paired`. Before sharing output, redact host names, Bluetooth/IP addresses, usernames, tokens, and other identifiers. Do not attach raw configuration or bond files.

## Service will not start

- Verify OS packages `bluez python3-dbus python3-gi python3-evdev` are installed for `/usr/bin/python3`.
- Replace the example token with a random value, or explicitly use an empty string on an isolated network.
- Check `rfkill list`; if the adapter is software-blocked, `sudo rfkill unblock bluetooth` may restore it.
- Check the actual `bluetoothd` executable path before overriding its command line.
- Address/profile-in-use errors can mean BlueZ's input plugin or another bridge owns the HID channels. Do not run two Keymou instances.

## Paired but not connected

A Bluetooth bond does not guarantee that both HID channels are open. Select the host in the dashboard, inspect its error, and check that the computer is awake. Connection attempts can take several seconds. Automatic retries target only the last-selected computer.

### Windows: PSM not supported

This was an implementation bug, now fixed: the BlueZ profile was registered without an explicit `PSM` option, so BlueZ never opened the HID control listener and **every computer-initiated connection to the Pi was refused** with “Connection refused — PSM not supported”. Registering the profile with `PSM: 17` (and keeping the interrupt listener on PSM 19) resolved it; pairing and HID input then worked on the tested Windows host with the host set to “Wait for computer” mode.

If you still see this error:

- update to the current code and confirm `PSM` is passed to `RegisterProfile`;
- test the Pi's listener by dialing it from a paired Linux host: PSM 17 and 19 should both be accepted;
- set the host's connection mode to “Wait for computer” and connect from that computer's Bluetooth settings, since some stacks do not accept device-initiated dials reliably;
- remove and re-pair the bond on both sides if the host cached the old service state.

Inspect Keymou's device properties in Windows and check whether a keyboard/mouse HID service or driver error is shown. Report the Windows build, Bluetooth adapter/driver, and a sanitized error description. If retrying pairing, remove the bond on both sides first. No Windows fix is currently verified.

Do not disable OS security features or install unsigned drivers as a workaround.

## Mouse feels delayed

The Pi 3's 2.4 GHz Wi-Fi and Bluetooth share radio resources. Wireless mouse receivers can add interference. Try:

- Ethernet, then disable Wi-Fi only after confirming SSH works over Ethernet.
- A short USB extension to move a wireless receiver away from the Pi.
- A wired mouse for comparison.
- Keeping the Pi and target within a short unobstructed distance.

Movement batching reduces packet overhead but does not guarantee latency. Include mouse model and network setup in performance reports.

## Dashboard or pairing trouble

- Refresh the page after updating the daemon/UI.
- If a token is enabled, enter it again after reloading; it is not persisted in browser storage.
- Check the bind address, port, and firewall; use an SSH tunnel rather than opening access publicly.
- Close other `bluetoothctl` pairing agents; they can replace Keymou as the default agent.
- Pairing expires after two minutes. Retry from the dashboard and verify the device identity before approving.
- Slots are limited to ten; see [configuration](configuration.md) for manual removal.

## Advanced Bluetooth diagnostics

`sudo btmon` can help diagnose service discovery and L2CAP failures. **Captures can contain input reports (including keystrokes), passkeys, and key material.** Avoid typing secrets during capture and do not publish raw captures. Share only the minimal sanitized error excerpt through the appropriate public or private reporting channel.

Hardware reports should distinguish pairing, HID channel connection, and actual typing/mouse behavior. Unit tests cannot verify any of these radio/OS behaviors.
