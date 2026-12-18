#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
j=work/jdk-24/Contents/Home/bin
out=work/vm/guest-libs
mkdir -p "$out"/{agent,arm}
while read -r sha path; do
    file=$out/arm/${path##*/}
    [[ -f "$file" ]] || curl -fLsS --retry 3 "https://repo.maven.apache.org/maven2/$path" -o "$file"
    echo "$sha  $file" | shasum -a 256 -c -
done <scripts/mac-app/arm32.sha256
"$j/javac" --release 22 -cp 'work/runtime/lib/*' -d "$out/agent" scripts/mac-app/LoaderAgent.java
printf 'Premain-Class: LoaderAgent\nCan-Retransform-Classes: true\n' >"$out/manifest"
"$j/jar" cfm "$out/loader.jar" "$out/manifest" -C "$out/agent" .
"$j/javac" --release 22 -cp "$out/arm/*" -d "$out/arm" scripts/mac-app/ArmGuest.java
