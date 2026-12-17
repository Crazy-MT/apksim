#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
base=${APKSIM_BASE_IMAGE:-apksim-e2e:local}
target=${APKSIM_IMAGE:-apksim-e2e:arm-on-x86}
[[ "$target" != "$base" ]] || { echo 'Choose a separate output image for ARM emulation.' >&2; exit 2; }
[[ "$(docker image inspect "$base" --format '{{.Os}}/{{.Architecture}}')" == linux/amd64 ]] || {
  echo 'Build the Linux amd64 E2E image first using scripts/linux-e2e/build.sh.' >&2
  exit 2
}
docker build --build-arg "RUNNER=$base" -f scripts/linux-e2e/arm-on-x86/Dockerfile -t "$target" "$@" .
