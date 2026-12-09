"""The agent loop: one Agent per run, tools by name, pause/finish via exceptions, state saved after every step."""

import contextlib
import hashlib
import http.client
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Annotated

from .config import CFG, RUNS_DIR
from .models import (
    ASSUMED,
    REASONING_FIELDS,
    RENDERED,
    STALL,
    context_window,
    headers,
    limits,
    reasoning_growth,
    reply_room,
    resolve,
)
from .prompts import brief_first_message, brief_system_prompt, first_message, system_prompt
from .secrets import values as secret_values
from .stall import diagnose, stalled, step_key
from .toolkit import Finished, Pause, schema, tool, tools_of
from .tools import (
    IMAGES,
    Toolbox,
    changed_files,
    check_hints,
    check_map,
    diff_lines,
    flag_map,
    image_url,
    new_static_errors,
    offered,
    outside_spec,
    run_checks,
    run_diff,
    work_state,
)
from .util import cut

EXPLORE = {"read_file", "grep", "web_fetch", "web_search", "view_image"}  # read-only: count towards the block

NEUTRAL = {"bash_output", "update_plan"}  # neither exploring nor progress
ALIASES = {  # other agents' parameter names (Claude Code's, opencode's), which models learned: taken as Hank's
    "file_path": "path", "filePath": "path", "old_string": "old", "oldString": "old", "old_str": "old",
    "new_string": "new", "newString": "new", "new_str": "new",
}  # fmt: skip
BLOCKED = (
    "HARNESS: BLOCKED: {n} steps without a change to the work's files: the result of this call is withheld. "
    "Make the change the task needs with edit_file or write_file; if the work is done, call finish (it runs the "
    "checks); or ask the foreman with ask_foreman."
)
WARNING = (
    "WARNING: {n} steps without a change to the work's files; reading is blocked at {max}. "
    "Make the change the task needs, or call finish if the work is done."
)
WARNING_NONE = (
    "WARNING: {n} steps without a change to the work's files. Make the change the task needs, or call finish if "
    "the work is done."
)
PUT_BACK = (
    "HARNESS: this command put back to an older version (committed, or as at the run's start) files you had "
    "changed: {files}. Hank saved them from before the command; to get your changes back, run: {cps}. Never put "
    "your files back to an older version: to isolate a failure, copy the project aside and try there."
)
NO_TOOL = "HARNESS: You did not call any tool. Call the right tool for the next step (or finish)."
CUT = (  # after a cut, act: more analysis is what overflowed the reply (3d-print, task 16a)
    "HARNESS: Your reply was cut off because it was too long. Stop analysing: write your current draft to a file "
    "now with write_file or edit_file, even if unfinished, then run it. The checks and errors will tell you what "
    "is wrong."
)
BRIEF_LAST = (  # a brief has no checks that could earn it another segment (task 28: 50 steps read, no answer)
    "HARNESS: Your steps are used. Answer now with the map of what you read: call answer, each line citing "
    "path:line. No more reading."
)
BRIEF_FIX = (  # the A/B of 2026-12-07: a last map with 20 of 117 citations wrong was refused, and the brief paused
    "HARNESS: Last request: call answer with the map now. Fix the citations the refusal listed, if any: it says "
    "where each name is."
)
PAUSED = "Not executed: paused."
INTERRUPTED = "Interrupted: the run was stopped before this call finished."
STATIC_REFUSED = (
    "FINISH REFUSED: the static check finds errors this run added to the files it changed:\n{errors}\n"
    "Fix them, then call finish again."
)
SELF_REVIEW = (  # a new conversation: in the one that wrote the change the model defends its own choices
    "CODE REVIEW: another worker made the change below for the task that follows, and the checks pass. You did not "
    "write it: you are its reviewer, and it ships after you. Find what is wrong with it and fix it, in three parts."
    '\n\n1. THE TASK: for each requirement of the task (each "must" and "do not", each item of a list), find the '
    "line of the change that meets it, or add what is missing.\n\n"
    "2. EDGE CASES: try to break it: the checks try only some inputs. For each case below that applies to the "
    "change, write a test in the project's tests that tries it, run it, and when it fails fix the code, not the "
    "test:\n"
    "- more data than one batch, page, chunk or buffer of the code the change goes through (find its size there), "
    "with no item the change handles in the first batch: the first such item comes after it;\n"
    "- items the change handles mixed with items it does not, in either order, and a first item unlike the rest;\n"
    "- empty input, a single item, empty or missing values;\n"
    "- each new option together with each existing option that shares its code path, and with an input it does not "
    "apply to;\n"
    "- without the new options: the old behaviour, unchanged.\n"
    "Try each case on every command, function or entry point that reaches the changed code, not only on the ones "
    "the checks try. One case per test: a test that mixes cases can pass while one of them fails. A case that fails "
    "is a bug to fix, unless the goal says that input must fail: never write or change a test to expect the "
    "failure.\n\n"
    "3. STYLE: the change must read as if the project's maintainers wrote it. Find the project's rules and follow "
    "them: the configuration of its formatters and linters and the commands its CI or contributing guide runs (run "
    "them on the files the change touched), and the code around the change: names, structure, error handling, "
    "messages, docstrings, which test file each test belongs in, how the docs are written. Then the language's best "
    "practices: no duplicated code or tests (a helper, or a parametrized test where the project uses them), no dead "
    "code, nothing more complex than it needs to be. Keep a test for every distinct case.\n\n"
    "Work by writing: the diff is below, so write the first test before you read more, and read only what a failing "
    "test or a requirement points to.{blocked} What the task asks for stays. Run the checks, then call finish, and "
    "name in its summary what was missing, the bugs you found, the cases you tried and what you changed for style."
    "\n\n{task}\n\nTHE CHANGE (its diff against the run's start):\n{diff}"
)
BLOCKED_AT = " Reading is blocked after {n} steps in a row that change no file of the work."
MAX_NO_TOOL = 15
TOKENS_PER_CHAR = 0.3  # first guess; replaced by the ratio the server reports after each request


