#!/bin/bash
set -eu
src=$(dirname "$0")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed '/^final class Desktop:/,$d' "$src/Desktop.swift" >"$tmp/main.swift"
cat "$src/DropTest.swift" >>"$tmp/main.swift"
swiftc "$tmp/main.swift" -o "$tmp/test"
"$tmp/test" "$1"
