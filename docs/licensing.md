# License choice and third-party dependencies

Pi Keymou uses **GNU General Public License version 3 only**, identified as `GPL-3.0-only`. The upstream repository already contained the GPLv3 text; it is retained unchanged. This project explicitly chooses version 3, without an “or any later version” grant.

## Why retain GPLv3?

GPLv3 is an established open-source copyleft license. It permits use, study, modification, redistribution, and commercial use. Generally, when distributing covered software or modified versions, distributors must preserve the required notices, provide corresponding source as required by the license, and license the covered work under GPLv3. Merely running a private modification does not itself require public source publication. GPL is not AGPL: network access alone does not impose AGPL-style source-offer terms.

This is a practical summary, not legal advice; the complete [LICENSE](../LICENSE) controls. Distribution of appliances, combined works, and third-party components can introduce additional obligations. Consult qualified advice for a commercial distribution if necessary.

## Copyright notices

The Free Software Foundation copyright at the top of `LICENSE` concerns the **license text**, not ownership of Pi Keymou. Do not replace it. Project notices identify Pi Keymou contributors without asserting ownership of dependencies. Contributors retain their applicable rights and submit contributions under the project's license.

Some implementation work was produced with AI coding assistance. Review, provenance checks, and functional tests remain important; this project does not represent that generated material has been exhaustively checked against all third-party sources.

## Dependencies and acknowledgments

Keymou uses the Linux input subsystem, BlueZ, D-Bus, GLib/PyGObject, python-dbus, and python-evdev, plus Python's standard library. These components are supplied separately by the operating system; their source is not vendored here. Each retains its own copyright and license. Consult installed package copyright files (typically `/usr/share/doc/PACKAGE/copyright`) and upstream terms for the exact versions you distribute.

The project relies on published Bluetooth HID and USB HID interfaces. It is not endorsed by Raspberry Pi, Bluetooth SIG, Microsoft, Canonical, or the maintainers of those dependencies. Product names identify compatibility targets, not certification.

Do not copy third-party code into the repository without documenting its source, compatible license, and required notices. A dependency acknowledgment is not a substitute for compliance when bundling binaries or OS images.
