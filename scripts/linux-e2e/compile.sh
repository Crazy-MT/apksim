#!/bin/bash
# The matching base image provides Android framework classes and relocated dependencies.
set -euo pipefail
mkdir -p /tmp/classes /tmp/stubs
cpdir=/opt/apksim/work/runtime
python3 - <<'PYTHON'
from zipfile import ZipFile
with ZipFile("/opt/apksim/work/runtime/android-all-flat.jar") as src, ZipFile("/tmp/android.jar", "w") as dst:
    for name in src.namelist():
        if name.endswith(".class") and not name.startswith(("java/", "javax/crypto/", "javax/net/", "javax/security/", "javax/xml/", "org/w3c/", "org/xml/", "sun/", "jdk/")):
            dst.writestr(name, src.read(name))
PYTHON
cp="/tmp/android.jar:$(echo "$cpdir"/lib/*.jar | tr ' ' ':')"
compile() {
  find "$1" -name '*.java' > /tmp/sources
  java -Xmx2g -jar /tmp/ecj.jar -22 -proc:none -nowarn -encoding UTF-8 -cp "$cp:/tmp/stubs" -d "$2" @/tmp/sources
}
compile runtime/stubs /tmp/stubs
compile runtime/src/main/java /tmp/classes
cp -R runtime/src/main/resources/. /tmp/classes
python3 -m zipfile -c /tmp/apksim.jar /tmp/classes/*
