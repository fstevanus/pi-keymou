# Security Policy

Keymou is an early hardware prototype that captures USB input and exposes a local-network dashboard for Bluetooth host control/pairing. Please report security issues responsibly.

## Supported versions

Only the latest code on the default branch is currently supported with security fixes. There are no released versions with a separate security support window yet.

| Version | Supported |
| --- | --- |
| Default branch (`main`) | Yes |
| Older commits / forks | No |

## Reporting a vulnerability

**Do not open a public GitHub issue for a suspected vulnerability.**

Preferred: use GitHub's private vulnerability reporting for this repository if it is available:

- https://github.com/fstevanus/pi-keymou/security/advisories/new

If private vulnerability reporting is not enabled or you cannot access it, open a minimal public GitHub issue asking for a private contact channel. Do **not** include exploit details, proof-of-concept code, secrets, tokens, Bluetooth addresses, or other sensitive data in that public issue.

When you report privately, include:

- affected component (dashboard, pairing/agent, Bluetooth HID transport, config/permissions, etc.);
- impact and attack scenario;
- reproduction steps or proof of concept;
- affected version/commit and environment (Pi model, OS, BlueZ, host OS) when relevant;
- any suggested mitigation.

Please redact private addresses, hostnames, tokens, passwords, and personal information from logs and screenshots.

## What to expect

This is a small volunteer-maintained prototype. I will try to acknowledge reports and coordinate a fix when possible, but response times are not guaranteed. If a fix is made, the changelog/readme and commit history will document the change; please allow time for users to update before public disclosure.
