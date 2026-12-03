#!/usr/bin/env bash
# Fresh work dir for the research-offline task (a git repo): 20 saved web pages about a (fictional) ferry, some of
# them old, unofficial or wrong.
set -euo pipefail
mkdir -p "$1" && cp -R "$(dirname "$0")/files/." "$1" && cd "$1"
git init -q && git add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
