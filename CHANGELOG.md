# Changelog

All notable changes to this project should be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Keymou does not publish versioned releases yet; changes are tracked under **Unreleased** until a release process exists.

## [Unreleased]

### Added

- Initial Keymou prototype: Raspberry Pi USB keyboard/mouse capture forwarded as a Bluetooth Classic HID device.
- Local dashboard for status, host switching, pause/resume, and pairing flow.
- systemd deployment unit and example configuration.
- HID and switching unit tests.

### Known limitations

- Hardware prototype status; behavior may vary by BlueZ version and host OS.
- USB keyboard input, mouse input, SDP registration, and a manually paired Ubuntu connection have worked on a Pi 3.
- Dashboard-based enrollment worked in testing, but input did not; Windows paired but refused the HID connection in at least one case. Windows interoperability still needs end-to-end testing.
- One active host at a time; switching is not instantaneous.
- Not intended for BIOS/pre-boot or disk-unlock use.
