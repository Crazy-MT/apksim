#!/bin/bash
set -euo pipefail
[[ $# == 1 && -f "$1" ]] || { echo "usage: $0 path/to/app.apk" >&2; exit 2; }
apk="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
cd "$(dirname "$0")/../.."
name=${APKSIM_CONTAINER:-apksim-arm64}
profile=${APKSIM_PROFILE:-hd}
case "$profile" in hd|fast|lite) ;; *) echo 'Expected hd, fast or lite' >&2; exit 2;; esac
net=none
if [[ ${APKSIM_ONLINE:-0} == 1 ]]; then net=bridge; fi
for f in work/mac-linux/{Window,libelfloader.so} work/apksim.jar; do
  [[ -f $f ]] || { echo "Missing $f. See scripts/mac-linux/README.md" >&2; exit 1; }
done
exec work/mac-linux/Window "$(command -v docker)" run --rm -i --name "$name" \
  --network "$net" --platform linux/arm64 --security-opt no-new-privileges --cap-drop ALL --memory 4g \
  -e APKSIM_MAC_WEB=1 -e APKSIM_PROFILE="$profile" -e GALLIUM_DRIVER=softpipe \
  -e LIBGL_ALWAYS_SOFTWARE=1 -e APKSIM_NOCACHE=1 \
  -v "$PWD/work/mac-linux/libelfloader.so:/opt/apksim/work/runtime/libelfloader.so:ro" \
  -v "$PWD/work/apksim.jar:/opt/apksim/work/apksim.jar:ro" \
  -v "$PWD/scripts/mac-linux/relay.py:/work/relay.py:ro" -v "$apk:/work/live.apk:ro" \
  -v "$name-data:/opt/apksim/work/cache/data" --entrypoint python3 \
  ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f /work/relay.py
