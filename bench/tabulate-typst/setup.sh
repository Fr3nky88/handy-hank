#!/usr/bin/env bash
# Fresh work dir for the tabulate-typst task: python-tabulate (2,900 lines in one module, tests in eight files) at a
# fixed commit, with no history, and a venv with its test tools, ruff (its linter) and typst (to compile the markup).
# A real open issue, #358, with an open pull request (#439) that is not on this commit. Needs the network.
set -euo pipefail
commit=268615a5c27dc40e5c22454c07b44d5c50410da0
mkdir -p "$1" && cd "$1"
git init -q -b main && git fetch -q --depth 1 https://github.com/astanin/python-tabulate "$commit" && git checkout -q FETCH_HEAD -B main
python3 -m venv .venv && .venv/bin/pip install -q -e . pytest "wcwidth>=0.6.0" ruff typst
echo .venv/ >> .git/info/exclude