def head_commit(wt: str) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True).stdout.strip()


def saved_copy_path(run, step, rel):
    """The path of the saved copy as the model's terminal sees it (the run's tmp is /tmp under the sandbox on Linux)."""
    if CFG.get("sandbox", True) and sys.platform == "linux":
        return f"/tmp/hank-saved/{step}/{rel}"
    return str(Path(run.tmp, "hank-saved", str(step), rel))


def new_state(spec: dict, wt: str, run) -> dict:
    """Fresh run state: the task, counters and the first two messages."""
    brief = spec.get("brief")
    system = brief_system_prompt(wt, CFG.get("language", "en")) if brief else system_prompt(spec, wt, run.tmp)
    first = brief_first_message(spec, wt) if brief else first_message(spec, wt)
    st = {
        "spec": spec, "wt": wt, "status": "running", "started": time.time(), "base_commit": head_commit(wt),
        "step": 0, "segment": 1, "score": 0, "no_tool": 0, "cuts": 0, "since_progress": 0, "ring": [],
        "changed": {},
        "steps_done": [], "tokens": {"prompt": 0, "completion": 0, "requests": 0},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": first},
        ],
        "secrets": secret_values(spec),  # kept, so that a later `hank status` masks them without the variables
    }  # fmt: skip
    run.save(st)  # the state exists from the first second; the baseline checks can take minutes
    st["score"] = run_checks(spec, wt)[2]
    return st


REVIEW = "FOREMAN REVIEW of your finished work: fix what it names, then call finish again (the checks run again).\n"


def answer_pause(st: dict, answer: str) -> None:
    """Deliver the foreman's answer: the result of the pending tool call, or a user message if none is pending."""
    kind = st.pop("question_kind", "")
    head = {"search": "SEARCH RESULTS (from the foreman):\n", "review": REVIEW}.get(kind, "FOREMAN ANSWER:\n")
    if kind in ("budget", "review"):
        st["segment"] += 1  # the answer grants one more segment
    if "pending_call" in st:
        st["messages"].append({"role": "tool", "tool_call_id": st.pop("pending_call"), "content": head + answer})
    else:
        st["messages"].append({"role": "user", "content": head + answer})
    st.pop("question", None)
    st.pop("cause", None)  # the cause belongs to the pause that ends here
    st.update(status="running", since_progress=0, ring=[], cuts=0)  # a resume starts the cut counter again


def answer_open_calls(messages: list, text: str) -> None:
    """Give a result to the tool calls of the last assistant message that have none yet (after an interrupt)."""
    last = max(i for i, m in enumerate(messages) if m["role"] != "tool")
    done = {m["tool_call_id"] for m in messages[last + 1 :]}
    for c in messages[last].get("tool_calls", []):
        if c.get("id", "") not in done:
            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": text})


def size(messages: list) -> int:
    return sum(len(m["content"]) if isinstance(m["content"], str) else 3000 for m in messages)


def resent_field(messages: list) -> str | None:
    """The field of the reasoning llm() would send: of a message after the last user message; None if there is none."""
    last_user = max((i for i, msg in enumerate(messages) if msg["role"] == "user"), default=-1)
    return next((k for msg in messages[last_user + 1 :] for k in REASONING_FIELDS if msg.get(k)), None)


