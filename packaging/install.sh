#!/usr/bin/bash
# Puts Texture Pack Merger's files under DESTDIR (shared by the .rpm, .deb and Arch builds).
#   install.sh DESTDIR VERSION
set -euo pipefail
dest=$1 version=$2
src=$(cd "$(dirname "$0")/.." && pwd)
install -Dm755 "$src/src/texture-pack-merger" "$dest/usr/bin/texture-pack-merger"
install -dm755 "$dest/usr/lib/texture-pack-merger/texture_merger"
install -m644 "$src"/src/texture_merger/*.py "$dest/usr/lib/texture-pack-merger/texture_merger/"
install -Dm644 "$src/data/formats.json" "$dest/usr/share/texture-pack-merger/formats.json"
install -Dm644 "$src/data/texture-pack-merger.desktop" "$dest/usr/share/applications/texture-pack-merger.desktop"
echo "$version" > "$dest/usr/share/texture-pack-merger/version"
