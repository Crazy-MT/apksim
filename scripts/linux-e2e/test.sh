#!/bin/bash
# Keep CI and the standalone Skill on the same preflight and reporting path.
set -euo pipefail
runner="$(dirname "$0")/../../skills/apksim/scripts/run.py"
if [[ $# == 2 && $1 == --self-test ]]; then
    exec python3 "$runner" --self-test --output "$2" --failure-screen "${FAILURE_SCREEN:-0}"
elif [[ $# == 3 && $1 == --preflight ]]; then
    exec python3 "$runner" --preflight --apk "$2" --output "$3"
elif [[ $# != 3 ]]; then
    echo 'usage: test.sh APP.apk PLAN.json DIR | --self-test DIR | --preflight APP.apk DIR' >&2
    exit 2
fi
opts=(--profile "${APKSIM_PROFILE:-lite}" --failure-screen "${FAILURE_SCREEN:-0}")
if [[ ${APKSIM_FLUTTER_SOFTWARE:-0} == 1 ]]; then opts+=(--software); fi
if [[ ${APKSIM_ONLINE:-0} == 1 ]]; then opts+=(--online --web-domains "${APKSIM_WEB_DOMAINS:-}"); fi
exec python3 "$runner" --apk "$1" --plan "$2" --output "$3" "${opts[@]}"
