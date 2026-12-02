"""The agent loop: one Agent per run, tools by name, pause/finish via exceptions, state saved after every step."""

import functools
import json
import subprocess
import time
import urllib.request
from typing import Annotated

from .config import CFG
from .prompts import first_message, system_prompt
from .toolkit import Finished, Pause, schema, tool, tools_of
from .tools import Toolbox, run_checks

EXPLORE = {"read_file", "glob", "grep", "web_fetch", "web_search", "view_image"}  # read-only: count towards the block
NEUTRAL = {"bash_output", "update_plan"}  # neither exploring nor progress
NO_TOOL = "You did not call any tool. Call the right tool for the next step (or finish)."
PAUSED = "Not executed: paused."
MAX_NO_TOOL = 15
TOKENS_PER_CHAR = 0.3  # first guess; replaced by the ratio the server reports after each request


def head_commit(wt: str) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True).stdout.strip()


def new_state(spec: dict, wt: str, run) -> dict:
    """Fresh run state: the task, counters and the first two messages."""
    return {
        "spec": spec, "wt": wt, "status": "running", "started": time.time(), "base_commit": head_commit(wt),
        "step": 0, "no_tool": 0, "since_progress": 0, "seen": {},
        "tokens": {"prompt": 0, "completion": 0, "requests": 0},
        "messages": [
            {"role": "system", "content": system_prompt(spec, wt, run.tmp)},
            {"role": "user", "content": first_message(spec, wt)},
        ],
    }  # fmt: skip


def answer_pause(st: dict, answer: str) -> None:
    """Deliver the foreman's answer to a paused run as the result of the pending tool call."""
    head = "SEARCH RESULTS (from the foreman):\n" if st.pop("question_kind", "") == "search" else "FOREMAN ANSWER:\n"
    st["messages"].append({"role": "tool", "tool_call_id": st.pop("pending_call", ""), "content": head + answer})
    st.pop("question", None)
    st.update(status="running", since_progress=0)


@functools.cache
def context_window() -> int:
    """Tokens the model is loaded with: `context` in the config, else LM Studio's REST API, else 32k."""
    if CFG.get("context"):
        return int(CFG["context"])
    url = CFG["url"].split("/v1/")[0] + "/api/v0/models/" + CFG["model"]
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return int(json.load(r)["loaded_context_length"])
    except (OSError, ValueError, KeyError, TypeError):
        return 32_768


