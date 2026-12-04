"""A single task run: state file, log, tmp dir under ~/.local/share/handyhank/runs/<id>/."""

import json
import os
import time

from .config import RUNS_DIR
from .secrets import mask


class Run:
    def __init__(self, rid):
        self.id = rid
        self.dir = os.path.join(RUNS_DIR, rid)
        self.state_path = os.path.join(self.dir, "state.json")
        self.tmp = os.path.join(self.dir, "tmp")
        self.inbox = os.path.join(self.dir, "inbox")
        os.makedirs(self.tmp, exist_ok=True)
        os.makedirs(self.inbox, exist_ok=True)
        self.secrets = {}  # values masked in the events and the log: set by `hank run`, then by every save and load

    def event(self, kind, **fields):
        fields = mask(fields, self.secrets)  # the foreman reads the events (watch, status)
        with open(os.path.join(self.dir, "events.jsonl"), "a") as f:
            f.write(json.dumps({"t": time.time(), "kind": kind, **fields}) + "\n")

    def log(self, *a):
        s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
        s = mask(s, self.secrets)  # the foreman may read the log
        with open(os.path.join(self.dir, "log.txt"), "a") as f:  # opened only to write: status and report only read
            f.write(s + "\n")
        if os.environ.get("HANDYHANK_VERBOSE"):
            print(s, flush=True)

    def save(self, st):
        self.secrets = st.get("secrets") or {}
        with open(self.state_path + ".tmp", "w") as f:
            json.dump(st, f)
        os.replace(self.state_path + ".tmp", self.state_path)

    def load(self):
        with open(self.state_path) as f:
            st = json.load(f)
        self.secrets = st.get("secrets") or {}
        return st
