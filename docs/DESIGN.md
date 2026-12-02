# Handy Hank — design

> Your coding agent draws the plans. Hank does the work.

Handy Hank lets a frontier coding agent (Claude Code, Codex, Gemini CLI, Cursor, OpenCode...) act as **architect, foreman and inspector** while a
**local LLM** (any OpenAI-compatible server: LM Studio, llama.cpp `llama-server`, Ollama, vLLM) does the actual work
on your machine. The goal is to spend frontier-model tokens only on design, decisions and review, and let a local GPU
do the legwork.

## Concepts

- **Task spec** (YAML): goal, context, acceptance criteria, **automated checks**, limits. Written by the foreman.
- **Run**: Hank executes a spec as an agent loop with native tool calling. State lives in
  `~/.local/share/handyhank/runs/<run-id>/` (`state.json`, `log.txt`, `report.md`, `tmp/`).
- **Checks**: shell commands defined in the spec (build, tests, smoke tests). `finish` is refused until they all pass.
- **Questions**: when Hank needs a decision or a fact, `ask_foreman` pauses the run (exit code 3). The foreman answers
  with `hank resume <id> --answer-file f`. No polling.
- **Lessons**: short facts in `lessons/<topic>.md` (user dir overrides package defaults), injected in the system
  prompt by detected topic (angular, java, node, python, ...). The foreman adds one after each correction (`hank lesson`).
- **Report**: a short markdown report printed at the end (status, model summary, check results, changed files,
  local token usage). It is the only thing the foreman needs to read.

## Tools given to the local model

Same kinds of tools a frontier coding agent has, nothing domain-specific (domain know-how goes in lessons):

| tool | notes |
|---|---|
| `bash` | runs inside the sandbox, cwd = project |
| `bash_background`, `bash_output`, `kill_process` | servers/watchers for tests; killed when the run ends or pauses |
| `read_file`, `write_file`, `edit_file`, `glob`, `grep` | writes confined to project, run tmp, declared extra dirs |
| `web_search` | backend: `searxng` (self-hosted), `brave` (API key file) or `foreman` (pauses, the foreman searches) |
| `web_fetch` | any http(s) URL, HTML converted to text, long pages paged with `offset` |
| `browser` | headless Chrome via Playwright: actions + accessibility tree + console/network errors + optional screenshot |
| `view_image` | only if `vision: true` (model loaded with its vision projector) |
| `update_plan` | the model's own checklist, re-shown every 8 steps |
| `run_checks`, `ask_foreman`, `finish` | see above |

## Sandbox: every operating system

The local model runs commands without a human approving each step, so the worst case must stay small: a mistake or a
prompt injection can only touch the project. Policy, on every OS: whole filesystem read-only except the project, the run
tmp, package caches and `writable_dirs`; **home hidden except the project and caches**; credentials never visible;
Docker blocked unless `allow_docker: true`; optional network allowlist (`network: [registry.npmjs.org, ...]`).

Backends (`sandbox: auto | srt | bwrap | container | off`, default `auto`):

| OS | preferred | fallback |
|---|---|---|
| Linux | `srt` (Anthropic sandbox-runtime: bubblewrap + network proxy) | built-in bubblewrap backend (no dependency) |
| macOS | `srt` (Seatbelt, built into macOS) | built-in Seatbelt profile via `sandbox-exec` |
| Windows | `srt` (alpha: dedicated local account) | `container` (Docker/Podman with the project mounted) or WSL2 |

`off` is allowed only when set explicitly in the user config, and every report then says "UNSANDBOXED".

## Approvals: intercepting risky actions

