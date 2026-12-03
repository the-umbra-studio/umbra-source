#!/bin/sh
# Builds the Linux package into dist/
set -e
cd "$(dirname "$0")"
D=$(mktemp -d); chmod 755 "$D"
cp -r packaging/linux/. "$D"
mkdir -p "$D/usr/lib/umbra-studio" "$D/usr/share/doc/umbra-studio" dist
cp -r run.py umbra "$D/usr/lib/umbra-studio/"
cp LICENSE "$D/usr/share/doc/umbra-studio/copyright"
find "$D" -name __pycache__ -prune -exec rm -rf {} +
dpkg-deb --root-owner-group --build "$D" dist/umbra-studio_1.0.1_all.deb
rm -rf "$D"
