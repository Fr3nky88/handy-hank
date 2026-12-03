#!/usr/bin/env bash
# Fresh work dir for the refactor task (a git repo): a statements package with three copies of the same parsing code
# and a module-level settings dict.
set -euo pipefail
mkdir -p "$1" && cp -R "$(dirname "$0")/files/." "$1" && cd "$1"
git init -q && git add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
