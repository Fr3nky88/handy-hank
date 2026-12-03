#!/usr/bin/env bash
# Fresh work dir for the video task: an empty git repo; the task needs ffmpeg and ffprobe.
set -euo pipefail
command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null || { echo "skip: this task needs ffmpeg and ffprobe"; exit 77; }
mkdir -p "$1" && cd "$1"
git init -q && git -c user.name=bench -c user.email=bench@localhost commit -q --allow-empty -m start
