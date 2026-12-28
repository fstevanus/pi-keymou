#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
  echo "usage: $0 VERSION" >&2
  exit 2
fi
version="$1"
case "$version" in
  ''|*[!A-Za-z0-9.+~:-]*)
    echo "invalid Debian version: $version" >&2
    exit 2
    ;;
esac

root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
build="$root/build/deb"
stage="$build/pi-keymou_${version}_all"
rm -rf "$build"
mkdir -p "$stage/DEBIAN" "$stage/opt/keymou/keymou" \
  "$stage/usr/share/keymou" "$stage/lib/systemd/system" "$root/dist"

install -m 0644 "$root"/keymou/*.py "$root"/keymou/dashboard.html "$stage/opt/keymou/keymou/"
install -m 0644 "$root/config.example.json" "$stage/usr/share/keymou/config.example.json"
install -m 0644 "$root/deploy/keymou.service" "$stage/lib/systemd/system/keymou.service"
install -m 0755 "$root/deploy/deb/postinst" "$stage/DEBIAN/postinst"
install -m 0755 "$root/deploy/deb/prerm" "$stage/DEBIAN/prerm"
install -m 0755 "$root/deploy/deb/postrm" "$stage/DEBIAN/postrm"

cat > "$stage/DEBIAN/control" <<EOF
Package: pi-keymou
Version: $version
Section: misc
Priority: optional
Architecture: all
Depends: bluez, python3 (>= 3.11), python3-dbus, python3-gi, python3-evdev
Recommends: python3-smbus2, i2c-tools
Maintainer: Pi Keymou contributors <42508922+fstevanus@users.noreply.github.com>
Homepage: https://github.com/fstevanus/pi-keymou
Description: headless Raspberry Pi USB-to-Bluetooth keyboard and mouse bridge
EOF

output="$root/dist/pi-keymou_${version}_all.deb"
dpkg-deb --root-owner-group --build "$stage" "$output" >/dev/null
echo "$output"
