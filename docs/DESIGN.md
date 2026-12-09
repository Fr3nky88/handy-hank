# Handy Hank — design

> Your coding agent draws the plans. Hank does the work.

Handy Hank lets a frontier coding agent (Claude Code, Codex, Gemini CLI, Cursor, OpenCode...) act as **architect, foreman and inspector** while a
**local LLM** (any OpenAI-compatible server: LM Studio, llama.cpp `llama-server`, Ollama, vLLM) does the actual work
on your machine. The goal is to spend frontier-model tokens only on design, decisions and review, and let a local GPU
do the legwork.

## Concepts

**Any task, not only code.** Hank does what the foreman's own agent would do: code, documents, research, data analysis,
media (video, images, 3D through scripts and command-line tools), automation. Its tools are already general (terminal,
files, web, browser, vision); what is task-specific lives in lessons and checks, not in code:

- the system prompt is generic; software-engineering guidance is the `software` lesson, which every code project gets
  (a marker file such as `pyproject.toml`, `package.json` or `go.mod` adds it, next to `python`, `web` or `go`);
- **domain lessons** (`video`, `3d`, `docs`, `data`, `research`, ...) name the usual tools and how to verify the result;
  picked by `topics:` in the spec (detection from the files is only for code so far);
- **checks for non-code work**: objective ones first (the file exists and parses, duration and size with `ffprobe`,
  mesh stats, number of sources), then a look with `view_image`, and for what is subjective a **judge check** (a fresh
  request to the worker's model or another one; "Judge checks" below), with the foreman's own look at the end;
- **declared outputs**: `outputs:` in the spec lists the files the task must produce (paths relative to the
  project); the first message lists them, `finish` is refused while one is missing or empty (an automatic check run
  with the spec's checks, so on the last step of a staged spec), and the report lists them with their sizes. Not yet:
  a preview for images and a frame for videos in the report.
- **a plain folder works like a repository**: without git, the first message lists the folder's files (hidden dirs,
  `node_modules` and `__pycache__` skipped) and the report lists the files created or modified since the run started;
- **numbers with a decimal point**: the task's commands and checks run with `LC_NUMERIC=C`, so `awk` and `printf` do
  not print decimal commas in the user's locale (a spec's `env:` can set it back).

- **Task spec** (YAML): goal, context, acceptance criteria, **automated checks**, limits. Written by the foreman.
- **Run**: Hank executes a spec as an agent loop with native tool calling. State lives in
  `~/.local/share/handyhank/runs/<run-id>/` (`state.json`, `log.txt`, `report.md`, `tmp/`).
