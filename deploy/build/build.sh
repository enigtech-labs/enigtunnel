#!/bin/sh
# Copyright 2026 Alvin Yang
# SPDX-License-Identifier: Apache-2.0
#
# Build both packages and SHA256SUMS: build.sh [--output DIR]   (default: dist/)
#
# Needs dpkg-deb; no root. The same commit gives the same files: every time in
# the packages is SOURCE_DATE_EPOCH if set, else the time of the commit.
set -eu
umask 022

root=$(cd "$(dirname "$0")/../.." && pwd)
output=$root/dist
packages="enigtunnel enigtunnel-server"

fail() {
    echo "build.sh: $*" >&2
    exit 1
}

case $# in
    0) ;;
    2) [ "$1" = --output ] && [ -n "$2" ] || { echo "usage: build.sh [--output DIR]" >&2; exit 2; }
       output=$2 ;;
    *) echo "usage: build.sh [--output DIR]" >&2; exit 2 ;;
esac

if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
    # Only a repository of this project counts, not one that surrounds it.
    top=$(git -C "$root" rev-parse --show-toplevel 2>/dev/null || true)
    if [ "$top" = "$root" ]; then
        SOURCE_DATE_EPOCH=$(git -C "$root" log -1 --format=%ct)
    else
        fail "not a git checkout: set SOURCE_DATE_EPOCH to the release time in seconds since 1970"
    fi
fi
case "$SOURCE_DATE_EPOCH" in
    ''|*[!0-9]*) fail "SOURCE_DATE_EPOCH must be a number of seconds: $SOURCE_DATE_EPOCH" ;;
esac
export SOURCE_DATE_EPOCH
# One thread, so that the number of processors cannot matter.
export DPKG_DEB_THREADS_MAX=1

field() {
    sed -n "s/^$2: //p" "$root/deploy/package/$1/control"
}

version=$(field enigtunnel Version)
case "$version" in
    ''|*[!0-9A-Za-z.+~-]*) fail "invalid version: $version" ;;
esac
for package in $packages; do
    [ "$(field "$package" Package)" = "$package" ] || fail "wrong package name in $package/control"
    [ "$(field "$package" Architecture)" = all ] || fail "wrong architecture in $package/control"
    [ "$(field "$package" Version)" = "$version" ] || fail "the packages have different versions"
    [ -s "$root/deploy/package/$package/copyright" ] || fail "$package has no copyright file"
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/out"
files=
for package in $packages; do
    stage=$work/$package
    cp -R "$root/src/$package" "$stage"
    find "$stage" -mindepth 1 \( -name '.*' -o -name '__pycache__' -o -name '*.pyc' \) -prune -exec rm -rf {} +
    mkdir "$stage/DEBIAN"
    mkdir -p "$stage/usr/share/doc/$package"
    cp "$root/deploy/package/$package/copyright" "$stage/usr/share/doc/$package/copyright"
    for name in control conffiles preinst postinst prerm postrm; do
        if [ -f "$root/deploy/package/$package/$name" ]; then
            cp "$root/deploy/package/$package/$name" "$stage/DEBIAN/$name"
        fi
    done

    # Modes do not depend on the working copy. The leading zeros clear setgid.
    find "$stage" -type d -exec chmod 00755 {} +
    find "$stage" -type f -exec chmod 0644 {} +
    find "$stage/DEBIAN" -type f -name 'p*' -exec chmod 0755 {} +
    if [ "$package" = enigtunnel ]; then
        chmod 0755 "$stage/usr/lib/enigtunnel/enigtunnel.py"
    fi
    find "$stage" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +

    file=${package}_${version}_all.deb
    dpkg-deb --build --root-owner-group -Zxz -z6 "$stage" "$work/out/$file" >/dev/null
    files="$files $file"
done
# shellcheck disable=SC2086  # the names hold no spaces
(cd "$work/out" && sha256sum $files > SHA256SUMS)

mkdir -p "$output"
cp "$work/out"/* "$output/"
cat "$output/SHA256SUMS"
