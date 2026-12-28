# Changelog

All notable changes to this project should be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Changes are tracked under **Unreleased** until a `v*` tag publishes a release.

## [Unreleased]

### Fixed

- Windows HID connections: the BlueZ profile is now registered with an explicit `PSM`, so the control-channel listener is actually opened. Previously every computer-initiated connection was refused with “PSM not supported”. Windows pairing and input verified working on a real host.
- Auto-reconnect no longer tears down an existing connection or overrides an active/waiting target when restoring the last host.
- Host-initiated (“Wait for computer”) connections are preserved instead of being disconnected and redialed.

### Added

- Debian package build with a GitHub release workflow that attaches `pi-keymou_VERSION_all.deb` to `v*` releases.
- Consumer Control HID support for mute, volume, playback, track navigation, and other common media keys.
- Explicit per-host shortcuts (F1–F10) with drag-and-drop dashboard reordering; shortcut follows card order.
- Click-to-connect host cards and a Forget action for removing computers and revoking bonds.
- Per-host connection modes: auto, host (“Wait for computer”), device (“Pi initiates”).
- Interruptible switching: selecting another computer aborts an in-flight connection attempt.
- Timed dashboard pairing window with confirmation/passkey prompts and automatic host enrollment.
- Optional 1602 I2C LCD status display showing the clock and active computer.
- Persistent last-host reconnection with configurable retry interval.
- Optional dashboard token; token-free trusted-intranet mode.
- Bluetooth socket security enforcement and connection diagnostics.

### Changed

- Mouse movement is batched per evdev read to reduce Bluetooth packet overhead.
- Host selections use stable addresses internally rather than mutable list positions.
- Initial Keymou prototype: Raspberry Pi USB keyboard/mouse capture forwarded as a Bluetooth Classic HID device; local dashboard; systemd unit; HID and switching unit tests.

### Changed

- Host shortcuts are explicit and editable; assigning an occupied shortcut swaps the two hosts.
- Dashboard supports forgetting a computer and selecting automatic, host-initiated, or device-initiated connection mode.
- Host selections use stable addresses internally rather than mutable list positions.
- Bluetooth transport is being hardened for incoming/outgoing connection races, security configuration, and diagnostics. Windows compatibility remains unverified.

### Known limitations

- Hardware prototype status; behavior may vary by BlueZ version and host OS.
- Ubuntu and one Windows host verified with keyboard and mouse input. Other stacks untested.
- One active host at a time; switching is not instantaneous.
- Not intended for BIOS/pre-boot or disk-unlock use.
