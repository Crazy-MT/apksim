#!/bin/bash
# Input and reports travel over the Docker API. No host paths or daemon socket inside the test container.
set -euo pipefail
if [[ $# == 2 && $1 == --self-test ]]; then
    set -- "" "" "$2"
    APKSIM_ONLINE=0
    APKSIM_WEB_DOMAINS=""
    APKSIM_PROFILE=lite
elif [[ $# != 3 || ! -f $1 || ! -f $2 ]]; then
    echo 'usage: test.sh APP.apk PLAN.json NEW_REPORT_DIR | test.sh --self-test NEW_REPORT_DIR' >&2
    exit 2
fi
mkdir -p "$3"
[[ -z $(ls -A "$3") ]] || { echo 'Use an empty report directory' >&2; exit 2; }
network=none
if [[ ${APKSIM_ONLINE:-0} == 1 ]]; then network=bridge; fi
cid=$(docker create --init --network "$network" --cap-drop ALL --security-opt no-new-privileges \
    --shm-size=256m --memory="${APKSIM_MEMORY:-4g}" --pids-limit=512 \
    -e APKSIM_FLUTTER_SOFTWARE="${APKSIM_FLUTTER_SOFTWARE:-0}" \
    -e APKSIM_PROFILE="${APKSIM_PROFILE:-lite}" -e APKSIM_WEB_DOMAINS="${APKSIM_WEB_DOMAINS:-}" \
    -e APKSIM_ONLINE="${APKSIM_ONLINE:-0}" -e FAILURE_SCREEN="${FAILURE_SCREEN:-0}" \
    "${APKSIM_IMAGE:-apksim-e2e:local}")
tmp=$(mktemp -d)
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM
if [[ -n $1 ]]; then
    install -m 644 "$1" "$tmp/app.apk"
    install -m 644 "$2" "$tmp/plan.json"
    docker cp "$tmp/app.apk" "$cid:/input/app.apk"
    docker cp "$tmp/plan.json" "$cid:/input/plan.json"
fi
rc=0
docker start -a "$cid" || rc=$?
if (( rc != 0 )); then
    python3 "$(dirname "$0")/diagnostics.py" "$cid" "$tmp/evidence.json" || true
fi
docker cp "$cid:/reports/." "$3/" || rc=2
if [[ -s "$tmp/evidence.json" ]]; then mv -f "$tmp/evidence.json" "$3/engine-evidence.json"; fi
[[ -s $3/junit.xml && -s $3/result.json ]] || { echo 'Runner did not produce reports' >&2; exit 2; }
exit "$rc"
