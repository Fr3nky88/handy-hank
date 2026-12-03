"""Run the benchmark tasks with a given hank and record one JSONL row per run.

Each task runs in a fresh work dir under bench/results/; its spec and hank's report are written next to that dir,
and the run's `hank stats` row and the result of its check.sh go to bench/results/<model>-<date>.jsonl."""

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parent
RESULTS = BENCH / "results"
SKIP = 77  # setup.sh exits with this when a tool the task needs is missing


def run_task(task, work, hank, model):
    """Run one task in the work dir; return its results row, or None if setup skips it (exit 77)."""
    proc = subprocess.run(["bash", str(task / "setup.sh"), str(work)], capture_output=True, text=True)
    if proc.returncode == SKIP:
        print(f"{task.name}: {proc.stdout.strip()}", flush=True)
        return None
    if proc.returncode != 0:
        raise SystemExit(f"{task.name}: setup failed (exit {proc.returncode})\n{proc.stdout}{proc.stderr}")

    spec = (task / "spec.yml").read_text().replace("{task}", str(task))
    spec += f"repo: {json.dumps(str(work))}\n"
    if model is not None:
        spec += f"model: {model}\n"
    spec_file = work.parent / f"{work.name}.yml"
    spec_file.write_text(spec)

    run = subprocess.run([hank, "run", str(spec_file)], capture_output=True, text=True)
    (work.parent / f"{work.name}.md").write_text(run.stdout + run.stderr)
    m = re.match(r"# handyhank (\S+):", run.stdout)  # the report's first line
    if not m:
        raise SystemExit(f"{task.name}: no run id in hank output\n{run.stdout}{run.stderr}")
    stats = json.loads(subprocess.run([hank, "stats", "--json", m[1]], capture_output=True, text=True).stdout)

    check = subprocess.run(["bash", str(task / "check.sh")], cwd=work, capture_output=True, text=True)
    failures = [line for line in (check.stdout + check.stderr).splitlines() if line.startswith("FAIL")]
    return {"task": task.name, "passed": check.returncode == 0, "failures": failures, **stats}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tasks", nargs="*", help="task folder names in bench/ (default: every folder with a spec.yml)")
    ap.add_argument("--hank", default="hank", help="the hank executable (default: hank)")
    ap.add_argument("--model", help="a model name from the hank config (default: its default model)")
    ap.add_argument("--repeat", type=int, default=1, help="runs of each task (default: 1)")
    args = ap.parse_args()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    RESULTS.mkdir(parents=True, exist_ok=True)
    if args.tasks:
        tasks = [BENCH / name for name in args.tasks]
    else:
        tasks = sorted(p for p in BENCH.iterdir() if p.is_dir() and (p / "spec.yml").exists())

    for r in range(1, args.repeat + 1):
        for task in tasks:
            work = RESULTS / f"{stamp}-{task.name}-{r}"
            row = run_task(task, work, args.hank, args.model)
            if row is None:
                continue
            model = str(row["model"])  # "inkling (inkling-2-mini, small)": the model id is inside the brackets
            mid = model.split("(", 1)[1].split(",", 1)[0].strip() if "(" in model else model
            mid = re.sub(r"[^\w.-]+", "-", mid)  # a file name, also for ids such as "org/model"
            with open(RESULTS / f"{mid}-{stamp[:8]}.jsonl", "a") as f:
                f.write(json.dumps({"run": r, **row}) + "\n")
            verdict = "pass" if row["passed"] else "FAIL"
            print(f"{row['task']} {r} {verdict} steps={row['steps']} minutes={row['minutes']}", flush=True)


if __name__ == "__main__":
    main()
