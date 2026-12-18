#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p work/vm
bash scripts/mac-app/native.sh
bash scripts/mac-app/guest-libs.sh
image=ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f
id=$(docker create "$image")
trap 'docker rm "$id" >/dev/null' EXIT
docker export "$id" | docker run --rm -i --network none -v "$PWD/work/vm:/out" -v "$PWD/work/mac-linux:/native:ro" -v "$PWD/work/apksim.jar:/app.jar:ro" -v "$PWD/scripts/mac-linux/relay.py:/relay.py:ro" --entrypoint bash "$image" -ec '
mkdir /tree; cd /tree
tar xf - --exclude=dev
mkdir -p dev sys proc work tmp run
cp /native/libremote.so work/
cp /relay.py work/
cp -r /out/guest-libs/arm work/arm
cp /out/guest-libs/loader.jar work/
cp /out/libelfloader.so opt/apksim/work/runtime/
cp /app.jar opt/apksim/work/apksim.jar
echo "127.0.0.1 localhost apksim" >etc/hosts
mkfs.ext4 -q -F -d . /out/root.img 2304M'
mkdir -p work/vm/Contents/Resources
mv work/vm/root.img work/vm/Contents/Resources/
