"""The agent loop: pause/resume, checks gate, token accounting."""
import json
import time
import urllib.request

from .config import CFG
from .tools import EXPLORE, NEUTRAL, Tools, run_checks, tool_specs


def llm(messages, tools_def):
    body = {"model": CFG["model"], "temperature": CFG.get("temperature", 0.2), "max_tokens": CFG.get("max_tokens", 24000),
            "messages": messages, "tools": tools_def}
    req = urllib.request.Request(CFG["url"], json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=CFG.get("timeout", 1800)) as r:
        return json.load(r)


def compact(messages, limit=150_000):
    imgs = [m for m in messages if isinstance(m.get("content"), list)]
    for m in imgs[:-1]:  # old images cost many tokens: keep them as text only
        m["content"] = " ".join(x.get("text", "") for x in m["content"] if x.get("type") == "text") + " [old image removed]"
    size = lambda m: len(m["content"]) if isinstance(m.get("content"), str) else 3000
    total = sum(size(m) for m in messages)
    i = 2
    while total > limit and i < len(messages) - 8:
        m = messages[i]
        if m["role"] in ("user", "tool") and isinstance(m.get("content"), str) and len(m["content"]) > 600:
            total -= len(m["content"]) - 400
            m["content"] = m["content"][:400] + "\n...[old result shortened]"
        i += 1


def pause(run, st, msgs, call, calls, i, question, kind):
    st["status"] = "needs_input"; st["question"] = question; st["question_kind"] = kind
    st["pending_call"] = call.get("id", "")
    for other in calls[i + 1:]:
        msgs.append({"role": "tool", "tool_call_id": other.get("id", ""), "content": "Not executed: waiting for the foreman's answer."})
    run.save(st)


def loop(run, st):
    spec, wt = st["spec"], st["wt"]
    tools = Tools(spec, wt, run)
    tdef = tool_specs()
    max_steps = int(spec.get("max_steps", 50))
    max_explore = int(spec.get("max_explore", 15))
    msgs = st["messages"]
    while st["step"] < max_steps:
        if st["no_tool"] >= 15:
            st["status"] = "failed"; st["reason"] = "too many answers without tools"; break
        compact(msgs)
        t = time.time()
        d = llm(msgs, tdef)
        u = d.get("usage") or {}
        tk = st["tokens"]
        tk["prompt"] += u.get("prompt_tokens", 0); tk["completion"] += u.get("completion_tokens", 0); tk["requests"] += 1
        m = d["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        am = {"role": "assistant", "content": m.get("content") or ""}
        if calls:
            am["tool_calls"] = calls
        msgs.append(am)
        if not calls:
            st["no_tool"] += 1
            run.log(f"[without tool {st['no_tool']}] {(m.get('content') or '')[:200]!r}")
            msgs.append({"role": "user", "content": "You did not call any tool. Call the right tool for the next step (or finish if you are done)."})
            run.save(st); continue
        pending_images = []
        for i, call in enumerate(calls):
            st["step"] += 1
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError as e:
                args, name = {}, f"invalid_arguments({e})"
            short = {k: (v[:150] + "..." if isinstance(v, str) and len(v) > 150 else v) for k, v in args.items()}
            run.log(f"[{st['step']}] {round(time.time() - t)}s {name} {json.dumps(short, ensure_ascii=False)}")
            result = None
            if name == "ask_foreman":
                pause(run, st, msgs, call, calls, i, args.get("question", ""), "question"); tools.stop_all(); return
            if name == "web_search":
                try:
                    result = tools.web_search(args)
                except Exception as e:
                    result = f"ERROR: {e}"
                if result is None:
                    pause(run, st, msgs, call, calls, i, "Web search requested: " + args.get("query", ""), "search"); tools.stop_all(); return
            if name == "finish":
                ok, res = run_checks(spec, wt)
                if ok:
                    st["status"] = "done"; st["summary"] = args.get("summary", ""); st["checks"] = res
                    msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": "OK"})
                    run.save(st); tools.stop_all(); return
                result = "FINISH REFUSED: checks fail.\n" + res
            elif result is not None:
                pass
            elif name in EXPLORE and st["since_progress"] >= max_explore:
                result = (f"BLOCKED: {st['since_progress']} consecutive read-only steps. Now act: edit, run a command "
                          "(build/test), or ask the foreman.")
            elif name == "run_checks":
                result = run_checks(spec, wt)[1]
            elif name == "view_image" and CFG.get("vision"):
                try:
                    pending_images.append(tools.image_message(args)); result = "OK: image attached in the next message"
                except Exception as e:
                    result = f"ERROR: {e}"
            elif name == "update_plan":
                st["plan"] = args.get("plan", "")
                result = "plan updated"
            elif name in ("bash", "read_file", "write_file", "edit_file", "glob", "grep", "web_fetch",
                          "bash_background", "bash_output", "kill_process", "browser"):
                try:
                    result = getattr(tools, name)(args)
                except Exception as e:
                    result = f"ERROR: {type(e).__name__}: {e}"
            else:
                result = f"ERROR: unknown tool '{name}'"
            run.log("     ->", result.splitlines()[0][:160] if result else "")
            key = name + json.dumps(args, sort_keys=True)
            st["seen"][key] = st["seen"].get(key, 0) + 1
            if name not in NEUTRAL:
                st["since_progress"] = st["since_progress"] + 1 if name in EXPLORE else 0
            note = f"\n\n[step {st['step']} of {max_steps}]"
            if st["seen"][key] > 1:
                note += f"\nWARNING: identical action already executed {st['seen'][key] - 1} time(s). Do not repeat it."
            if st.get("plan") and st["step"] % 8 == 0:
                note += "\nYOUR PLAN:\n" + st["plan"]
            if 10 <= st["since_progress"] < max_explore:
                note += f"\nWARNING: {st['since_progress']} consecutive read-only steps; at {max_explore} reading is blocked."
            msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result + note})
        msgs.extend(pending_images)
        run.save(st)
    if st["status"] == "running":
        st["status"] = "max_steps"
        st["checks"] = run_checks(spec, wt)[1]
    run.save(st)
    tools.stop_all()
