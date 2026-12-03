"""A single task run: state file, log, tmp dir under ~/.local/share/handyhank/runs/<id>/."""

import json
import os
import time

from .config import RUNS_DIR


class Run:
    def __init__(self, rid):
        self.id = rid
        self.dir = os.path.join(RUNS_DIR, rid)
        self.state_path = os.path.join(self.dir, "state.json")
        self.tmp = os.path.join(self.dir, "tmp")
        self.inbox = os.path.join(self.dir, "inbox")
        os.makedirs(self.tmp, exist_ok=True)
        os.makedirs(self.inbox, exist_ok=True)
        self.logf = open(os.path.join(self.dir, "log.txt"), "a")  # noqa: SIM115 - kept open for the run's lifetime

    def event(self, kind, **fields):
        with open(os.path.join(self.dir, "events.jsonl"), "a") as f:
            f.write(json.dumps({"t": time.time(), "kind": kind, **fields}) + "\n")

    def log(self, *a):
        s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
        self.logf.write(s + "\n")
        self.logf.flush()
        if os.environ.get("HANDYHANK_VERBOSE"):
            print(s, flush=True)

    def save(self, st):
        with open(self.state_path + ".tmp", "w") as f:
            json.dump(st, f)
        os.replace(self.state_path + ".tmp", self.state_path)

    def load(self):
        with open(self.state_path) as f:
            st = json.load(f)
        st.setdefault("segment", 1)  # runs saved before the dynamic budget
        st.setdefault("score", 0)
        st.setdefault("steps_done", [])  # runs saved before staged specs
        st.setdefault("cuts", 0)  # runs saved before the cut counter
        return st
