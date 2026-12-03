#!/usr/bin/env bash
# Fresh work dir for the data task (a git repo): a CSV of 61 orders over six months.
set -euo pipefail
mkdir -p "$1" && cp -R "$(dirname "$0")/files/." "$1" && cd "$1"
git init -q && git add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