def llm(m, messages: list, tools: list, room=None) -> dict:
    body = {
        "model": m["model"],
        "temperature": m["temperature"],
        "max_tokens": room if room is not None else reply_room(m),
    }
    body.update(m["extra_body"])
    last_user = max((i for i, msg in enumerate(messages) if msg["role"] == "user"), default=-1)
    keep = m["send_reasoning"] is True  # reasoning of the current tool chain only, and only when asked for
    outgoing = [
        x if keep and i > last_user else {k: v for k, v in x.items() if k not in REASONING_FIELDS}
        for i, x in enumerate(messages)
    ]
    req = urllib.request.Request(
        m["url"],
        json.dumps({**body, "messages": outgoing, **({"tools": tools} if tools else {})}).encode(),
        headers(m),
    )
    for wait in [*m["retry_waits"], None]:
        try:
            with urllib.request.urlopen(req, timeout=m["timeout"]) as r:
                return json.load(r)
        except (OSError, http.client.HTTPException) as e:  # refused, dropped, timed out, HTTP errors
            http_error = isinstance(e, urllib.error.HTTPError)
            client = http_error and e.code < 500 and e.code != 429  # 429: busy, try later
            if wait is None or client:  # a 4xx gets the same answer, but LM Studio also sends 400 when its engine dies
                tries = "" if client else f" after {len(m['retry_waits'])} retries"
                detail = e.read().decode(errors="replace").strip()[:300] if http_error else ""
                raise Pause(
                    f"The model server failed{tries}: {e} {detail}\nOnce it works again, "
                    '`hank resume <id> "go on"` continues the run.',
                    "error",
                ) from e
            time.sleep(wait)


JUDGE = (
    "You are a judge checking finished work against the criteria in the user message. Look only at the files given; "
    "judge what you see, not what the files claim about themselves. Give a few short lines of reasons, "
    "then a last line that is exactly VERDICT: PASS if every criterion is met, else VERDICT: FAIL."
)


VERDICT = re.compile(r"VERDICT\W*(PASS|FAIL)", re.IGNORECASE)  # also **VERDICT: PASS** and the like


def judge(check, wt, m):
    """A fresh request to model m on the check's criteria and files: (passed, reason, usage; None without a request)."""
    files = check.get("files") or []
    if missing := [f for f in files if not Path(wt, f).is_file()]:
        return False, "missing file: " + ", ".join(missing), None
    images = [f for f in files if f.lower().endswith(IMAGES)]
    if images and not m["vision"]:
        why = f"the judge model {m['name']} has no vision (set vision: true in its config): "
        return False, why + ", ".join(images), None
    text = "CRITERIA:\n" + check["judge"]
    for f in [f for f in files if f not in images]:
        text += f"\n--- {f} ---\n" + cut(Path(wt, f).read_text(errors="replace"), 20000)
    parts = [{"type": "image_url", "image_url": {"url": image_url([Path(wt, f)])[0]}} for f in images]
    question = {"role": "user", "content": [{"type": "text", "text": text}, *parts]}
    reply = llm({**m, "temperature": 0}, [{"role": "system", "content": JUDGE}, question], [])
    answer, usage = reply["choices"][0]["message"].get("content") or "", reply.get("usage") or {}
    if not (verdicts := VERDICT.findall(answer)):
        return False, "no VERDICT line in the reply: " + answer[-500:], usage
    reason = "\n".join(line for line in answer.strip().splitlines() if not VERDICT.search(line))
    return verdicts[-1].upper() == "PASS", cut(reason, 1000), usage


def compact(messages: list, limit: int = 150_000, target: float = 0.6) -> None:
    """Keep the conversation small: only the latest image survives, then old tool results are shortened.

    Over the limit, shrink to target * limit in one pass, so old messages change rarely and the server's prompt
    cache stays valid for many steps (shrinking just below the limit would rewrite history on every step).
    """
    images = [m for m in messages if isinstance(m["content"], list)]
    for m in images[:-1]:
        m["content"] = " ".join(p.get("text", "") for p in m["content"] if p["type"] == "text") + " [old image removed]"
    total = size(messages)
    if total <= limit:
        return
    for m in messages[2:-8]:
        if total <= limit * target:
            break
        if m["role"] in ("user", "tool") and isinstance(m["content"], str) and len(m["content"]) > 600:
            total -= len(m["content"]) - 400
            m["content"] = m["content"][:400] + "\n...[old result shortened]"