Orthogonal to the sandbox (same model as Codex's sandbox mode × approval policy):

| setting | values |
|---|---|
| `sandbox` | `auto` (default) / backend name / `off` |
| `approvals` | `auto` (default): rules + guard, ask only for risky actions / `ask`: ask for anything unusual / `never` |

How `approvals: auto` works, before every `bash`/`bash_background` command and every write outside the project:

1. **Rules** (fast, configurable lists): always-allow (build/test/package-manager commands inside the project),
   ask (`git push`, `ssh`, `scp`, `sudo`, `docker`, `kubectl`, deletes outside the project, `curl`/`wget` sending data,
   history rewrites), deny (`rm -rf /`, writing to shell profiles, reading credential files).
2. **Guard** for commands no rule classifies: a separate, tool-less request to the worker model that sees only the
   command and the task goal (never web or file content, to resist prompt injection) and answers safe/ask/deny.
3. **Consent without blocking anyone**: "ask" pauses the run like a question (`needs_approval` in the report). The foreman
   approves routine actions itself and escalates outward-facing ones (push, deploy, sending data) to the human.
   `hank resume <id> --approve` / `--deny "reason"`.

Interception catches mistakes, not determined attacks: a shell can do the same thing in many ways (`python -c`, a script
written then run, package install hooks, base64-encoded commands). That is why the default is sandbox **and** approvals;
`sandbox: off` + `approvals: auto` is "full power, guarded"; both off is allowed only explicitly and the report says
"UNSANDBOXED, NO APPROVALS".

## Portability

- Shell tool: `bash` on Linux/macOS; on Windows Git Bash when present, otherwise `powershell` (the tool description
  tells the model which shell it is).
- `grep`/`glob` implemented in Python (no external binaries); paths via `pathlib`.
- Config, lessons, runs and history in the OS-standard places (`platformdirs`): `~/.config` / `~/.local/share` on Linux,
  `~/Library/Application Support` on macOS, `%APPDATA%` / `%LOCALAPPDATA%` on Windows.
- Secret locations per OS (SSH/GPG keys, cloud CLIs, gh, git credentials, macOS Keychains, Windows Credential Manager
  files) in one table.
- Browser tool and smoke check find Chrome/Chromium/Edge on each OS.
- CI runs the test suite on ubuntu-latest, macos-latest and windows-latest.

## Small or large workers: model profiles

Hank must work as well with a 3-bit model on a 16 GB GPU as with a 120B model on a server. Many guard-rails exist only
because small models need them (read-only streak block, frequent reminders, short segments, early compaction); for large
models they become friction. So the worker's capability is configuration, not code:

```yaml
models:                       # one or more OpenAI-compatible endpoints; the spec picks one with `model: <name>`
  fast:   {url: http://localhost:1234/v1/chat/completions, model: qwen-8b,  profile: small}
  strong: {url: https://gpu-box.lan:8000/v1/chat/completions, model: big-120b, profile: large,
           api_key_env: GPU_BOX_KEY, context_tokens: 131072}
default_model: fast
max_parallel: 1               # concurrent runs; raise it for servers that batch requests (vLLM, SGLang)
```

| knob | small | medium | large |
|---|---|---|---|
| default `max_steps` | 50 | 100 | 200 |
| read-only streak before the block | 12 | 25 | off (warning only) |
| plan reminder every | 8 steps | 15 steps | 30 steps |
| segment length before a summary checkpoint | 30 steps | 60 steps | context-based only |

- **Context budget** comes from the server when it reports it (LM Studio `/api/v0/models`, llama.cpp `/props`) or from
  `context_tokens`; compaction and checkpoints are triggered at a fraction of it instead of a fixed size.
- **"Local" means cheap and open, not necessarily on the same machine:** any OpenAI-compatible endpoint works (LM Studio,
  llama.cpp, Ollama, vLLM, SGLang, a hosted open-model provider); API keys only via environment variables.
- **The skill teaches the foreman to size tasks by profile:** small → mechanical tasks under ~50 steps, frequent
  questions; large → whole features, review at the end.

## Trust that grows: track record and autonomy

The foreman should learn over time what its worker is good at, like with a new colleague, without any extra setup:

- **Starting point = model profile** (`small`/`medium`/`large`, guessed from the model size when the server reports it).
- **Every run is recorded automatically** in `~/.local/share/handyhank/history.jsonl`: model, task `kind`
  (`upgrade`, `bugfix`, `feature`, `refactor`, `tests`, `docs`, `other`; optional in the spec), outcome, steps, questions,
  minutes, tokens.
- **The foreman adds one line after review:** `hank verdict <run-id> good|fixed|redo "short note"` (`fixed` = the foreman
  had to finish or correct the work).
- **`hank stats`** prints a five-line report card per model: runs, verdicts, strengths and weaknesses by kind, and the
  recommended task size. The skill tells the foreman to read it before sizing a task.
- **Autonomy adapts by itself:** each model's effective limits (max steps, read-only block, segment length) start from
  its profile and move one notch up after a streak of `good` verdicts on that kind, one notch down after `fixed`/`redo`.
  No rules to configure by hand; `autonomy: fixed` in the config turns adaptation off.

The user-facing surface stays tiny: install, point Hank at a model, use it. History and autonomy work behind the scenes.

## Long tasks: checkpoints

Small local models lose track on long tasks and context windows are small (e.g. 64k). Hank works in **segments**:
when a segment reaches the profile's segment length or the conversation reaches a fraction of the model's context, Hank asks the model
(one call, no tools) for a **progress summary** (done, current state, remaining, open problems, key facts learned),
then restarts the conversation from `[system, task, summary, current plan]`.

**Runs should not fail.** A run ends as `done` or as a resumable pause (`needs_input` with a summary and a question for
the foreman); `hank resume` continues it. Step budget, stalls and transient server errors (after retries with backoff)
all become pauses. `failed` is left for what cannot be resumed (a broken spec, a missing repo).

**Dynamic budget instead of a fixed step limit.** The profile gives the initial budget (`max_steps`). When it runs out,
the runner runs the checks once and compares them with the start of the segment (more checks passing, or fewer error
lines; a check may give `metric: <regex>` with a number where lower is better). Improved → one more segment is granted;
not improved → pause for the foreman. A hard cap (e.g. 4× the budget, plus a wall-clock limit) is only a safety net.

**Stall detection**, modeled on OpenHands' StuckDetector (the idea, not its code); a flat step count cannot tell a
stuck agent from a working one. Checked after every step on a ring of the last 6 steps since the last foreman answer,
each step kept as `(action key, result key, error?)`; cheap, no help from the spec. Thresholds are OpenHands' defaults,
configurable per profile:

| pattern | rule |
|---|---|
| repeated action and result | the same action with the same result 4 times in a row |
| repeated action and error | the same action failing 3 times in a row |
| monologue | 3 identical replies without tool calls |
| ping-pong | A-B-A-B-A-B over the last 6 steps, results included |
| compaction loop | compaction cannot get the conversation under the budget (the recent messages alone are too big) |

- *Same action*: tool name + arguments as sorted JSON. *Same result*: for `bash`, the command and the exit code (as
  OpenHands does: output differs in pids and timings); for other tools, the result text with volatile parts removed
  (numbers of seconds, pids, temp paths). *Error*: a result that starts with `ERROR` or a `bash` exit code other than 0.
- On a stall OpenHands stops the agent with an error; Hank does not fail. First a message to the model naming the loop
  ("you ran X three times with the same error: change approach, or ask the foreman"); if the stall continues, a
  checkpoint (progress summary) and a pause for the foreman, who answers and resumes.

## Foreman-side cost ledger

`hank cost <run-id>` sums the token usage that the foreman agent recorded in its session logs
(Claude Code `~/.claude/projects/**/*.jsonl`, Codex `~/.codex/sessions/**/*.jsonl`) between the run start and now, and prints it next to
the local model's usage. It is approximate (the foreman may have done other work in the same window) but it makes
"is delegating worth it?" a number instead of a guess.

## Integrations: any coding agent

Hank is agent-agnostic. The agent that coordinates ("the foreman") can be Claude Code, OpenAI Codex CLI, Gemini CLI,
Cursor, OpenCode, GitHub Copilot, Cline, Aider... Three layers, from universal to convenient:

1. **CLI** (`hank run|resume|report|list|lesson|cost`): works with any agent that can run shell commands.
   Reports go to stdout; exit codes signal done (0), needs input (3), out of steps (4), failure (1).
2. **Agent Skill** (`skills/handy-hank/SKILL.md`, the open Agent Skills standard): one file that teaches the foreman
   when to delegate, how to write specs and the 3-5 calls workflow. Frontmatter uses only `name` and `description`
   for maximum portability; the body is agent-neutral ("you, the foreman"), never Claude-specific.
3. **MCP server** (`hank mcp`, stdio JSON-RPC, no external deps): tools `hank_run`, `hank_status`, `hank_answer`,
   `hank_lesson`, `hank_cost`. Runs are started detached so MCP calls return immediately.

`hank init --agent <claude|codex|gemini|cursor|opencode|copilot|generic> [--scope user|project]` installs the skill in
the agent's skill directory and prints (or writes, with `--write`) the MCP configuration snippet for that agent.
Paths and formats per agent live in one table in `integrations.py`, each verified against the agent's docs.

Packaged extras: a Claude Code plugin (`.claude-plugin/plugin.json` + marketplace manifest) and a Gemini CLI
extension manifest, both pointing to the same skill and MCP server.

The cost ledger reads the foreman's own session logs where the format is known (Claude Code `~/.claude/projects`,
Codex `~/.codex/sessions`); other agents can report their usage manually (`hank cost --foreman-tokens N`).

## Package layout

```
src/handyhank/
  cli.py        # argparse CLI: run, resume, report, list, lesson, verdict, stats, cost, mcp, init
  history.py    # track record, report card and adaptive autonomy
  config.py     # config loading: package defaults + ~/.config/handyhank/config.yml
  sandbox/      # backends: srt, bwrap, seatbelt, container, off
  tools.py      # tool implementations + JSON schemas
  agent.py      # loop, segments/checkpoints, pause/resume, checks gate
  report.py     # report rendering
  ledger.py     # foreman-side cost ledger (Claude Code, Codex logs)
  integrations.py # per-agent install paths and MCP config snippets (hank init)
  mcp_server.py # minimal MCP stdio server (no external deps)
  prompts.py    # system prompt + first message (English; `language` option for replies)
  lib/browser.cjs, checks/web_smoke.py, lessons/*.md
```

Dependencies: Python ≥ 3.10, PyYAML, platformdirs. Optional: Pillow (image downscaling), Node + playwright-core (browser tool),
a sandbox backend (srt on any OS, or bubblewrap on Linux, Seatbelt on macOS, Docker/Podman).
