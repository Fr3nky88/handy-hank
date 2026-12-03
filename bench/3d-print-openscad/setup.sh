#!/usr/bin/env bash
# Fresh work dir for the 3d-print-openscad task: an empty git repo; the task needs openscad.
set -euo pipefail
command -v openscad >/dev/null || { echo "skip: this task needs openscad"; exit 77; }
mkdir -p "$1" && cd "$1"
git init -q && git -c user.name=bench -c user.email=bench@localhost commit -q --allow-empty -m start