class Agent:
    def __init__(self, run, st: dict):
        self.run, self.st, self.spec, self.wt = run, st, st["spec"], st["wt"]
        self.box = Toolbox(self.spec, self.wt, run)
        self.model = resolve(CFG, self.spec.get("model"))
        lim = limits(self.model, self.spec)
        self.max_steps = int(lim["max_steps"])
        self.max_explore = lim["max_explore"]
        self.plan_every = int(lim["plan_every"])
        self.max_segments = int(lim["max_segments"])
        self.stall = {k: lim[k] for k in STALL}
        self.known = None
        self.last_request = False  # a brief's last request: answer takes the map as it is, what does not check flagged
        self.tools = offered(tools_of(self.box, self), self.spec)
        if self.spec.get("brief"):  # a brief only reads: no tool that writes or runs commands
            self.tools = {n: f for n, f in self.tools.items() if n in ("read_file", "grep", "answer")}
        else:
            self.tools.pop("answer", None)  # answer closes a brief without the checks: never in an ordinary run
            if not self.model["vision"]:
                self.tools.pop("view_image")
        self.schemas = [schema(f) for f in self.tools.values()]
        params = {s["function"]["name"]: s["function"]["parameters"] for s in self.schemas}
        self.required = {n: p.get("required", []) for n, p in params.items()}
        self.params = {n: set(p.get("properties", {})) for n, p in params.items()}
        self.images: list = []
        self.st["model"] = f"{self.model['name']} ({self.model['model']}, {self.model['profile']})"
        self.hints = check_hints(self.spec, self.wt, RUNS_DIR)  # the paths that point at the hidden checks
        steps = [self.spec, *(self.spec.get("steps") or [])]
        self.check_cmds = [c["cmd"] for s in steps for c in s.get("checks") or [] if c.get("cmd")]

    # --- control tools (the work tools live in Toolbox)
    @tool
    def run_checks(self) -> str:
        """Run the acceptance checks defined by the foreman and return the outcome (finish runs them too)."""
        return self.checks()[1]

    @tool
    def ask_foreman(self, question: Annotated[str, "complete question with the context needed"]) -> str:
        """Ask the foreman (the agent that assigned the task) for a clarification, a decision or a fact you cannot
        verify. The run pauses until it answers."""
        raise Pause(question)

    @tool
    def update_plan(self, plan: Annotated[str, "one step per line, e.g. '[x] build green' / '[ ] test login'"]) -> str:
        """Write or update your work plan. Use it on long tasks: it is shown to you again periodically."""
        self.st["plan"] = plan
        return "plan updated"

    @tool
    def view_image(
        self,
        path: Annotated[str, "path of a png/jpg, e.g. a screenshot taken with browser"],
        more_paths: Annotated[list[str] | None, "other images to compare with it, shown side by side"] = None,
    ) -> str:
        """Look at an image; it arrives in the next message. Only the latest image stays in the conversation: to
        compare images, pass them in one call (more_paths) and they are shown side by side in one picture."""
        more = [more_paths] if isinstance(more_paths, str) else more_paths or []
        self.images.append(self.box.image_message([path, *more]))
        return "OK: image attached in the next message"

    @tool
    def answer(
        self,
        map: Annotated[
            str,
            "the map: short lines, each citing path:line or path:start-end, then the "
            "function or class name in backticks, then what it does; what calls what; what a change would touch",
        ],
    ) -> str:
        """Close a brief with the map of the code the question involves. Every citation is checked against the
        project; a map that cites no line, or cites a line that does not exist, is refused."""
        refusal = check_map(map, self.wt)
        if refusal and not self.last_request:
            return refusal
        raise Finished(flag_map(map, self.wt) if refusal else map, "")

    @tool
    def finish(self, summary: Annotated[str, "at most 5 short lines: what you did, what you could not verify"]) -> str:
        """Close the task (or its current STEP). It runs the acceptance checks itself and is refused if they fail."""
        ok, result, _ = self.checks()
        if not ok:
            return "FINISH REFUSED: checks fail.\n" + result
        errs = new_static_errors(self.spec, self.wt, list(self.st.get("changed", {})))
        if errs:
            self.run.event("static", errors=len(errs))
            return STATIC_REFUSED.format(errors="\n".join(errs[:30]))
        raise Finished(summary, result)

    def self_review(self, summary: str) -> bool:
        """With self_review on (the spec's value, else the config's), once per run, when the run would end: the
        conversation restarts with the whole task, the run's diff and the review message, with one more segment of
        steps. False otherwise."""
        st = self.st
        if not self.spec.get("self_review", CFG.get("self_review", False)) or st.get("self_reviewed"):
            return False
        st.update(self_reviewed=True, worker_summary=summary)
        steps = self.spec.get("steps") or []
        goals = [g.strip() for g in [self.spec.get("goal", ""), *(s.get("goal", "") for s in steps)] if g.strip()]
        task = first_message({**self.spec, "goal": "\n\n".join(goals), "steps": None}, self.wt)
        diff = run_diff(self.wt, st.get("changed", {}), st.get("base_commit", ""))
        self.run.event("self_review", diff_chars=len(diff))
        if len(diff) > 20000:
            diff = diff[:20000] + "\n" + "(cut at 20000 characters: read the files for the rest)"
        blocked = "" if self.max_explore is None else BLOCKED_AT.format(n=self.max_explore)
        first = {"role": "user", "content": SELF_REVIEW.format(blocked=blocked, task=task, diff=diff)}
        st.update(messages=[st["messages"][0], first], ring=[], since_progress=0, segment=st["segment"] + 1)
        st.pop("plan", None)
        self.run.log("== SELF REVIEW: the conversation restarts with the task and the diff")
        return True

    # --- loop
    def judge(self, check) -> tuple:
        """Judge a check with the spec's judge_model, else the config's, else the run's model; an event per request."""
        name = self.spec.get("judge_model") or CFG.get("judge_model")
        m, t = resolve(CFG, name) if name else self.model, time.time()
        passed, reason, usage = judge(check, self.wt, m)
        if usage is not None:  # a request was made; its tokens stay apart from the run's own
            verdict, secs = "PASS" if passed else "FAIL", round(time.time() - t, 1)
            tokens = {k: usage.get(k, 0) for k in ("prompt_tokens", "completion_tokens")}
            self.run.event("judge", name=check["name"], model=m["name"], verdict=verdict, secs=secs, **tokens)
        return passed, reason

    def checks(self) -> tuple:
        """Run the checks of the current spec step."""
        return run_checks(self.spec, self.wt, len(self.st["steps_done"]), self.judge)

    def next_step(self, summary: str) -> bool:
        """A step of a staged spec is done: restart the conversation at the next step (False on the last step)."""
        st, n = self.st, len(self.spec.get("steps") or [])
        if len(st["steps_done"]) + 1 >= n:
            return False
        st["steps_done"].append(summary)
        self.run.event("step_done", step=len(st["steps_done"]), of=n, summary=summary[:200])
        self.run.log(f"== STEP {len(st['steps_done'])} of {n} done; the conversation restarts at the next step")
        first = {"role": "user", "content": first_message(self.spec, self.wt, st["steps_done"])}
        # score None: a finished step is progress, so this segment ends with an extension (see end_segment)
        st.update(messages=[st["messages"][0], first], score=None, ring=[], since_progress=0)
        st.pop("plan", None)
        return True

    def call(self, name: str, args: dict) -> str:
        if (
            not self.spec.get("brief")
            and self.max_explore is not None
            and name in EXPLORE
            and self.st["since_progress"] >= self.max_explore
        ):
            return BLOCKED.format(n=self.st["since_progress"])
        if name not in self.tools:
            return f"ERROR: unknown tool '{name}'"
        params, args = self.params[name], dict(args)
        for k in [k for k in args if k not in params and ALIASES.get(k) in params and ALIASES[k] not in args]:
            args[ALIASES[k]] = args.pop(k)
        missing = [p for p in self.required[name] if p not in args]
        if missing:
            need = ", ".join(self.required[name])
            unknown = [k for k in args if k not in params]
            known = f" It takes no {', '.join(unknown)}." if unknown else ""
            return f"ERROR: {name} is missing {', '.join(missing)}; call it again with {need}.{known}"
        try:
            return self.tools[name](**args)
        except (Pause, Finished):
            raise
        except Exception as e:  # any tool failure goes back to the model as text
            return f"ERROR: {type(e).__name__}: {e}"

    def note(self, name: str, args: dict, changed: bool) -> str:
        """Bookkeeping after a tool call, plus the reminders appended to its result."""
        st = self.st
        if name not in NEUTRAL:
            if changed:
                st["since_progress"] = 0
            else:
                st["since_progress"] += 1
        note = f"\n\n[step {st['step']} of {st['segment'] * self.max_steps}]"
        if st.get("plan") and st["step"] % self.plan_every == 0:
            note += "\nYOUR PLAN:\n" + st["plan"]
        n = st["since_progress"]
        if not self.spec.get("brief") and n >= 10 and (self.max_explore is None or n < self.max_explore):
            text = WARNING_NONE.format(n=n) if self.max_explore is None else WARNING.format(n=n, max=self.max_explore)
            note += "\n" + text
        return note

    def read_inbox(self) -> bool:
        """Deliver the foreman's notes; True when the foreman asked to stop."""
        inbox = Path(self.run.inbox)
        if (inbox / "stop").exists():
            (inbox / "stop").unlink()
            self.st.update(status="needs_input", question="Stopped by the foreman.", question_kind="stop")
            return True
        for note in sorted(inbox.glob("*.txt")):
            text = note.read_text()
            self.st["messages"].append({"role": "user", "content": "FOREMAN NOTE (sent while you work):\n" + text})
            self.run.event("note", text=text[:200])
            note.unlink()
            self.st["ring"] = []  # stall detection looks at the steps since the last foreman message
        return False

    def measure_reasoning(self, field: str) -> None:
        """Measure once whether the chat template renders the reasoning: send_reasoning becomes True or False."""
        growth = reasoning_growth(self.model, field)
        keep = growth is not None and growth >= RENDERED
        self.model = {**self.model, "send_reasoning": keep}  # the run measures once
        self.run.event("send_reasoning", value=keep, growth=growth)
        why = f"the reasoning adds {growth} prompt tokens" if growth is not None else "the measure failed"
        self.run.log(f"send_reasoning auto: {'on' if keep else 'off'} ({why})")

    def request_reply(self, msgs):
        """Ask the model for its next reply and record the tokens and the reply event. Returns (choice, start time)."""
        st = self.st
        chars, t0 = size(msgs), time.time()
        room = reply_room(self.model)
        if st["cuts"]:  # after a cut, a quarter of the room: a cut that leads nowhere costs less
            room = min(max(room // 4, 1024), room)
        if self.model["send_reasoning"] == "auto" and (field := resent_field(msgs)):
            self.measure_reasoning(field)
        reply = llm(self.model, msgs, self.schemas, room=room)
        usage = reply.get("usage") or {}
        if usage.get("prompt_tokens"):
            st["tokens_per_char"] = usage["prompt_tokens"] / max(chars, 1)
        st["tokens"]["prompt"] += usage.get("prompt_tokens", 0)
        st["tokens"]["completion"] += usage.get("completion_tokens", 0)
        st["tokens"]["requests"] += 1
        extra = {}
        cost = usage.get("cost")
        if isinstance(cost, (int, float)):
            st["tokens"]["cost"] = st["tokens"].get("cost", 0.0) + cost
            extra["cost"] = cost
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        if isinstance(cached, int) and cached > 0:
            st["tokens"]["cached"] = st["tokens"].get("cached", 0) + cached
            extra["cached_tokens"] = cached
        choice = reply["choices"][0]
        message, secs = choice["message"], round(time.time() - t0, 1)
        calls = message.get("tool_calls") or []
        self.run.event(
            "reply",
            secs=secs,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            finish_reason=choice.get("finish_reason"),
            calls=len(calls),
            **extra,
        )
        if secs > 180:
            self.run.event("anomaly", what="slow", detail=f"{secs} s")
        return choice, t0

    def take_reply(self, msgs, choice, calls) -> bool:
        """Add the reply to the conversation and count cut replies; False when it has no tool call to run."""
        st = self.st
        message = choice["message"]
        cut = choice.get("finish_reason") == "length" and not calls
        if calls:
            st["cuts"] = 0  # a tool call means the model is acting again
        elif cut:
            st["cuts"] += 1
        else:
            st["cuts"] = 0
        field = next((k for k in REASONING_FIELDS if isinstance(message.get(k), str) and message[k]), None)
        reasoning = message[field] if field else ""  # OpenRouter, vLLM, Ollama's /v1 and Groq say reasoning
        content = message.get("content") or ""
        if cut and reasoning:  # a cut reply keeps its draft, so the next turn continues from it
            content += ("\n" if content else "") + reasoning[-4000:]
        msgs.append(
            {
                "role": "assistant",
                "content": content,
                **({"tool_calls": calls} if calls else {}),
                **({field: reasoning} if reasoning else {}),  # back under the key it came in: Ollama reads no other
            }
        )
        if not calls:
            st["no_tool"] += 1
            st["ring"].append([message.get("content") or "", None, False])
            self.run.log(f"[no tool {st['no_tool']}] {(message.get('content') or '')[:200]!r}")
            msgs.append({"role": "user", "content": CUT if cut else NO_TOOL})
            self.run.event("anomaly", what="cut" if cut else "no_tool")
            return False
        return True

    def run_calls(self, msgs, calls, t0) -> bool:
        """Run the reply's tool calls; False when one of them ended or paused the run."""
        st = self.st
        for i, call in enumerate(calls):
            st["step"] += 1
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError as e:
                name, args = f"invalid_arguments({e})", {}
            self.run.log(
                f"[{st['step']}] {round(time.time() - t0)}s {name} {json.dumps(args, ensure_ascii=False)[:300]}"
            )
            if name == "bash" or name in EXPLORE:  # a search for the hidden checks is noted, never refused
                text = str(args.get("command")) if name == "bash" else json.dumps(args, ensure_ascii=False)
                ran = text
                for cmd in self.check_cmds:  # running a check's command, which the first message shows, is no search
                    ran = ran.replace(cmd, "")
                ran = re.sub(re.escape(self.run.tmp) + r"(?!/\.\.)", "", ran)  # its own tmp, which the prompt names
                if any(hint in ran for hint in self.hints):
                    text = text[:120]
                    st.setdefault("check_searches", []).append(f"step {st['step']}, {name}: {text}")
                    self.run.event("check_search", step=st["step"], tool=name, text=text)
            t1, restart = time.time(), False
            other = name not in NEUTRAL and name not in EXPLORE  # progress if it changed a file of the work
            before = after = None  # a read step takes no state and keeps the last one for the next
            if other:
                before = self.known = work_state(self.wt, self.known)
            chg = st.setdefault("changed", {})
            if name == "bash" and other:
                for rel in list(chg):  # a copy of every file the run changed, saved from before the command
                    src = Path(self.wt, rel)
                    if src.exists():
                        dst = Path(self.run.tmp, "hank-saved", str(st["step"]), rel)
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
            try:
                result = self.call(name, args)
            except Pause as p:
                st.update(
                    status="needs_input", question=p.question, question_kind=p.kind, pending_call=call.get("id", "")
                )
                msgs += [{"role": "tool", "tool_call_id": c.get("id", ""), "content": PAUSED} for c in calls[i + 1 :]]
                result = "paused"
            except Finished as f:
                restart = (
                    "next step" if self.next_step(f.summary) else "self review" if self.self_review(f.summary) else ""
                )
                if not restart:
                    summary = f.summary  # after a self review: the worker's summary, then the reviewer's
                    if "worker_summary" in st:
                        summary = f"{st['worker_summary']}\nReview: {f.summary}"
                    st.update(status="done", summary=summary, checks=f.checks)
                    changed = {  # a file made and deleted again by the run is no change
                        r: d for r, d in st["changed"].items() if d is not None or Path(self.wt, r).exists()
                    }
                    st["notes"] = {
                        "outside": outside_spec(self.spec, list(changed)),
                        "diff_lines": diff_lines(self.wt, changed, st.get("base_commit")),
                        "budget": limits(self.model, self.spec)["diff_budget"],
                    }
                    self.run.event("notes", **st["notes"])
                    msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": "OK"})
                result = restart or "finished"
            if other:
                after = self.known = work_state(self.wt, self.known)
            files = changed_files(before, after) if other else []
            changed = bool(files)
            back = []
            if name == "bash" and before is not None:
                base = st.get("base_commit")
                # the files this step put back to an older version (committed, or as at the run's start)
                for rel in files:
                    if rel not in chg or rel not in after:
                        continue
                    digest = after[rel][2]
                    committed = None
                    if base:
                        r = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=self.wt, capture_output=True)
                        if r.returncode == 0:
                            committed = hashlib.sha256(r.stdout).hexdigest()
                    if digest == chg[rel] or (committed is not None and digest == committed):
                        back.append(rel)
                saved = Path(self.run.tmp, "hank-saved", str(st["step"]))
                keep = {saved / rel for rel in back}  # the other copies go, and the folders they leave empty
                for p in [*sorted(saved.rglob("*"), reverse=True), saved]:  # deepest first
                    with contextlib.suppress(OSError):  # a folder that still holds a kept copy stays
                        if p not in keep:
                            p.unlink() if p.is_file() else p.rmdir()
            for rel in files:  # the run's first change keeps its digest; a file that did not exist gets None
                chg.setdefault(rel, before[rel][2] if rel in before else None)
            if (
                name == "bash"
                and self.max_explore is not None
                and st["since_progress"] >= self.max_explore
                and not changed
            ):
                result = BLOCKED.format(n=st["since_progress"])  # the command ran; its output is withheld
            if name == "bash" and back:
                cps = " && ".join(
                    f"cp {shlex.quote(saved_copy_path(self.run, st['step'], rel))} {shlex.quote(rel)}" for rel in back
                )
                result += "\n" + PUT_BACK.format(files=", ".join(back), cps=cps)
            head = result.splitlines()[0][:160] if result else ""
            args_json = json.dumps(args, ensure_ascii=False)[:200]
            self.run.event(
                "step", step=st["step"], tool=name, args=args_json, secs=round(time.time() - t1, 1), result=head
            )
            if restart:
                break  # a new conversation (next step, self review): the rest of this turn belongs to the old one
            if st["status"] != "running":
                return False
            st["ring"].append(step_key(name, args, head))
            if head.startswith(("ERROR", "HARNESS: BLOCKED")):
                self.run.event("anomaly", what="error", detail=head)
            self.run.log("     ->", head)
            msgs.append(
                {"role": "tool", "tool_call_id": call.get("id", ""), "content": result + self.note(name, args, changed)}
            )
        return True

    def turn(self) -> None:
        """One model request and the tool calls it asks for."""
        if self.read_inbox():
            return
        st, msgs, m = self.st, self.st["messages"], self.model
        window = context_window(m["url"], m["model"], m["context_tokens"], m.get("api_key_env"))
        budget = window - reply_room(m)  # compact near 90% of it
        compact(msgs, int(budget * 0.9 / st.get("tokens_per_char", TOKENS_PER_CHAR)))
        choice, t0 = self.request_reply(msgs)
        calls = choice["message"].get("tool_calls") or []
        if self.take_reply(msgs, choice, calls) and self.run_calls(msgs, calls, t0):
            msgs.extend(self.images)  # images from view_image go after the tool results
            self.images.clear()

    def pause(self, kind: str, question: str) -> None:
        """Pause for the foreman; diagnose first for model/stall/budget kinds."""
        if kind in ("model", "stall", "budget"):
            cause, text = diagnose(self.st, kind)
            question += "\n" + text
            self.st["cause"] = cause
        else:
            self.st.pop("cause", None)
        self.st.update(status="needs_input", question=question, question_kind=kind)

    def check_stall(self) -> None:
        """Name a loop in the last steps since the last foreman message; if it goes on after the warning, pause."""
        st = self.st
        size = max(self.stall.values())
        del st["ring"][:-size]
        if st["status"] != "running" or not st["ring"]:
            return
        d = stalled(st["ring"], self.stall)
        if not d:
            return
        self.run.event("anomaly", what="stall", detail=d)
        if st["step"] > st.get("stall_until", -1):  # no warning in the last `size` steps (step can still be 0)
            st["stall_until"] = st["step"] + size
            st["messages"].append({"role": "user", "content": f"STALL: you {d}. Change approach, or ask the foreman."})
            return
        last = "\n".join(s[0][:200] for s in st["ring"][-4:])
        question = f"Hank is stuck: it {d}, also after a warning. Last actions:\n{last}"
        self.pause("stall", question)

    def end_segment(self) -> None:
        """Out of steps: one more segment if the checks improved (up to the cap), else a pause for the foreman. A brief,
        which has no checks, first gets two last requests that offer only answer: the second takes the map even if
        some citations do not check, and names them to the foreman."""
        st, before = self.st, self.st["score"]
        if self.spec.get("brief"):
            schemas, self.schemas = self.schemas, [s for s in self.schemas if s["function"]["name"] == "answer"]
            try:
                for ask in (BRIEF_LAST, BRIEF_FIX):
                    self.last_request = ask is BRIEF_FIX
                    st["messages"].append({"role": "user", "content": ask})
                    self.turn()
                    if st["status"] != "running":  # answered (or stopped by the foreman)
                        return
            finally:
                self.schemas, self.last_request = schemas, False
        _, checks, st["score"] = self.checks()
        improved = before is None or st["score"] > before  # None: a step was finished in this segment
        if improved and st["segment"] < self.max_segments:
            st["segment"] += 1
            self.run.event("budget", segment=st["segment"], before=before, after=st["score"])
            st["messages"].append(
                {"role": "user", "content": f"HARNESS: Budget extended: {self.max_steps} more steps."}
            )
            return
        why = f"the cap of {self.max_segments} segments is reached" if improved else "the checks did not improve"
        question = (
            f"Out of steps: segment {st['segment']} used its {self.max_steps} steps and {why}. "
            f'`hank resume <id> "..."` grants one more segment. Last checks:\n{checks}'
        )
        self.pause("budget", question)

    def loop(self) -> None:
        st = self.st
        try:
            while st["status"] == "running":
                if st["cuts"] >= self.stall["stall_cuts"]:  # the model reasons instead of acting
                    n = st["cuts"]
                    self.pause(
                        "model",
                        f"{n} replies in a row were cut at the reply limit "
                        "without a tool call: the model reasons instead of acting.",
                    )
                    break
                if st["no_tool"] >= MAX_NO_TOOL:  # a pause, not a failure: the foreman can redirect it and resume
                    self.pause("stall", f"{MAX_NO_TOOL} replies without a tool call: the model is not acting.")
                    break
                if st["step"] >= st["segment"] * self.max_steps:
                    self.end_segment()
                    self.run.save(st)  # a budget extension (or pause) is visible at once
                    continue
                self.turn()
                key = (self.model["url"], self.model["model"])
                if key in ASSUMED and not st.get("context_warned"):
                    ASSUMED.discard(key)  # ask once more: LM Studio reports the size of a loaded model only, and the
                    context_window.cache_clear()  # first request loads one it had unloaded (idle TTL, JIT loading)
                    context_window(self.model["url"], self.model["model"], None, self.model.get("api_key_env"))
                    if key in ASSUMED:  # the server does not report it at all
                        detail = "the server does not report the context size; assuming 32768 tokens"
                        self.run.event("anomaly", what="context", detail=detail + ": set context_tokens")
                        st["context_warned"] = True
                self.check_stall()
                self.run.save(st)
        except Pause as p:  # from llm: the model server still fails after the retries
            st.update(status="needs_input", question=p.question, question_kind=p.kind)
        except KeyboardInterrupt:  # Ctrl-C or SIGTERM: a pause the foreman can resume
            answer_open_calls(st["messages"], INTERRUPTED)
            question = 'The run was interrupted (Ctrl-C or SIGTERM). `hank resume <id> "go on"` continues it.'
            st.update(status="needs_input", question=question, question_kind="interrupted")
        finally:
            self.run.save(st)
            self.box.stop_all()
