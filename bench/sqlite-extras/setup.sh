#!/usr/bin/env bash
# Fresh work dir for the sqlite-extras task: sqlite-utils (11,500 lines of Python) at a fixed commit, with no history
# and a venv that has its test tools. A real open issue, #444, on a repo the models have not been shown. Needs the
# network: git fetches the one commit, pip the dependencies.
set -euo pipefail
commit=ced72c7bd160fd26a3475f3fdbcf1894436acb74
mkdir -p "$1" && cd "$1"
git init -q -b main && git fetch -q --depth 1 https://github.com/simonw/sqlite-utils "$commit" && git checkout -q FETCH_HEAD -B main
python3 -m venv .venv && .venv/bin/pip install -q -e . pytest hypothesis cogapp
echo .venv/ >> .git/info/exclude
