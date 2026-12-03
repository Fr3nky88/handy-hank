#!/usr/bin/env bash
# Fresh work dir for the web-page task: an empty git repo. The check drives the page in headless Chrome through
# playwright-core, so the task needs node, playwright-core (as Hank's browser tool finds it) and Chrome or Chromium.
set -euo pipefail
command -v node >/dev/null || { echo "skip: this task needs node"; exit 77; }
pw=${HANDYHANK_PLAYWRIGHT_CORE:-}
[ -d "$pw" ] || pw=$(node -p "require.resolve('playwright-core')" 2>/dev/null | sed 's#\(.*/playwright-core\)/.*#\1#' || true)
[ -d "$pw" ] || pw=$(ls -dt "$HOME"/.npm/_npx/*/node_modules/playwright-core 2>/dev/null | head -n 1 || true)
[ -d "$pw" ] || { echo "skip: this task needs playwright-core (npm)"; exit 77; }
for c in "${CHROME:-}" /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser; do [ -x "$c" ] && break; done
[ -x "$c" ] || { echo "skip: this task needs Chrome or Chromium"; exit 77; }
mkdir -p "$1" && cd "$1"
git init -q && git -c user.name=bench -c user.email=bench@localhost commit -q --allow-empty -m start
