#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
docker build -f scripts/linux-e2e/Dockerfile -t "${APKSIM_IMAGE:-apksim-e2e:local}" "$@" .
