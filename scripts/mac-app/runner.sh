#!/bin/bash
set -eu
cd "$(dirname "$0")"
out=../../work/vm/Contents/MacOS/Runner
swiftc -target arm64-apple-macos13.0 vm.swift -o "$out"
codesign -fs - --entitlements vm.plist "$out"
