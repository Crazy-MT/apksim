#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
out="$PWD/work/mac-linux"
mkdir -p "$out"
swiftc scripts/mac-linux/Window.swift -o "$out/Window"
swiftc scripts/mac-linux/Keypad.swift -o "$out/Keypad"
docker run --rm --platform linux/arm64 --network none --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD/native:/src/native:ro" -v "$out:/out" -w /src --entrypoint sh \
  ghcr.io/cirruslabs/flutter@sha256:8792ef0a357d99645620ea104accfa81b3780970418e116284be163e159b4c1f \
  -c 'J=/usr/lib/jvm/java-17-openjdk-arm64
      gcc -O2 -shared -fPIC -D_GNU_SOURCE -I"$J/include" -I"$J/include/linux" \
        -o /out/libelfloader.so native/elfloader.c native/linux/bionic_linux.c \
        native/linux/jnibridge_linux.c native/jnigraphics.c native/assets.c native/alooper.c -ldl -lpthread'
