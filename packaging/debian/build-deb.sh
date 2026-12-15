#!/usr/bin/bash
# Builds Texture Pack Merger's .deb (Debian, Ubuntu) into out/.  Usage: build-deb.sh VERSION
set -euo pipefail
version=$1
root=$(mktemp -d)
chmod 755 "$root"
packaging/install.sh "$root" "$version"
install -Dm644 LICENSE "$root/usr/share/doc/texture-pack-merger/copyright"
mkdir -p "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CONTROL
Package: texture-pack-merger
Version: $version-1
Architecture: all
Maintainer: MC OS <noreply@github.com>
Depends: python3, python3-pyqt6
Section: games
Priority: optional
Homepage: https://github.com/MCOperatingSystem/texture-pack-merger
Description: Merge Minecraft resource packs
 Load several Minecraft resource packs, see their textures side by side,
 pick which pack each texture comes from, and make one pack out of them,
 straight into a Minecraft instance if you like.
CONTROL
mkdir -p out
dpkg-deb --root-owner-group --build "$root" "out/texture-pack-merger_${version}-1_all.deb"
rm -rf "$root"
