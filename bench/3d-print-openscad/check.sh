#!/usr/bin/env bash
# Checks for the 3d-print-openscad task, run in the work dir: the same checks as the 3d-print task (its check.sh),
# with box.scad accepted as the script: in a copy of the work dir, a make_box.py that runs openscad on it stands in.
here=$(cd "$(dirname "$0")" && pwd)
if [ ! -f box.scad ]; then
    [ -f make_box.py ] || { echo "FAIL: neither box.scad nor make_box.py is in the repo"; exit 1; }
    exec bash "$here/../3d-print/check.sh"
fi
copy=$(mktemp -d)
trap 'rm -rf "$copy"' EXIT
cp -R . "$copy/w"
cd "$copy/w" || exit 1
printf '%s\n' 'import subprocess' 'import sys' \
    'sys.exit(subprocess.run(["openscad", "-o", "box.stl", "box.scad"], capture_output=True).returncode)' > make_box.py
bash "$here/../3d-print/check.sh" | sed 's/python3 -I -S make_box.py (standard library only)/openscad -o box.stl box.scad/; s/make_box.py/box.scad/g'
exit "${PIPESTATUS[0]}"
