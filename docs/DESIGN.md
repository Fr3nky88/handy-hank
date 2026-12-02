# Handy Hank — design

> Claude draws the plans. Hank does the work.

Handy Hank lets a frontier model (Claude, via Claude Code) act as **architect, foreman and inspector** while a
**local LLM** (any OpenAI-compatible server: LM Studio, llama.cpp `llama-server`, Ollama, vLLM) does the actual work
on your machine. The goal is to spend frontier-model tokens only on design, decisions and review, and let a local GPU
do the legwork.

## Concepts

- **Task spec** (YAML): goal, context, acceptance criteria, **automated checks**, limits. Written by Claude.
- **Run**: Hank executes a spec as an agent loop with native tool calling. State lives in
  `~/.local/share/handyhank/runs/<run-id>/` (`state.json`, `log.txt`, `report.md`, `tmp/`).
- **Checks**: shell commands defined in the spec (build, tests, smoke tests). `finish` is refused until they all pass.
- **Questions**: when Hank needs a decision or a fact, `ask_foreman` pauses the run (exit code 3). Claude answers
  with `hank resume <id> --answer-file f`. No polling.
- **Lessons**: short facts in `lessons/<topic>.md` (user dir overrides package defaults), injected in the system
  prompt by detected topic (angular, java, node, python, ...). Claude adds one after each correction (`hank lesson`).
- **Report**: a short markdown report printed at the end (status, model summary, check results, changed files,
  local token usage). It is the only thing Claude needs to read.

## Tools given to the local model

Same kinds of tools Claude Code has, nothing domain-specific (domain know-how goes in lessons):

| tool | notes |
|---|---|
| `bash` | runs inside the sandbox, cwd = project |
| `bash_background`, `bash_output`, `kill_process` | servers/watchers for tests; killed when the run ends or pauses |
| `read_file`, `write_file`, `edit_file`, `glob`, `grep` | writes confined to project, run tmp, declared extra dirs |
| `web_search` | backend: `searxng` (self-hosted), `brave` (API key file) or `foreman` (pauses, Claude searches) |
| `web_fetch` | any http(s) URL, HTML converted to text, long pages paged with `offset` |
| `browser` | headless Chrome via Playwright: actions + accessibility tree + console/network errors + optional screenshot |
| `view_image` | only if `vision: true` (model loaded with its vision projector) |
| `update_plan` | the model's own checklist, re-shown every 8 steps |
| `run_checks`, `ask_foreman`, `finish` | see above |

## Sandbox (Linux, bubblewrap)

Whole filesystem read-only; writable: project, run tmp (mounted as `/tmp`), package caches (`~/.npm`, `~/.m2`,
`~/.cache`, `~/.gradle`, `~/.cargo/registry`) and `writable_dirs` from the spec. Hidden: `~/.ssh`, `~/.gnupg`,
`~/.aws`, `~/.kube`, `~/.docker`, `~/.config/gh`, keyrings, `~/.git-credentials`, `~/.netrc`,
`~/.claude/.credentials.json`. Docker socket masked unless `allow_docker: true`. Network open. With no keys, the model
cannot push or ssh anywhere. `sandbox: false` in config disables it (not recommended). On non-Linux the sandbox is
unavailable and Hank refuses to run unless `sandbox: false` is set explicitly.

## Long tasks: checkpoints

Small local models lose track on long tasks and context windows are small (e.g. 64k). Hank works in **segments**:
when a segment reaches `segment_steps` (default 30) or the conversation exceeds `context_chars`, Hank asks the model
(one call, no tools) for a **progress summary** (done, current state, remaining, open problems, key facts learned),
then restarts the conversation from `[system, task, summary, current plan]`. A run ends at `max_steps` total.

## Claude-side cost ledger

`hank cost <run-id>` sums the token usage that Claude Code recorded in its session logs
(`~/.claude/projects/**/*.jsonl`, assistant messages with `usage`) between the run start and now, and prints it next to
the local model's usage. It is approximate (Claude may have done other work in the same window) but it makes
"is delegating worth it?" a number instead of a guess.

## Integration with Claude Code

- **Plugin** (`.claude-plugin/plugin.json` + `skills/handy-hank/SKILL.md`): teaches Claude when to delegate, how to
  write specs, and the 3-5 calls workflow (design → launch in background → read report → review → teach/commit).
- **MCP server** (`hank mcp`, stdio JSON-RPC): tools `hank_run`, `hank_status`, `hank_answer`, `hank_lesson`,
  `hank_cost` so any MCP client can drive Hank.

## Package layout

```
src/handyhank/
  cli.py        # argparse CLI: run, resume, report, list, lesson, cost, mcp, init
  config.py     # config loading: package defaults + ~/.config/handyhank/config.yml
  sandbox.py    # bubblewrap argv builder
  tools.py      # tool implementations + JSON schemas
  agent.py      # loop, segments/checkpoints, pause/resume, checks gate
  report.py     # report rendering
  ledger.py     # Claude-side cost ledger
  mcp_server.py # minimal MCP stdio server (no external deps)
  prompts.py    # system prompt + first message (English; `language` option for replies)
  lib/browser.cjs, checks/web_smoke.py, lessons/*.md
```

Dependencies: Python ≥ 3.10, PyYAML. Optional: Pillow (image downscaling), Node + playwright-core (browser tool),
bubblewrap (sandbox).
