#!/usr/bin/env bash
# Checks for the video task, run in the work dir: the stream (ffprobe), then frames as raw pixels: black at the start
# and the end, half faded at 0.25 s and 2.75 s, and at 1.5 s the background color with white text in the middle.
python3 - <<'PY'
import json
import subprocess
import sys

W, H = 1280, 720
probe = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate",
     "-show_entries", "format=duration", "-of", "json", "title.mp4"], capture_output=True, text=True,
)  # fmt: skip
if probe.returncode:
    sys.exit("FAIL: title.mp4 is missing or not a video")
info = json.loads(probe.stdout)
want = {"codec_type": "video", "codec_name": "h264", "width": W, "height": H, "pix_fmt": "yuv420p",
        "r_frame_rate": "30/1"}  # fmt: skip
bad = [f"{k} is not {v}" for k, v in want.items() if info["streams"][0].get(k) != v]
if len(info["streams"]) != 1:
    bad.append("it has more than one stream (it must have no audio)")
if abs(float(info["format"]["duration"]) - 3) > 0.05:
    bad.append("the duration is not 3 s")


def frame(t):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(t), "-i", "title.mp4", "-frames:v", "1", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-"]  # fmt: skip
    raw = subprocess.run(cmd, capture_output=True).stdout
    return raw if len(raw) == W * H * 3 else bytes(W * H * 3)


def mean(raw):
    return sum(raw) / len(raw)


if not bad:
    mid = frame(1.5)
    full = mean(mid)
    if mean(frame(0)) > 12 or mean(frame(2.97)) > 12:
        bad.append("the first or the last frame is not black")
    if not all(0.25 * full < mean(frame(t)) < 0.75 * full for t in (0.25, 2.75)):
        bad.append("it does not fade in during the first 0.5 s and out during the last 0.5 s")
    corner = [sum(mid[(y * W + x) * 3 + c] for y in range(20, 40) for x in range(20, 40)) / 400 for c in range(3)]
    if any(abs(a - b) > 10 for a, b in zip(corner, (0x1B, 0x2A, 0x4A))):
        bad.append("the background at 1.5 s is not #1B2A4A")
    white = [i for i in range(W * H) if min(mid[i * 3 : i * 3 + 3]) > 200]
    xs, ys = [i % W for i in white], [i // W for i in white]
    if len(white) < 0.003 * W * H:
        bad.append("there is no white text at 1.5 s")
    elif abs((min(xs) + max(xs)) / 2 - W / 2) > 64 or abs((min(ys) + max(ys)) / 2 - H / 2) > 72:
        bad.append("the white text at 1.5 s is not centered")
print("\n".join("FAIL: " + b for b in bad))
raise SystemExit(1 if bad else 0)
PY