def reply_room() -> int:
    """Tokens kept free for the reply: `max_tokens`, at most a quarter of the context."""
    return min(int(CFG.get("max_tokens", 24000)), context_window() // 4)


def size(messages: list) -> int:
    return sum(len(m["content"]) if isinstance(m["content"], str) else 3000 for m in messages)


def llm(messages: list, tools: list) -> dict:
    body = {"model": CFG["model"], "temperature": CFG.get("temperature", 0.2), "max_tokens": reply_room()}
    req = urllib.request.Request(
        CFG["url"],
        json.dumps({**body, "messages": messages, "tools": tools}).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=CFG.get("timeout", 1800)) as r:
        return json.load(r)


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
        self.tools = tools_of(self.box, self)
        if not CFG.get("vision"):
            self.tools.pop("view_image")
        self.schemas = [schema(f) for f in self.tools.values()]
        self.images: list = []
        self.max_steps = int(self.spec.get("max_steps", 50))
        self.max_explore = int(self.spec.get("max_explore", 15))

    # --- control tools (the work tools live in Toolbox)
    @tool
    def run_checks(self) -> str:
        """Run the acceptance checks defined by the foreman and return the outcome."""
        return run_checks(self.spec, self.wt)[1]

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
    def view_image(self, path: Annotated[str, "path of a png/jpg, e.g. a screenshot taken with browser"]) -> str:
        """Look at an image. It arrives in the next message."""
        self.images.append(self.box.image_message(path))
        return "OK: image attached in the next message"

    @tool
    def finish(self, summary: Annotated[str, "what you did and why, and what you could not verify"]) -> str:
        """Close the task. The acceptance checks are run again: if they fail, finish is refused."""
        ok, result = run_checks(self.spec, self.wt)
        if not ok:
            return "FINISH REFUSED: checks fail.\n" + result
        raise Finished(summary, result)

    # --- loop
    def call(self, name: str, args: dict) -> str:
        if name in EXPLORE and self.st["since_progress"] >= self.max_explore:
            return (
                f"BLOCKED: {self.st['since_progress']} read-only steps in a row. Now act: edit a file, run a command "
                "(build/test), or ask the foreman."
            )
        if name not in self.tools:
            return f"ERROR: unknown tool '{name}'"
        try:
            return self.tools[name](**args)
        except (Pause, Finished):
            raise
        except Exception as e:  # any tool failure goes back to the model as text
            return f"ERROR: {type(e).__name__}: {e}"

    def note(self, name: str, args: dict) -> str:
        """Bookkeeping after a tool call, plus the reminders appended to its result."""
        st = self.st
        key = name + json.dumps(args, sort_keys=True)
        st["seen"][key] = st["seen"].get(key, 0) + 1
        if name not in NEUTRAL:
            st["since_progress"] = st["since_progress"] + 1 if name in EXPLORE else 0
        note = f"\n\n[step {st['step']} of {self.max_steps}]"
        if st["seen"][key] > 1:
            note += f"\nWARNING: identical action already executed {st['seen'][key] - 1} time(s). Do not repeat it."
        if st.get("plan") and st["step"] % 8 == 0:
            note += "\nYOUR PLAN:\n" + st["plan"]
        if 10 <= st["since_progress"] < self.max_explore:
            note += f"\nWARNING: {st['since_progress']} read-only steps in a row; reading blocks at {self.max_explore}."
        return note

    def turn(self) -> None:
        """One model request and the tool calls it asks for."""
        st, msgs = self.st, self.st["messages"]
        budget = context_window() - reply_room()  # tokens for the prompt; compact near 90% of it
        compact(msgs, int(budget * 0.9 / st.get("tokens_per_char", TOKENS_PER_CHAR)))
        chars, t0 = size(msgs), time.time()
        reply = llm(msgs, self.schemas)
        usage = reply.get("usage") or {}
        if usage.get("prompt_tokens"):
            st["tokens_per_char"] = usage["prompt_tokens"] / max(chars, 1)
        st["tokens"]["prompt"] += usage.get("prompt_tokens", 0)
        st["tokens"]["completion"] += usage.get("completion_tokens", 0)
        st["tokens"]["requests"] += 1
        message = reply["choices"][0]["message"]
        calls = message.get("tool_calls") or []
        msgs.append(
            {"role": "assistant", "content": message.get("content") or "", **({"tool_calls": calls} if calls else {})}
        )
        if not calls:
            st["no_tool"] += 1
            self.run.log(f"[no tool {st['no_tool']}] {(message.get('content') or '')[:200]!r}")
            msgs.append({"role": "user", "content": NO_TOOL})
            return
        for i, call in enumerate(calls):
            st["step"] += 1
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError as e:
                name, args = f"invalid_arguments({e})", {}
            args_s = json.dumps(args, ensure_ascii=False)[:300]
            self.run.log(f"[{st['step']}] {round(time.time() - t0)}s {name} {args_s}")
            try:
                result = self.call(name, args)
            except Pause as p:
                st.update(
                    status="needs_input", question=p.question, question_kind=p.kind, pending_call=call.get("id", "")
                )
                for other in calls[i + 1 :]:
                    msgs.append({"role": "tool", "tool_call_id": other.get("id", ""), "content": PAUSED})
                return
            except Finished as f:
                st.update(status="done", summary=f.summary, checks=f.checks)
                msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": "OK"})
                return
            self.run.log("     ->", result.splitlines()[0][:160] if result else "")
            msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result + self.note(name, args)})
        msgs.extend(self.images)
        self.images.clear()

    def loop(self) -> None:
        st = self.st
        try:
            while st["status"] == "running" and st["step"] < self.max_steps:
                if st["no_tool"] >= MAX_NO_TOOL:
                    st.update(status="failed", reason="too many replies without tool calls")
                    break
                self.turn()
                self.run.save(st)
            if st["status"] == "running":
                st.update(status="max_steps", checks=run_checks(self.spec, self.wt)[1])
        finally:
            self.run.save(st)
            self.box.stop_all()
