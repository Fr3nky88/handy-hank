#!/usr/bin/env python3
"""Controllo di fumo per una web app statica (SPA): la serve in locale, la apre con Chrome headless,
verifica che nella pagina compaiano i testi attesi e che la console non abbia errori.

Uso: web_smoke.py --dist <cartella build> [--path /login] [--expect "Login"]... [--ignore "regex"]...
Esce con 0 se va tutto bene, 1 altrimenti.
"""
import argparse, glob, http.server, json, os, re, shutil, socket, subprocess, sys, tempfile, threading

ap = argparse.ArgumentParser()
ap.add_argument("--dist", required=True)
ap.add_argument("--path", default="/")
ap.add_argument("--expect", action="append", default=[])
ap.add_argument("--ignore", action="append", default=[r"Permissions policy violation: unload"])
ap.add_argument("--budget", type=int, default=8000, help="millisecondi di tempo virtuale per caricare la pagina")
a = ap.parse_args()

root = os.path.abspath(a.dist)
if os.path.isdir(os.path.join(root, "browser")):  # application builder di Angular
    root = os.path.join(root, "browser")


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *x, **k):
        super().__init__(*x, directory=root, **k)

    def send_head(self):
        if not os.path.exists(self.translate_path(self.path)):
            self.path = "/index.html"
        return super().send_head()

    def log_message(self, *x):
        pass


s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()

chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
url = f"http://127.0.0.1:{port}{a.path}"
pw = sorted(glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/playwright-core")), key=os.path.getmtime)
console, dom = [], ""
if pw and shutil.which("node"):
    # Playwright: livelli di console affidabili (console.error, eccezioni non gestite)
    js = """
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ headless: true, executablePath: process.env.CHROME || undefined });
  const p = await b.newPage(); const out = { console: [], text: '' };
  p.on('console', m => out.console.push(m.type().toUpperCase() + ': ' + m.text()));
  p.on('pageerror', e => out.console.push('ERROR: uncaught ' + e.message));
  await p.goto(process.argv[2], { waitUntil: 'networkidle', timeout: 60000 }).catch(e => out.console.push('ERROR: goto ' + e.message));
  await p.waitForTimeout(1500);
  out.text = await p.evaluate(() => document.documentElement.outerHTML);
  await b.close(); process.stdout.write(JSON.stringify(out));
})();"""
    env = dict(os.environ, NODE_PATH=os.path.dirname(pw[-1]), CHROME=chrome or "")
    r = subprocess.run(["node", "-e", js, "x", url], capture_output=True, text=True, timeout=180, env=env)
    try:
        res = json.loads(r.stdout)
        console, dom = res["console"], res["text"]
    except ValueError:
        console = ["ERROR: playwright non riuscito: " + (r.stderr or r.stdout)[-500:]]
    errors = [l for l in console if l.startswith("ERROR") and not any(re.search(i, l) for i in a.ignore)]
else:
    if not chrome:
        sys.exit("Chrome/Chromium non trovato")
    prof = tempfile.mkdtemp(prefix="websmoke-")
    try:
        r = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=" + prof,
                            "--enable-logging=stderr", "--v=0", f"--virtual-time-budget={a.budget}", "--dump-dom", url],
                           capture_output=True, text=True, timeout=120)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    dom = r.stdout
    console = [l for l in r.stderr.splitlines() if "CONSOLE" in l]
    errors = [l for l in console if re.search(r"error|uncaught|failed|exception", l, re.I) and not any(re.search(i, l) for i in a.ignore)]
srv.shutdown()
missing = [e for e in a.expect if e not in dom]
text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", dom))).strip()

print(f"pagina {a.path}: {len(dom)} caratteri di DOM, testo visibile: {text[:200]!r}")
print(f"messaggi di console: {len(console)}, errori: {len(errors)}")
for e in errors[:20]:
    print("  ERRORE CONSOLE:", e[:300])
for m in missing:
    print("  TESTO ATTESO MANCANTE:", m)
ok = bool(dom.strip()) and not errors and not missing
print("SMOKE OK" if ok else "SMOKE FALLITO")
sys.exit(0 if ok else 1)
