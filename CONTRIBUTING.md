# Contributing to Keymou

Thanks for helping improve Keymou. This project turns a Raspberry Pi 3 running Raspberry Pi OS Lite into a Bluetooth Classic HID keyboard/mouse bridge for USB input devices. It is a hardware prototype, so clear reports and small, tested changes are especially useful.

## Before you start

- Read the [README](README.md) for setup, limitations, and troubleshooting.
- Keep changes focused. Automated GitHub Actions checks are planned; run the local checks below before submitting changes.
- Do not include private information in issues, logs, screenshots, or commits (Bluetooth addresses, local IPs, hostnames, tokens, passwords, Wi-Fi details, or personal names).

## Development setup

Keymou targets Linux/BlueZ on Raspberry Pi OS. The HID report logic can be developed on any machine with Python 3.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q keymou
```

Run these before opening a pull request. If you change behavior that needs hardware, note exactly what was and was not tested.

## Hardware testing notes

Useful validation on real hardware includes:

- pairing and reconnecting on each OS you touched;
- typing, modifiers, arrows, mouse movement/click/scroll;
- host switching in both directions;
- pause/resume;
- USB unplug/replug;
- host sleep/wake and Pi reboot when relevant.

Current known status (update docs if this changes): USB keyboard/mouse input, SDP registration, and a manually paired Ubuntu connection have worked on a Pi 3. Dashboard-based enrollment worked in testing, but input did not. On Windows, pairing was observed but the host refused the HID connection in at least one case; Windows interoperability still needs end-to-end testing.

When reporting hardware issues, include the Pi model/OS, BlueZ version, host OS, what you expected, what happened, and relevant service logs. Redact Bluetooth addresses and other private identifiers from logs before sharing.

## Reporting bugs and requesting features

- Use the GitHub issue templates.
- For bugs, include reproduction steps, logs/output, and hardware/OS details.
- For security-sensitive reports, follow [SECURITY.md](SECURITY.md) instead of opening a public issue with exploit details.

## Pull requests

- Keep PRs small and explain the user-visible behavior change.
- Link the related issue when there is one.
- Update `README.md`, `config.example.json`, or `CHANGELOG.md` when your change affects setup, config, or behavior.
- Add or update tests in `tests/` when practical. Pure HID/report logic belongs in unit tests; hardware-dependent behavior should be described in the PR test notes.

## License and contributions

Keymou is licensed under GPL-3.0-only (see [LICENSE](LICENSE)). By submitting a contribution (code, docs, or other material), you agree to license your contribution under the same GPL-3.0-only license. There is no Contributor License Agreement (CLA).
