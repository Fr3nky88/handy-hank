#!/usr/bin/env bash
# Fresh work dir for the api-change task (a git repo): an app written for geokit 1.x, with geokit 2.0 in the repo.
set -euo pipefail
mkdir -p "$1" && cp -R "$(dirname "$0")/files/." "$1" && cd "$1"
git init -q && git add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
