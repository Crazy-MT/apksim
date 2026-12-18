#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../work/vm"
src=../../scripts/mac-app
cp "$src"/{start,guest.py,lease} linux/
chmod +x linux/{start,lease}
python3 - <<'PY'
import zlib,struct
d=open('linux/boot/vmlinuz-virt','rb').read()
open('Contents/Resources/kernel','wb').write(zlib.decompress(d[struct.unpack_from('<I',d,8)[0]:],31))
PY
cp initrd Contents/Resources/boot.gz
(cd linux; find start guest.py lease legacy lib/modules -print | cpio -o -H newc |gzip -1) >> Contents/Resources/boot.gz
