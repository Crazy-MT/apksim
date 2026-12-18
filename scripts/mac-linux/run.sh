#!/bin/bash
set -euo pipefail
[[ $# == 1 && -f "$1" ]] || { echo "usage: $0 path/to/app.apk" >&2; exit 2; }
apk="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
cd "$(dirname "$0")/../.."
name=${APKSIM_CONTAINER:-apksim-arm64}
volume=${APKSIM_VOLUME:-$name-data}
[[ $volume =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]+$ ]] || { echo "Expected a named data volume" >&2; exit 2; }
profile=${APKSIM_PROFILE:-hd}
case "$profile" in hd|fast|lite) ;; *) echo 'Expected hd, fast or lite' >&2; exit 2;; esac
net=none
if [[ ${APKSIM_ONLINE:-0} == 1 ]]; then net=bridge; fi
for f in work/mac-linux/{Window,libelfloader.so} work/apksim.jar; do
  [[ -f $f ]] || { echo "Missing $f. See scripts/mac-linux/README.md" >&2; exit 1; }
done
image=ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f
# The daemon, not necessarily the Mac, owns the render node. Never expose card
# devices or use --privileged. Probe before opening the window for a clear error.
graphics=(-e GALLIUM_DRIVER=softpipe -e LIBGL_ALWAYS_SOFTWARE=1)
launch=("$(command -v docker)" run)
if [[ ${APKSIM_ANGLE:-0} == 1 ]]; then
  [[ -z ${APKSIM_DRI:-} ]] || { echo "Select either APKSIM_ANGLE or APKSIM_DRI" >&2; exit 2; }
  sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/.android/sdk}}
  angle="$sdk/emulator/lib64/gles_angle"
  for f in "$angle"/{libEGL,libGLESv2}.dylib work/mac-linux/{AngleHost,libremote.so}; do
    [[ -f $f ]] || { echo "Missing $f. See scripts/mac-linux/README.md" >&2; exit 1; }
  done
  work/mac-linux/AngleHost "$angle" --probe </dev/null >/dev/null
  launch=("$(command -v python3)" "$PWD/scripts/mac-linux/angle/bridge.py"
          "$PWD/work/mac-linux/AngleHost" "$angle" "$(command -v docker)")
  graphics+=(-e APKSIM_ANGLE=1 -v "$PWD/work/mac-linux/libremote.so:/work/libremote.so:ro")
elif [[ -n ${APKSIM_DRI:-} ]]; then
  [[ $APKSIM_DRI =~ ^/dev/dri/renderD[0-9]+$ ]] || { echo "Expected /dev/dri/renderD<number>" >&2; exit 2; }
  graphics=(--device "$APKSIM_DRI:$APKSIM_DRI:rw")
  if ! docker run --rm --platform linux/arm64 --network none --cap-drop ALL --security-opt no-new-privileges \
      "${graphics[@]}" --entrypoint sh "$image" -c 'test -r "$1" && test -w "$1"' sh "$APKSIM_DRI"; then
    echo "Cannot access $APKSIM_DRI in Docker. Unset APKSIM_DRI to use softpipe." >&2
    exit 1
  fi
fi
exec work/mac-linux/Window "${launch[@]}" --rm -i --name "$name" \
  --network "$net" --platform linux/arm64 --security-opt no-new-privileges --cap-drop ALL --memory 4g \
  -e APKSIM_MAC_WEB=1 -e APKSIM_PROFILE="$profile" "${graphics[@]}" \
  -e APKSIM_NOCACHE=1 \
  -v "$PWD/work/mac-linux/libelfloader.so:/opt/apksim/work/runtime/libelfloader.so:ro" \
  -v "$PWD/work/apksim.jar:/opt/apksim/work/apksim.jar:ro" \
  -v "$PWD/scripts/mac-linux/relay.py:/work/relay.py:ro" -v "$apk:/work/live.apk:ro" \
  -v "$volume:/opt/apksim/work/cache/data" --entrypoint python3 \
  "$image" /work/relay.py
