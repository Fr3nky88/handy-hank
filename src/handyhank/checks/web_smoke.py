#!/usr/bin/env python3
"""Smoke check for a static web app (SPA): serves it locally, opens it with headless Chrome,
verifies that the expected texts appear in the page and that the console has no errors.

Usage: web_smoke.py --dist <build directory> [--path /login] [--expect "Login"]... [--ignore "regex"]...
Exits 0 if everything is fine, 1 otherwise.
"""

import argparse
import glob
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

ap = argparse.ArgumentParser()
ap.add_argument("--dist", required=True)
ap.add_argument("--path", default="/")
ap.add_argument("--expect", action="append", default=[])
ap.add_argument("--ignore", action="append", default=[r"Permissions policy violation: unload"])
ap.add_argument("--budget", type=int, default=8000, help="virtual milliseconds to load the page")
a = ap.parse_args()

root = os.path.abspath(a.dist)
if os.path.isdir(os.path.join(root, "browser")):  # Angular application builder output
    root = os.path.join(root, "browser")


def find_playwright():
    env = os.environ.get("HANDYHANK_PLAYWRIGHT_CORE")
    if env and os.path.isdir(env):
        return env
    try:
        out = subprocess.run(
            ["node", "-p", "require.resolve('playwright-core')"], capture_output=True, text=True, timeout=30
        )
        p = out.stdout.strip()
        if out.returncode == 0 and p:
            d = os.path.dirname(p)
            while d != "/" and os.path.basename(d) != "playwright-core":
                d = os.path.dirname(d)
            if os.path.basename(d) == "playwright-core":
                return d
    except Exception:
        pass
    pw = sorted(glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/playwright-core")), key=os.path.getmtime)
    return pw[-1] if pw else None


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *x, **k):
        super().__init__(*x, directory=root, **k)

    def send_head(self):
        if not os.path.exists(self.translate_path(self.path)):
            self.path = "/index.html"
        return super().send_head()

    def log_message(self, *x):
        pass


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()

chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
url = f"http://127.0.0.1:{port}{a.path}"
pw = find_playwright()
console, dom = [], ""
if pw and shutil.which("node"):
    # Playwright: reliable console levels (console.error, uncaught exceptions)
    js = """
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ headless: true, executablePath: process.env.CHROME || undefined });
  const p = await b.newPage(); const out = { console: [], text: '' };
  p.on('console', m => out.console.push(m.type().toUpperCase() + ': ' + m.text()));
  p.on('pageerror', e => out.console.push('ERROR: uncaught ' + e.message));
  await p.goto(process.argv[2], { waitUntil: 'networkidle', timeout: 60000 })
    .catch(e => out.console.push('ERROR: goto ' + e.message));
  await p.waitForTimeout(1500);
  out.text = await p.evaluate(() => document.documentElement.outerHTML);
  await b.close(); process.stdout.write(JSON.stringify(out));
})();"""
    env = dict(os.environ, NODE_PATH=os.path.dirname(pw), CHROME=chrome or "")
    r = subprocess.run(["node", "-e", js, "x", url], capture_output=True, text=True, timeout=180, env=env)
    try:
        res = json.loads(r.stdout)
        console, dom = res["console"], res["text"]
    except ValueError:
        console = ["ERROR: playwright failed: " + (r.stderr or r.stdout)[-500:]]
    errors = [line for line in console if line.startswith("ERROR") and not any(re.search(i, line) for i in a.ignore)]
else:
    if not chrome:
        sys.exit("Chrome/Chromium not found")
    prof = tempfile.mkdtemp(prefix="websmoke-")
    try:
        r = subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--user-data-dir=" + prof,
                "--enable-logging=stderr",
                "--v=0",
                f"--virtual-time-budget={a.budget}",
                "--dump-dom",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    dom = r.stdout
    console = [line for line in r.stderr.splitlines() if "CONSOLE" in line]
    errors = [
        line
        for line in console
        if re.search(r"error|uncaught|failed|exception", line, re.IGNORECASE)
        and not any(re.search(i, line) for i in a.ignore)
    ]
srv.shutdown()
missing = [e for e in a.expect if e not in dom]
text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", dom))).strip()

print(f"page {a.path}: {len(dom)} characters of DOM, visible text: {text[:200]!r}")
print(f"console messages: {len(console)}, errors: {len(errors)}")
for e in errors[:20]:
    print("  CONSOLE ERROR:", e[:300])
for m in missing:
    print("  MISSING EXPECTED TEXT:", m)
ok = bool(dom.strip()) and not errors and not missing
print("SMOKE OK" if ok else "SMOKE FAILED")
sys.exit(0 if ok else 1)
