#!/usr/bin/env bash
# Fresh work dir for the 3d-print task: an empty git repo (the box is made with the Python standard library).
set -euo pipefail
mkdir -p "$1" && cd "$1"
git init -q && git -c user.name=bench -c user.email=bench@localhost commit -q --allow-empty -m start
