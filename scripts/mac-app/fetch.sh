#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p work/vm
cd work/vm
base=https://dl-cdn.alpinelinux.org/alpine/v3.22
fetch() {
    [[ -f "$1" ]] || curl -fLsS --retry 3 "$base/$2" -o "$1"
    echo "$3  $1" | shasum -a 256 -c -
}
# Cache both files. Alpine periodically replaces its netboot and kernel artifacts.
fetch linux.apk main/aarch64/linux-virt-6.12.122-r0.apk 2ecbf8a7f16832efa51e916b9bce0be6469be0b59df52228b2acefb55f42420d
fetch initrd releases/aarch64/netboot/initramfs-virt 0f7da92ca19e6b87b8f0a250e3ce84cc8335c16b2369b18d96f68cc486d638b8
mkdir -p linux
tar xzf linux.apk -C linux

# Apache HTTP APIs removed from the Android boot class path.
base=https://repo.maven.apache.org/maven2
mkdir -p linux/legacy
fetch linux/legacy/commons-codec-1.17.1.jar commons-codec/commons-codec/1.17.1/commons-codec-1.17.1.jar f9f6cb103f2ddc3c99a9d80ada2ae7bf0685111fd6bffccb72033d1da4e6ff23
fetch linux/legacy/commons-logging-1.2.jar commons-logging/commons-logging/1.2/commons-logging-1.2.jar daddea1ea0be0f56978ab3006b8ac92834afeefbd9b7e4e6316fca57df0fa636
fetch linux/legacy/httpclient-4.5.14.jar org/apache/httpcomponents/httpclient/4.5.14/httpclient-4.5.14.jar c8bc7e1c51a6d4ce72f40d2ebbabf1c4b68bfe76e732104b04381b493478e9d6
fetch linux/legacy/httpcore-4.4.16.jar org/apache/httpcomponents/httpcore/4.4.16/httpcore-4.4.16.jar 6c9b3dd142a09dc468e23ad39aad6f75a0f2b85125104469f026e52a474e464f
