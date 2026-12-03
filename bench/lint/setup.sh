#!/usr/bin/env bash
# Fresh work dir for the lint task (a git repo): a small package that ruff check and ruff format reject.
set -euo pipefail
command -v ruff >/dev/null || { echo "skip: this task needs ruff on PATH"; exit 77; }
mkdir -p "$1" && cp -R "$(dirname "$0")/files/." "$1" && cd "$1"
git init -q && git add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