- **Checks**: shell commands defined in the spec (build, tests, smoke tests). `finish` is refused until they all pass.
- **Static check at finish**: before `finish` accepts the work, Hank runs a static check (ruff for Python, `node --check` for JavaScript, `bash -n` for shell, or the spec's `lint` mapping) on the files the run changed. An error the run added refuses the finish, as a failed check does; errors the file already had before the run do not count. `lint: false` turns the check off.
- **Self review**: with `self_review: true` (in the config, or in the spec, which wins), the run that would end, once its checks and static check pass, starts a new conversation instead, as a staged spec does at its next step: the system prompt, then a CODE REVIEW message with the whole task (every step's goal), the run's diff cut at 20000 characters, and three parts. The task: each requirement met by a line of the change, or added. Edge cases: a fixed list of the inputs checks seldom try (more data than one batch with the first case past it, mixed items, empty or missing values, every entry point, each new option with the existing ones that share its code path, the old behaviour), a test for each, one case per test, and the code fixed, not the test, unless the goal says that input must fail. Style: the project's formatters, linters and CI commands, the code around the change, the test file each test belongs in, no duplicated code or tests. The message says another worker made the change, asks to write the first test before reading more, and names the profile's limit on steps that change nothing. The review gets one more segment of steps; its finish ends the run, and the summary is the worker's, then the reviewer's. Off by default; local time only. History: the first self review (#17) was a message in the same conversation, the goal and the diff to compare, and it caught a requirement left out but not a bug no check tried; a list of edge cases in the same conversation then fixed `bulk` in 10 of 12 sqlite-extras runs and the late batch in 8, but in 4 runs the model kept the error it had chosen, also when asked a second time; and its tests went to one file, 400-780 lines, black clean in 1 run of 12. The review in a new conversation (6 runs) fixed both in 4, put the tests where the project keeps them, 260-430 lines, and passed black in 5. On a second task, a typst format for python-tabulate, 0-1 of 46 probes failed with it and 4-7 without (docs/EVIDENCE.md, "Code quality: the review in a new conversation").
- **Questions**: when Hank needs a decision or a fact, `ask_foreman` pauses the run (exit code 3). The foreman answers
  with `hank resume <id> --answer-file f`. No polling.
- **Lessons**: short facts in `lessons/<topic>.md` (user dir overrides package defaults), injected in the system
  prompt by topic (the spec's `topics:`, else detected: python, web, go, rust, software), plus `profile-<profile>` and `model-<model id>` for the
  model the task runs with (`profile-small` holds the small models' working method; large models get none). The foreman
  adds one after each correction (`hank lesson`).
- **Report**: a short markdown report printed at the end (status, model summary, check results, changed files,
  local token usage). It is the only thing the foreman needs to read.
- **Brief** (`hank brief "question"`): a read-only run for the foreman, not a task. The model gets `read_file`, `grep`
  and a closing `answer(map)` in place of `finish` — no tool that writes or runs commands — and answers with a map of
  the code the question involves: the files and functions with their line numbers, what calls what, what a change
  would touch. Each `path:line` the map cites is checked against the project before `answer` accepts it (the file
  exists, the lines are within it, a name in backticks right after a citation occurs in the cited lines), so the
  foreman opens only lines that exist and a wrong map is caught there. The accepted map is the run's summary; a brief
  never blocks reading and never warns about steps without a change, since it has no change to make. It has no checks
  either, so no segment can be extended: out of steps, it gets two last requests that offer only `answer`. The second
  takes the map even if some citations do not check, and names them at the top and lists them at the end (the A/B of
  2026-12-07: a last map with 20 of 117 citations wrong was refused, and the brief paused). It pauses only if it does
  not answer at all.
- **Notes for the review**: three notes the run makes for free, in the report's "Notes for the review" section, in
  `events.jsonl` and in `hank stats`. Files outside the spec: the changed files whose path, file name or folder the
  spec never names. A diff over budget: lines added plus removed against the profile's `diff_budget` (400/800/1600
  for small/medium/large), which a spec can set with `diff_budget:`. Searches for the checks: bash and read-only calls
  that mention a path of the hidden checks (a check's script, its folder, Hank's runs folder where each run keeps its
  spec; not the run's own tmp, which the system prompt names). They are notes only: they never refuse finish and never
  pause the run.

## Judge checks

Objective checks come first: a command decides (tests, a parser, `ffprobe`, a pixel count). Some results only a
viewer can verify: a chart is readable, a title is centered, a text answers the question. For those a check can be a
**judge**:

```yaml
checks:
  - name: chart-readable
    judge: "The chart has a title, labelled axes, and one bar per month."
    files: [chart.png]
judge_model: strict   # optional: a model of the config; else the config's judge_model; else the run's own model
```

- **A fresh request**, not a turn of the run: a system prompt and one user message with the criteria and the files
  (text files as text, cut at 20,000 characters; png, jpg, webp and gif as pictures, encoded as `view_image` does).
  The worker's conversation, and what it claims about its work, never reach the judge. Temperature 0. The reply ends
  with `VERDICT: PASS` or `VERDICT: FAIL`; a reply without one is a fail, with its tail as the reason.
- **Only on finished work**: judges run when the step's command checks and the outputs check pass (a failing judge does not skip the next one); otherwise
  `SKIPPED: other checks fail` and no request (the baseline at the start of a run makes none either).
- **Like any check**: a pass counts in `ok` and in the budget score (+1, a fail -1); the judge's reason is in the check
  result, so a refused `finish` tells the worker what to fix. A missing file, or images for a judge model without
  `vision: true`, fail at once, with no request.
- **Measured apart**: a `judge` event per request (check, model, verdict, seconds, tokens), shown by `hank watch`;
  `hank stats` counts the judge's tokens in `judge_tokens`, not in the run's tokens: the judge may be another model
  on another server, and the per-request numbers describe the worker's own conversation.

**Known biases of LLM judges** (Zheng et al. 2023, "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena"):
*self-enhancement* (a model favors answers like its own), *position* (in a pairwise comparison the order of the
answers sways the verdict), *verbosity* (longer answers look better), and weak grading of math and reasoning. The
mitigations: an explicit rubric, a fresh context, a different or stronger judge model, reference answers where they
exist. Our choices: single-answer grading against criteria the foreman writes (no pairs, so no position bias), a fresh
context, temperature 0, and `judge_model` for a different model. The default judge is the worker's own model: the
cheapest setup and the one most exposed to self-enhancement, so EVIDENCE ("Judge checks") measures it. A judge is a
signal, not a proof: the foreman still looks at the result once at the end.

## Tools given to the local model

Same kinds of tools a frontier coding agent has, nothing domain-specific (domain know-how goes in lessons):

| tool | notes |
|---|---|
| `bash` | runs inside the sandbox, cwd = project |
| `bash_background`, `bash_output`, `kill_process` | servers/watchers for tests; killed when the run ends or pauses |
| `read_file`, `write_file`, `edit_file`, `grep` | writes confined to project, run tmp, declared extra dirs |
| `web_search` | backend: `searxng` (self-hosted), `brave` (API key file) or `foreman` (pauses, the foreman searches) |
| `web_fetch` | any http(s) URL, HTML converted to text, long pages paged with `offset` |
| `browser` | headless Chrome via Playwright: actions + accessibility tree + console/network errors + optional screenshot |
| `view_image` | only if `vision: true` (model loaded with its vision projector); `more_paths` puts several images side by side in one picture (Pillow), since only the latest image stays in the conversation |
| `update_plan` | the model's own checklist, re-shown every 8 steps |
| `run_checks`, `ask_foreman`, `finish` | see above |

**Tools by topic:** a tool can declare topics (`@tool(topics={...})`); a run sends the core tools plus the tools of its
topics (the spec's `topics:`, else the detected ones, as for the lessons) and the ones the spec names in `tools:` (an
unknown name stops `hank run` before any setup). The web tools belong to `research`; `browser` and the
background-process trio to `web` and `server`. Unused schemas no longer go out with every request (EVIDENCE, "Tools by
task type").

A cut read (`bash` output over 12,000 characters, a first `read_file` that does not show the whole file) ends with
the file's outline, the lines that define something with their numbers (`ast` for Python, a regex otherwise), so the
model reads only the part it needs instead of reading the file again in pieces.

## Help for small models (what other projects found)

Field-testing with a 3-bit local model showed three problems: it drafts the whole solution in hidden reasoning and
then emits a tiny action (and the reasoning is dropped, so it drafts again next turn), it edits through bash heredocs
instead of `edit_file`, and it plans for minutes when a task has many items. Other projects met the same problems:

- **Reasoning in tool loops**: Anthropic, OpenAI (reasoning items, gpt-oss Harmony), DeepSeek and Qwen3's template keep
  the reasoning within a tool-call chain and drop it at the next user message; OpenHands has a per-model
  `send_reasoning_content`. MiniMax reports large gains from keeping it (τ² 87 vs 64). llama.cpp has a reasoning budget
  (`reasoning_budget_tokens`, `reasoning_effort`), LM Studio accepts `reasoning_effort` (0.4.8+).
  Hank: per-model `send_reasoning` (current chain only) and `extra_body` for such parameters. A reply cut by the
  output limit (`finish_reason` "length") is followed by a user message, which would drop its draft: its last 4,000
  characters of reasoning go into the reply's content.
- **Edits**: exact string replacement was the most reliable format for Anthropic's SWE-bench agent; SWE-agent's
  linter-gated edit raised resolved tasks from 15.0% to 18.0%, and its models "repeatedly edit the same code snippet"
  after a syntax error; Aider found code wrapped in JSON worse for every model (escaping errors). Hank: keep
  `edit_file`, answer with the changed lines, reject edits that break parsing, show the closest match on a miss, and
  remind the model to use `edit_file` when it edits through bash (Claude Code does the same).
- **Decomposition**: Claude Code's TodoWrite and OpenHands' task tracker keep one item in progress; Aider's
  architect/editor split helps even weak pairs; long multi-step turns fail beyond ~6 steps without reasoning (Sinha et
  al. 2025); splitting only when the executor fails works best (ADaPT); but drip-feeding requirements hurts (Laban et
  al.), so each stage is a complete, self-contained spec. Hank: staged specs (`steps:`, see "Long tasks: checkpoints")
  with at most 3 items per step.

Sources: Anthropic extended thinking docs; OpenAI reasoning guide and Harmony cookbook; DeepSeek thinking-mode guide;
OpenHands `model_features.py` and task tracker; MiniMax M2 interleaved thinking note; llama.cpp server README; LM
Studio 0.4.8 changelog; Anthropic "SWE-bench Sonnet" post; SWE-agent (arXiv 2405.15793); Aider "code in JSON" and
"architect" posts; arXiv 2502.08235 (overthinking), 2509.09677, 2311.05772 (ADaPT), 2505.06120.

## When the model is the problem

Most users run one local model, so Hank cannot fix a model by switching to another. It has to notice, fail cheaply,
and tell the foreman what to change.

What other projects found:
- **Analysis paralysis.** In OpenHands on SWE-bench (19 models), reasoning models stayed stuck planning about three
  times as often as non-reasoning ones, and the more they overthought, the fewer issues they solved (Cuadron et al.,
  arXiv 2502.08235). Native function calling helped. No general fix was found.
- **Thinking budgets.** Qwen3 stops thinking at a budget, inserts a "time is limited, answer now" sentence and closes
  the thinking block (arXiv 2505.09388). It needs control of the generation on the server side. llama.cpp has a
  reasoning budget, with open reports of loops and hangs.
- **Sampling.** Qwen advises against greedy decoding in thinking mode (endless repetition). Low-bit quantization makes
  loops worse, and temperature only partly helps (arXiv 2606.02011).
- **Multi-turn degradation.** One message beats a long conversation (arXiv 2505.06120). Hank's checkpoints restart
  from one consolidated message.

What we measured with inkling-2-mini (IQ3_S, LM Studio; task 16a, EVIDENCE):
- On a 3D mesh built by hand, it reasoned to the reply cap four times in a row (~440 s each) and never wrote a file.
  New wording after a cut changed nothing. None of nine thinking switches stopped it: the template's
  `reasoning_effort` (default 0.9) set through the request, `chat_template_kwargs`, and a "Thinking effort level"
  line in the prompt.
- On a small request, only that prompt line halved the thinking.
- The model's recommended temperature (1.0, in the GGUF) made thinking about 1.7 times longer than our 0.2. Measure
  per model: do not assume.
- The same box passed in 33 steps once OpenSCAD was installed. The right tool turned a proof into a few lines.

Hank's answer (task 17, done):
- **Fail cheaply.** A smaller reply cap after a cut, and a pause after two cuts in a row.
- **Diagnose in the pause.** Model, spec or environment, from the signals Hank records already.
- **Give the foreman options by cost.** The approach or the tool in a note, a split spec, the hard piece written
  by the foreman, taking over.

Choosing the tool and the approach is the foreman's job. Hank's job is to show quickly when the model cannot do it
alone.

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
- `grep` implemented in Python (no external binaries); paths via `pathlib`.
- Config, lessons, runs and history in the OS-standard places (`platformdirs`): `~/.config` / `~/.local/share` on Linux,
  `~/Library/Application Support` on macOS, `%APPDATA%` / `%LOCALAPPDATA%` on Windows.
- Secret locations per OS (SSH/GPG keys, cloud CLIs, gh, git credentials, macOS Keychains, Windows Credential Manager
  files) in one table.
- Browser tool and smoke check find Chrome/Chromium/Edge on each OS.
- CI runs the test suite on ubuntu-latest, macos-latest and windows-latest.

## Small or large workers: model profiles

Hank must work as well with a 3-bit model on a 16 GB GPU as with a 120B model on a server. Many guard-rails exist only
because small models need them (the block after steps without a change, frequent reminders, short segments, early
compaction); for large models they become friction. So the worker's capability is configuration, not code:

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
| steps per budget segment (`max_steps`) | 50 | 100 | 200 |
| budget segments before a pause (`max_segments`) | 4 | 4 | 4 |
| steps without a change to the work's files before the block (only a step that changed the content of a file of the work ends the streak) | 12 | 25 | off (warning only) |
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
- **Every run is recorded automatically** in its own folder (`~/.local/share/handyhank/runs/<id>/`: `state.json`,
  `events.jsonl`, `log.txt`). The run folders are the history: no separate `history.jsonl` until a concrete need shows
  up (a task `kind` field, or runs pruned while their numbers should stay).
- **The foreman adds one line after review:** `hank verdict <run-id> pass|fail ["short note"]` (done, task 14; `pass` =
  the work was kept as it is, `fail` = the foreman had to fix or redo it). Kept in `state.json` and as a `verdict` event;
  refused while the run is running; a new verdict replaces the old one.
- **`hank stats`** prints one row per run (done, task 12: steps, requests, tokens, minutes, tokens per request, model
  time, tool mix, finished, verdict, judge tokens, from `state.json` and `events.jsonl`). **`hank stats --card`**
  (done, task 14) is the report card: one row per model and profile with runs, finished, paused, pass and fail
  verdicts, pass rate among the judged runs, median steps and minutes, tokens per run. Next: strengths and weaknesses
  by task kind and the recommended task size; the skill tells the foreman to read it before sizing a task.
- **Autonomy adapts by itself:** each model's effective limits (max steps, read-only block, segment length) start from
  its profile and move one notch up after a streak of `pass` verdicts on that kind, one notch down after `fail` (deferred).
  No rules to configure by hand; `autonomy: fixed` in the config turns adaptation off.

The user-facing surface stays tiny: install, point Hank at a model, use it. History and autonomy work behind the scenes.

## Long tasks: checkpoints

Small local models lose track on long tasks and context windows are small (e.g. 64k). A **checkpoint** restarts the
conversation from the system prompt and a new first message that says what is done, instead of the whole history.

**Staged specs** (task 9d). A spec may list `steps:`, each with a `goal` and optional `checks` (same format as the
spec's); field evidence says at most 3 self-contained items per step (EVIDENCE, task 6). The first message shows the
task's goal, a `Done:` list (the summaries of the finished steps), `STEP k of n` with the current step's goal, and a
`Next:` list (the first line of each later step's goal). `run_checks` and `finish` use the current step's checks; on
the last step, its checks and the spec's. When `finish` passes on a step that is not the last, its summary is kept
(`steps_done` in the state, a `step_done` event) and the conversation restarts as `[system, first message at the next
step]`: the old tool results are dropped, the work stays on disk, the plan is cleared. The run's step counter and
budget segments keep counting across steps (a fresh budget per step would need a second counter): a finished step
counts as progress, so the segment in which it happens ends with an extension, and the next baseline score is taken
then, with the new step's checks. `hank status`, the report and `hank watch` show the step. A spec without `steps:`
works as before. Steps are for work that does not fit one stage: on a tiny task the restart costs more than it saves
(the model reads the files again; EVIDENCE, task 9d field test).

```yaml
goal: Notes are saved under file names made from their titles.
steps:
  - goal: Add slugify(title) to a new module textutil.py, with unittest tests.
    checks: [{name: slugify, cmd: python3 -m unittest -q test_textutil}]
  - goal: note_path(title) in notes.py uses slugify; a test for it in test_notes.py.
checks: [{name: all-tests, cmd: python3 -m unittest -q}]   # run when the last step finishes
```

**Segments with a model-written summary** (not built yet): when a segment reaches the profile's segment length or the
conversation reaches a fraction of the model's context, Hank asks the model (one call, no tools) for a **progress
summary** (done, current state, remaining, open problems, key facts learned), then restarts the conversation from
`[system, task, summary, current plan]`. A staged spec gets its summaries from `finish`, so this is the same restart
with the summary asked for at the end of a segment.

**Runs should not fail.** A run ends as `done` or as a resumable pause (`needs_input` with a summary and a question for
the foreman); `hank resume` continues it. Step budget, stalls, interrupts (Ctrl-C, SIGTERM) and transient server
errors (connection refused or dropped, timeouts, HTTP 5xx, after retries with the model's `retry_waits`, default 5, 20
and 60 s) all become pauses. `failed` is left for what cannot be resumed (a broken spec, a missing repo, an HTTP 4xx:
the request itself is wrong). With no tool call pending, the foreman's answer reaches the model as a user message.

**Dynamic budget instead of a fixed step limit.** `max_steps` (profile, overridable in the spec) is the budget of one
segment. When it runs out, the runner runs the checks once and scores them: checks passing, minus the error lines of
the failing ones (a check may give `metric: <regex>`, whose first group is a number where lower is better, used
instead of its error lines). The score is compared with the one at the start of the segment (for the first segment,
the checks run once when the run starts). Improved → one more segment (a `budget` event; the model is told "Budget
extended: N more steps"); not improved, or `max_segments` (profile knob, 4) reached → a pause for the foreman
(`question_kind: budget`, with the last check results), and `hank resume` grants one more segment. A spec without
checks pauses at the end of its first segment. Not done yet: a wall-clock limit.

**Stall detection**, modeled on OpenHands' StuckDetector (the idea, not its code); a flat step count cannot tell a
stuck agent from a working one. Checked after every turn (`stall.py`) on a ring of the last steps (as many as the
longest pattern) since the last foreman message, each step kept as `(action key, result key, error?)`; cheap, no help
from the spec. Thresholds are OpenHands' defaults, profile knobs (`stall_repeat`, `stall_error`, `stall_monologue`,
`stall_pingpong`) that a spec can override:

| pattern | rule |
|---|---|
| repeated action and result | the same action with the same result 4 times in a row |
| repeated action and error | the same action failing 3 times in a row |
| monologue | 3 identical replies without tool calls |
| ping-pong | A-B-A-B-A-B over the last 6 steps, results included |
| compaction loop (not yet) | compaction cannot get the conversation under the budget (the recent messages alone are too big) |

- *Same action*: tool name + arguments as sorted JSON. *Same result*: for `bash`, the command and the exit code (as
  OpenHands does: output differs in pids and timings); for other tools, the first line of the result without its
  digits (seconds, counts, pids). *Error*: a result that starts with `ERROR` or a `bash` exit code other than 0.
- On a stall OpenHands stops the agent with an error; Hank does not fail. First a message to the model naming the loop
  ("you ran X three times with the same error: change approach, or ask the foreman"); if a loop is found again
  within a ring's length of steps after that warning, a pause for the foreman (`question_kind: stall`, the loop and
  the last actions in the question), who answers and resumes; the answer starts a new ring. With segments, the pause
  will also write a checkpoint (progress summary).

## Foreman-side cost ledger

`hank cost [paths...] [--since ISO] [--until ISO] [--json]` (done, task 12) sums the token usage that the foreman
agent recorded in its session logs: API calls, input, cache write, cache read, output. Each API call counts once
(Claude Code writes one line per content block, all with the same message id and usage). With no paths it reads the
newest Claude Code session of the current folder (`~/.claude/projects/<the path with every non-alphanumeric character
as "-">/`) together with that session's subagent logs (`<session>/subagents/**/*.jsonl`, a workflow's agents included), since a foreman that delegates to
subagents spends most of its tokens there. A run's window is `--since` its start (UTC). Each agent's log format is one
small parser (`claude_code_calls`); Codex (`~/.codex/sessions/**/*.jsonl`) is next. It is approximate when the foreman
did other work in the same window, but it makes "is delegating worth it?" a number instead of a guess.

## Integrations: any coding agent

Hank is agent-agnostic. The agent that coordinates ("the foreman") can be Claude Code, OpenAI Codex CLI, Gemini CLI,
Cursor, OpenCode, GitHub Copilot, Cline, Aider... Three layers, from universal to convenient:

1. **CLI** (`hank run|brief|resume|say|verdict|report|status|watch|list|lesson|stats|cost|doctor|mcp`): works with any
   agent that can run shell commands.
   Reports go to stdout; exit codes signal done (0), paused for the foreman (3: a question, out of steps, a
   stall, a server error), failure (1).
2. **Agent Skill** (`skills/handy-hank/SKILL.md`, the open Agent Skills standard): one file that teaches the foreman
   when to delegate, how to write specs and the 3-5 calls workflow. Frontmatter uses only `name` and `description`
   for maximum portability; the body is agent-neutral ("you, the foreman"), never Claude-specific.
3. **MCP server** (`hank mcp`, stdio JSON-RPC, no external deps): tools `hank_run`, `hank_brief`, `hank_status`,
   `hank_wait`, `hank_report`, `hank_resume`, `hank_say`, `hank_verdict`, `hank_lesson`. `hank_run`, `hank_brief` and
   `hank_resume` start the run with `--background`, so those calls return at once; `hank_wait` waits up to `seconds`
   (default 50), then returns the status.

Packaged extras: the plugin in `.claude-plugin/` (`plugin.json` + `marketplace.json`) installs in Claude Code, Codex
CLI and GitHub Copilot CLI; `gemini-extension.json` is the Gemini CLI extension; OpenCode takes a copy of the skill
and `hank mcp` in its config.

The cost ledger reads Claude Code's session logs (`~/.claude/projects`); Codex's session logs are not built yet
(docs/ROADMAP.md item 4).

## Package layout

```
src/handyhank/
  cli.py        # CLI: run, brief, resume, say, verdict, report, status, watch, list, lesson, stats, cost, doctor, mcp
                # (once a day, it says when PyPI has a newer version)
  config.py     # config loading: package defaults + ~/.config/handyhank/config.yml
  default_config.yml # the package defaults
  models.py     # model profiles, server probes
  run.py        # a run's state, log and inbox under the runs folder
  sandbox.py    # bubblewrap on Linux, sandbox-exec (Seatbelt) on macOS, none when the config sets `sandbox: false`
  tools.py      # tool implementations + review guards
  toolkit.py    # the @tool decorator: JSON schemas built from the signatures, the tools picked by topic
  agent.py      # loop, segments, pause/resume, checks gate
  report.py     # report rendering
  stats.py      # per-run numbers and the report card (hank stats --card), the foreman-side cost ledger (hank cost)
  stall.py      # stall detection
  doctor.py     # `hank doctor`
  secrets.py    # secrets masked in what the foreman reads
  util.py       # small text helpers
  mcp.py        # minimal MCP stdio server (no external deps)
  prompts.py    # system prompt + first message (English; `language` option for replies)
  prompt.md     # the system prompt text that prompts.py fills in
  lib/browser.cjs, checks/web_smoke.py, lessons/*.md
```

Dependencies: Python ≥ 3.10, PyYAML. Optional: Pillow (image downscaling), Node + playwright-core (browser tool).
The sandbox needs bubblewrap on Linux; sandbox-exec ships with macOS.
