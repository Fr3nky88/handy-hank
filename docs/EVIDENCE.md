# Evidence: what Hank does, how well, and what it saves

The source for every claim about Hank's value in the README. Numbers are measured, never estimated; where a number
does not exist yet, this file says so. Updated after every Hank run.

## Setup

| role | what |
|---|---|
| Foreman (designs, writes specs and acceptance tests, reviews) | Claude Opus 5.5 (`claude-opus-5-5`) in Claude Code (CLI) |
| Worker (writes the code) | Inkling 2 Mini, AtomicChat "AD" build (`inkling-2-mini`): MoE 128×1.8B, GGUF IQ3_S (~3 bits per weight, 13.7 GB), vision projector on |
| Model server | LM Studio, Vulkan backend, context loaded at 65,536 tokens (the model's max is 1M), temperature 0.2 |
| Machine | AMD Radeon RX 6900 XT (Sapphire Nitro+ OC, Navi 21, 16 GB VRAM), AMD Ryzen 7 5800X, 64 GB RAM, Linux |
| Hank | built by Hank itself: each task runs with the Hank of the previous task (tasks 1-4 with the prototype or the working copy, from task 6 with a stable runner on the last good commit) |

How the numbers are measured:

- **Local tokens** come from the model server's `usage` in each reply. "Read" is the sum of the prompt tokens of every
  request, so the same history is counted again at each step; most of it is served from the server's prompt cache.
- **The foreman's usage per task** is counted in tokens by type (output, and input: cache reads, cache writes, plain
  input), never in money: prices change with the model and the plan, token counts do not. It is measured in a clean,
  dedicated foreman session (`claude -p --output-format json`, the same model, a throwaway worktree at the task's
  starting commit), never inside a working conversation, whose context would inflate every call. Two runs per task,
  same description, same acceptance tests, same checks: **foreman alone** (it writes the code itself) and
  **foreman + Hank** (it writes the spec, runs `hank run`, reviews). Saving = 1 − tokens with Hank / tokens alone, per
  type.
- **Foreman fixes** = changes the foreman made to Hank's code after review.

## Results per task (Hank building Hank)

| # | task | steps | min | local tokens read / generated | outcome | foreman fixes |
|---|---|---|---|---|---|---|
| 1 | package structure | 60 | 60 | 2.22M / 113k | package created; lint, size and data checks failed | (previous session, not recorded) |
| 2 | code-quality pass | 50 | 36 | 1.69M / 61k | worse (more lines, 98 lint errors); reverted, foreman redesigned the core | reverted |
| 3 | port 17 tools and the CLI to the new core | 60 | 49 | 2.52M / 87k | tests green; lint and size left open | none recorded |
| 4a | cleanup: lint, prompt to a file | 60 | 18 | 2.53M / 40k | lint errors 36 → 14; step limit reached | none |
| 4b | cleanup, part 2 | 50 | 16 | 1.42M / 32k | ruff check and format clean, tests green | 1 docstring (restored two selector examples) |
| 5 | model profiles (new module from 8 acceptance tests) | 60 | 67 | 2.13M / 136k | all 15 tests green, lint clean; size guard 1138 > 1130 accepted | none |
| 6 | foreman messages, events, `watch`, `status` (2 stopped attempts, then 4 stages) | 156 | 121 | 2.82M / 231k | all 20 tests green, lint clean; stages 2 and 3 closed with `finish` | rewrote `status`/`watch` (112 → 66 lines) and the event code; two setup faults of the foreman's fixed |
| 7 | small-model aids: edit feedback and parse guard, closest match, bash-edit reminder, per-model `extra_body` and `send_reasoning` (2 stages) | 44 | 14 | 0.73M / 26k | 27 tests green; both stages closed with `finish` | made the code shorter (parse table, edit snippet, reasoning filter); added the missing-argument check |
| 8 | lessons per profile and per model; the small profile's working method as a lesson (1 stage, `send_reasoning` on) | 19 | 4 | 0.27M / 6k | 33 tests green; closed with `finish` | restored the lesson's list markers; model resolved before any setup, with a one-line error for an unknown name |
| 9a | runs that do not fail: server errors retried then a pause, Ctrl-C and SIGTERM a pause, the answer a user message when no call is pending (2 stages, working method only in the lesson) | 47 | 9 | 0.80M / 13k | 39 tests green; both stages closed with `finish` | one loop made plainer (`answer_open_calls`) |
| 9b | stall detection (four loop patterns, a warning, then a pause; thresholds per profile) (2 stages, working method as HOW TO WORK in the task message) | 51 | 18 | 1.21M / 28k | 48 tests green; both stages closed with `finish` | docstrings and one redundant line in `stall.py`; `check_stall` rewritten with early returns |
| 9c | dynamic step budget: segments of `max_steps`, the checks scored at the end of each, one more segment while they improve (cap 4), else a pause; exit code 4 gone (2 stages; stage 2 run by the stage-1 runner) | 44 | 15 | 0.80M / 22k | 55 tests green; both stages closed with `finish` | restored the 60-line cap on a failing check's error lines, lost in a heredoc edit |
| 9d | staged specs as checkpoints: `steps:` with their own checks, `finish` on a step restarts the conversation at the next one, a finished step counts as progress for the budget (2 stages, still split by hand) | 59 | 15 | 1.11M / 20k | 66 tests green; both stages closed with `finish` | none: both diffs equal to the foreman's reference |
| 10 | any task: generic system prompt, `software` lesson for code projects, `outputs:` listed in the first message, checked at `finish` and shown in the report (2 stages; the five domain lessons written by the foreman) | 37 | 8 | 0.41M / 10k | 76 tests green; both stages closed with `finish` | none: both diffs equal to the foreman's reference |
| 11 | polish from task 10's field notes: a plain folder's files in the first message and its changed files in the report, `LC_NUMERIC=C` for the task's commands, `view_image` with `more_paths` side by side (2 stages) | 52 | 13 | 0.71M / 18k | 81 tests green; both stages closed with `finish` | none in Hank's code (both diffs equal to the reference); after the field tests, a `view_image` docstring and a video-lesson line naming `more_paths` |
| 12 | evidence pipeline, first half: `hank stats` (one row per run from `state.json` and `events.jsonl`) and `hank cost` (the foreman's tokens from its Claude Code session logs, each API call once) (2 stages) | 44 | 12 | 0.78M / 16k | 85 tests green; both stages closed with `finish` | none: both diffs equal to the foreman's reference |
| 13 | the benchmark's local half: `bench/run.py` from 3 acceptance tests and a behavior checklist, **no code in the spec** (1 stage; the step-event fix and the six bench tasks written by the foreman) | 12 | 7 | 0.20M / 10k | 89 tests green at the first `run_checks`; closed with `finish` | cosmetic: a one-line skip message, a simpler run-id match, a file-safe model id, help texts, flushed progress lines |
| 14 | judge checks (A); `hank verdict` and `hank stats --card` (B); field fixes: state before the baseline checks, a cut reply keeps its draft, only progress resets the reading block, a cut read ends with an outline (C) (a stopped unstaged attempt at A, then staged specs of 3, 2 and 3 steps) | 282 | 132 | 6.45M / 195k | 108 tests green; every step closed with `finish` | A: a failing judge skipped the next judge check, `judge()` and `image_url()` shortened; B: `card()` and `cmd_stats` shortened; C: the outline code rewritten shorter, the outline of a `read_file` only on a first read |
| 15 | tools by task type (`@tool(topics=...)`, `pick()`, the spec's `tools:`), a resumed run saved at once, a budget extension saved at once (staged spec, 4 steps; the removals before it by the foreman) | 88 | 20 | 1.19M / 26k | 119 tests green; every step closed with `finish`; no steer | none (kept as is) |
| R | release cleanup: an unknown context size reported once (anomaly `context`), no state defaults for runs saved by older versions, `Agent.turn` split into short methods (3 stages; the model was loaded at 32k instead of 64k, so the reply room was 8,192) | 130 | 88 | 2.88M / 123k | 142 tests green; stage A needed 4 foreman notes and two resumes after cut replies (77 steps for a change of about 10 lines), stage B none (13 steps), stage C paused at its 40-step limit with every check green but the size guide | two one-use helpers put back inline, a plainer reply-room line, the warning keyed by server and model; a pause cause that outlived its pause (a resumed run ended `done` with `cause: model`), seen in stage A's events and fixed with a test |
| README | README and CONTRIBUTING from the sources (staged spec of 3 steps; a checker of the sections, links, YAML blocks, commands, config and spec keys, and every number with % or $ against EVIDENCE; one question on the later steps' titles, one interruption) | 168 | 118 | 4.76M / 58k | every check passed; closed with `finish` | 24 corrections of what no check could see: the sandbox "hides the home" (it is read-only), `hank say` "on a finished run" (refused), `hank status` "one line", a check timeout maximum that does not exist, `bench/ab.py` "needs an API key", `model: local-model` in the quickstart, the bench task descriptions, repeated paragraphs |
| 18 | private tasks and the network (issue #3): `network: false`, `secrets:` masked for the foreman, `private: true` with local models only; 10 acceptance tests written by the foreman (3 steps; the first run lost to a check of the foreman's that selected no test, then a GPU crash; the last two steps in a second run, at 32k and then 64k after a second crash) | 171 | 76 | 5.30M / 99k | 182 tests green; every check passed; step 1 code right from the first run (its check could not pass) | the masked values cached before the state existed (a value could leak into early events: now set when the run starts); the web-tool filter and the secret lookup each written in one place; `hank status` masked once |
| 19 | the review of each run in `hank stats` (issue #11): minutes from a run's end to its verdict and the foreman's tokens in them, from its session logs; 6 acceptance tests by the foreman (2 steps; ROCm engine after a GPU crash at step 33) | 104 | 86 | 3.70M / 90k | 188 tests green after the review | step 1 clean (8 steps); in step 2, 35 minutes on a constraint of the foreman's spec it could not meet: the new columns changed an existing test the spec forbade touching, so Hank hid the review columns when no session log was found; the foreman updated that test instead and read the session logs once for all runs (`hank stats` 12.5 s to 0.6 s over 181 runs and 70 MB of logs) |
| 20 | `hank doctor` (issue #2): the model probed live with one request (does it answer, call tools, where its reasoning comes back, its context size), then the machine, each problem with a fix; 26 acceptance tests by the foreman (3 steps, one run, no pause; the step budget extended once at step 60) | 118 | 53 | 4.21M / 72k | every check passed; verdict fail; 216 tests green after the review | the code worked but was long: 456 lines, each check a five-key dict written out, rewritten to 232 with one helper; a made-up macOS fix (sandbox-exec comes with macOS, not with the Xcode tools); the context check dropped when the server is down; found by running it here: LM Studio answers a model id it does not know with its loaded model, now a warning |
| 21 | the rest of `hank doctor`'s model probe (issue #2): tokens per second, the request field that makes the model think less, whether the chat template renders the reasoning sent back, vision, the context and quantization the server reports (LM Studio, llama.cpp, Ollama, vLLM), `--all`, and docs/MODEL-SERVER.md; 18 acceptance tests by the foreman (4 steps, one run, two pauses after cut replies, one steer) | 240 | 119 | 8.99M / 170k | paused out of steps in step 4 with lint and one test red; verdict fail; 234 tests green after the review | `contextlib` used without its import (fixed by the main session); the effort check named one field of the four it tried; runs skipped Ollama's context to get past the end-to-end tests' own fake server, which the foreman's spec had missed (that server now answers 404 off the chat path, and runs read Ollama's context as the spec asked); the quantization's bits with one regular expression instead of a 9-line loop; a `|` that split the README's command table |
| 22 | guards that look at the effect and the project's formatter (issue #12), `hank doctor`'s speed from one streamed request (#2): a step is progress only when the content of a file of the work changed, a command's output withheld while blocked, a command that puts changed files back to an older version named with a saved copy, the formatter after each `edit_file` and `write_file` (the spec's or the config's `format`, else ruff, black, prettier, gofmt or rustfmt when the project configures them); 22 acceptance tests by the foreman (4 steps, one run; two steers, one extra segment, one question) | 270 | 143 | 9.42M / 165k | every check passed; verdict pass; 249 tests green after the review | the work state's cache was reset by every read step, so the next command re-hashed every file of the work (now kept, as the spec asked); the cleanup of the saved copies (11 lines to 6) and the doctor's token test (20 lines to 10) made shorter; a README typo |

The first review measured by task 19's own code was task 19's: 3.2 minutes from the run's end to the verdict, 9,266
output tokens of the foreman and 5.77M input tokens read. The input is mostly cache reads of a long session: the
review reread a conversation of several hundred thousand tokens on each of its turns, so the reviewer's context
weighs more than the diff it reads.

Task 20, step by step. Step 1 (the command and the probe): Hank steps 1-32, 16 minutes. It read for 8 steps, one
reply took 509 s and generated 15,982 tokens drafting the module, and `write_file` wrote it at step 9. Step 2 (the
context size): steps 33-54, 8 minutes, 4 `edit_file`. Step 3 (the machine): steps 55-118, 28 minutes, with replies of
398 s and 165 s. Against the spec, it added code through a python heredoc and a `cat >>` heredoc, and it ran
`git stash` and `git stash pop` in the working copy to see whether a lint error was older than its change. That was
harmless here: the stash came back at once, and the untracked files are not stashed. Then 30 steps (about 7 minutes) went to lines over 120
characters, found with `awk` and fixed by 20 `edit_file` calls. Over the run: bash 72, edit_file 35, update_plan 4,
read_file 3, finish 3, write_file 1. Two errors (an `edit_file` without `path`, both retried at once), no loop, 36.0k
prompt tokens and 615 generated per request, median 8.2 s. Hank's own `hank doctor` run, inside its sandbox, failed
the sandbox check, which is right: bubblewrap cannot start inside bubblewrap. The sandbox hides the home, so that run
read the package defaults (`model: local-model`), and LM Studio answered as `inkling-2-mini` with an "ok" from the
doctor; that case is now a warning. Run outside the sandbox, every check on this machine was ok. The review took 3.9 minutes from the run's end to the verdict: 12,401 output tokens and 1.15M input tokens, from
the review's own session log (a workflow subagent's, given to `hank stats --sessions`). The GPU at its 260 W cap: at
most 264 W and 91 °C junction, no crash.

Task 21, step by step. Step 1 (speed and effort): Hank steps 1-26, 29 minutes, 8 of them paused. After 9 reads, two
replies in a row were cut at the 4,096-token reply limit with no tool call (378 s and 132 s); the foreman resumed with
a plan-first note (stop reading, one small `edit_file` per reply, in a given order) and the step closed 12 minutes
later. Step 2 (send_reasoning and vision): steps 27-52, 17 minutes, the same pause after 8 reads (392 s and 137 s) and
the same kind of note. Step 3 (`served()` in models.py, the context, the quantization): steps 53-81, 18 minutes; the
harness blocked three streaks of 12-14 read-only steps. Step 4 (`--all`, the "model" key, the docs): steps 82-240, 54
minutes. To find why an end-to-end test failed, Hank copied cli.py, doctor.py and models.py to /tmp and overwrote
them with `git show HEAD:<file>`, twice. Nothing was lost: the copies were current, and the sandbox's /tmp is the
run's own folder. A `hank say` note told it to put them back and never overwrite files with git. Then about 40 steps
went to lines over 120 characters, one `edit_file` at a time, and its last edit used `contextlib` without importing
it: the segment's 60 steps ran out with lint and one test red. Over the run: bash 160, edit_file 63, read_file 12,
finish 3, update_plan 1, write_file 1; 7 `edit_file` calls without `path`, one stall (the same edit four times), no
loop; 37.3k prompt tokens and 704 generated per request, median 8.1 s, 5 replies over 180 s. Run here after the
review, `hank doctor` on inkling-2-mini took 13 s: 17.7 tokens/s, no request field halves the reasoning, the chat
template renders the reasoning sent back (+486 prompt tokens), images accepted, 65,536 tokens of context from LM
Studio, and IQ3_S a warning, as the owner chose. The review took 8.6 minutes from the run's end to the verdict:
18,265 output tokens and 2.79M input tokens, from this project's session logs (the main session's fix included). The
GPU at its 260 W cap: at most 268 W and 81 °C junction, no crash.

Task 22, step by step. Step 1 (the work state by content, the block by effect): Hank steps 1-62, 45 minutes. It read for
13 steps until the old guard blocked it, made two one-line edits to the same line, then read the same files again for
about 20 steps. At 28 minutes a foreman note (stop reading; one `edit_file` per reply, the first four edits named in
order) got it going, and the step closed 17 minutes later. Step 2 (the put-back note, the lesson line): steps 63-105, 26
minutes, the same pattern: 22 steps of whole-file reads and no edit, then it tried to get around the old guard with
`echo hello && pwd` and a `sed` into /tmp, the gaming this task removes. A second note with six edits and their anchors
closed it 16 minutes later. Step 3 (the formatter): steps 106-160, 30 minutes, no note; three `edit_file` calls passed
the word "old" as the text to replace. Step 4 (the doctor's speed, the docs): steps 161-270, 41 minutes with two pauses.
It ran out of steps at the cap of 4 segments with the docs check red; the foreman resumed it with one more segment and
the README edits with their line anchors. Then it asked about a parenthesis in the spec that was the foreman's
instruction, not README text, which it had copied into the README; the answer was to replace it with the list it
described. Over the run: bash 175, edit_file 70, read_file 14, update_plan 5, finish 4, run_checks 1, ask_foreman 1; 22
results blocked by the old guard, 3 `edit_file` calls without `path`, no loop; 34.9k prompt tokens and 612 generated per
request, median 9.7 s, 6 replies over 180 s (183-259 s, 5.5k-8.6k generated tokens each). The runner was the previous
version, so this run had neither the new guard nor the formatter. Run here after the review, `hank doctor` read 40.7
tokens/s with the first token in 0.16 s. A 12-step run on a scratch project with `[tool.ruff]` showed both formatter
notes: "failed (rc=127)" while `.venv/bin/ruff` was a link into the home the sandbox hides, and "left test_calc.py as it
was" with the binary itself. After the failure note inkling spent steps 4-9 looking for ruff. The review took 7.1
minutes from the run's end to the verdict: 15,532 output tokens and 1.58M input tokens, from the review's own session
log (a workflow subagent's, given to `hank stats --sessions`). The GPU at its 260 W cap: at most 266 W and 81 °C
junction, no crash.

Task 18's machine trouble: the GPU (a Sapphire Nitro+ OC RX 6900 XT) fell off the PCIe bus four times that day, each
time while LM Studio was processing a prompt. Not the VRAM: the fourth crash came at 32k context with 1.3 GiB free
(64k uses 15,652 of 16,368 MiB, 32k 14,834). In the 4 s before it the power went from 108 W to the 289 W cap and the
junction temperature from 61 to 96 °C. With the power cap at 260 W (the driver's minimum) the second run of task 18
finished at 64k without a crash: power at most 265 W, junction at most 91 °C. Most of its minutes are at 260 W.

## Per-run data (how the worker model behaves)

Collected from every run (today from `state.json` and `log.txt`; from task 6 on, from `events.jsonl`). All with
inkling-2-mini; other models will be added as they are tried. From task 12 on, the rows come from `hank stats`, which
reads the reply events: the median model time and the slow count are **per request**. Earlier rows came from
`log.txt`, where a turn's model time is repeated for each tool call in it, so batched turns weigh more (task 9d,
stage 2: 16 s per step against 8.8 s per request).

| run | steps | requests | replies without a tool | prompt tokens per request | generated per request | median model time per step (from 12: per request) | steps over 180 s (from 12: requests) | tools used |
|---|---|---|---|---|---|---|---|---|
| 4a | 60 | 60 | 0 | 42.2k | 671 | 8 s | 1 | bash 59, edit_file 1 |
| 4b | 50 | 50 | 0 | 28.4k | 633 | 11 s | 0 | bash 34, edit_file 16 |
| 5 | 60 | 63 | 3 | 33.8k | 2,158 | 18 s | 3 | bash 60 |
| 6, whole task, 4 context files | 4 (stopped) | 4 | 0 | 15.4k | 4,384 | 108 s | 1 | bash 4 |
| 6b, whole task, no context files | 11 (stopped) | 9 | 0 | 14.9k | 4,304 | 12 s | 3 | read_file 5, bash 6 |
| 6 stage 1 of 4 (staged spec) | 30 | 30 | 0 | 18.1k | 910 | 19 s | 0 | bash 29, run_checks 1 |
| 6 stage 2 of 4 | 21 (finished) | 21 | 0 | 12.6k | 343 | 9 s | 0 | bash 18, run_checks 2, finish 1 |
| 6 stage 3 of 4, first try | 30 | 30 | 0 | 19.4k | 1,216 | 11 s | 2 | bash 29, update_plan 1 |
| 6 stage 3 of 4, retry (test visible, plan first) | 30 (finished) | 30 | 0 | 19.9k | 909 | 9 s | 0 | bash 25, update_plan 2, grep 1, run_checks 1, finish 1 |
| 6 stage 4 of 4, **no sandbox** | 30 | 28 | 1 | 22.8k | 2,754 | 14 s | 3 | bash 13, read_file 10, edit_file 5, update_plan 2 |
| 7 stage A of 2 (how-to-work header) | 19 (finished) | 17 | 0 | 14.2k | 776 | 14 s | 0 | bash 6, edit_file 6, read_file 2, update_plan 2, run_checks 2, finish 1 |
| 7 stage B of 2 (how-to-work header) | 25 (finished) | 23 | 0 | 21.2k | 568 | 12 s | 0 | edit_file 9, bash 7, read_file 5, update_plan 2, run_checks 1, finish 1 |
| 8 (how-to-work header, `send_reasoning` on) | 19 (finished) | 19 | 0 | 14.0k | 298 | 7 s | 0 | bash 10, edit_file 3, update_plan 3, write_file 1, run_checks 1, finish 1 |
| 9a stage 1 of 2 (lesson only, no header in the spec) | 27 (finished) | 27 | 0 | 19.4k | 234 | 5 s | 0 | bash 20, edit_file 5, run_checks 1, finish 1 |
| 9a stage 2 of 2 (lesson only) | 20 (finished) | 18 | 0 | 15.3k | 360 | 10 s | 0 | bash 18, run_checks 1, finish 1 |
| 9b stage 1 of 2 (HOW TO WORK in the task message) | 32 (finished) | 31 | 0 | 28.9k | 690 | 10 s | 1 | bash 11, edit_file 9, read_file 6, update_plan 2, grep 1, write_file 1, run_checks 1, finish 1 |
| 9b stage 2 of 2 (HOW TO WORK in the task message, stall detection on) | 19 (finished) | 16 | 0 | 19.6k | 424 | 10 s | 0 | edit_file 6, read_file 4, bash 4, update_plan 2, run_checks 2, finish 1 |
| 9c stage 1 of 2 | 29 (finished) | 24 | 0 | 27.8k | 784 | 13 s | 1 | bash 19, edit_file 6, update_plan 2, run_checks 1, finish 1 |
| 9c stage 2 of 2 (runner with the dynamic budget) | 15 (finished) | 11 | 0 | 12.5k | 263 | 10 s | 0 | edit_file 5, read_file 3, update_plan 2, bash 2, grep 1, run_checks 1, finish 1 |
| 9d stage 1 of 2 | 35 (finished) | 35 | 0 | 26.9k | 423 | 8 s | 0 | bash 21, edit_file 10, update_plan 2, run_checks 1, finish 1 |
| 9d stage 2 of 2 (runner with stage 1) | 24 (finished) | 14 | 0 | 11.9k | 369 | 16 s | 0 | edit_file 10, bash 9, update_plan 3, run_checks 1, finish 1 |
| field test 9d: 2-step spec (`steps:`), toy repo | 21 (finished) | 21 | 0 | 5.6k | 254 | 6 s | 0 | bash 8, update_plan 4, write_file 2, edit_file 2, run_checks 2, finish 2, read_file 1 |
| field test 9d: the same task as one spec | 16 (finished) | 16 | 0 | 6.3k | 230 | 6 s | 0 | bash 7, update_plan 3, write_file 2, edit_file 2, run_checks 1, finish 1 |
| 10 stage A of 2 (generic prompt, `software` lesson, topic detection) | 22 (finished) | 19 | 0 | 13.7k | 310 | 7 s | 0 | bash 7, read_file 5, edit_file 4, update_plan 2, grep 1, write_file 1, run_checks 1, finish 1 |
| 10 stage B of 2 (`outputs:`; runner with stage A) | 15 (finished) | 14 | 0 | 10.4k | 313 | 10 s | 0 | bash 6, edit_file 5, update_plan 2, run_checks 1, finish 1 |
| field test 10: data summary and chart, plain folder (`topics: [data]`; stale `[general]` lesson, see below) | 15 (finished) | 15 | 0 | 6.7k | 267 | 5 s | 0 | bash 9, update_plan 2, write_file 1, view_image 1, run_checks 1, finish 1 |
| field test 10: 3 s title video, plain folder (`topics: [video]`; stale `[general]` lesson) | 11 (finished) | 10 | 0 | 7.7k | 257 | 6 s | 0 | bash 6, update_plan 2, view_image 1, run_checks 1, finish 1 |
| field test 10 again, data, clean runner | 18 (finished) | 17 | 0 | 8.1k | 398 | 7 s | 0 | bash 12, update_plan 2, write_file 1, view_image 1, run_checks 1, finish 1 |
| field test 10 again, video, clean runner | 16 (finished) | 16 | 0 | 7.8k | 170 | 7 s | 0 | bash 7, view_image 5, update_plan 2, run_checks 1, finish 1 |
| 11 stage A of 2 (plain folders, `LC_NUMERIC=C`) | 22 (finished) | 20 | 0 | 13.0k | 365 | 9 s | 0 | bash 11, edit_file 7, update_plan 2, run_checks 1, finish 1 |
| 11 stage B of 2 (`view_image` with `more_paths`; runner with stage A) | 30 (finished) | 29 | 0 | 15.4k | 380 | 9 s | 0 | bash 24, update_plan 2, edit_file 2, run_checks 1, finish 1 |
| field test 11: the title video again, plain folder, task-11 runner (`more_paths` in the schema only) | 16 (finished) | 16 | 0 | 8.3k | 212 | 7 s | 0 | bash 8, view_image 4, update_plan 2, run_checks 1, finish 1 |
| field test 11b: the same, the `view_image` description says only the latest image stays | 29 (finished) | 29 | 0 | 7.7k | 160 | 6 s | 0 | view_image 15, bash 11, update_plan 1, run_checks 1, finish 1 |
| field test 11c: the same, the video lesson names `more_paths` | 12 (finished) | 10 | 0 | 7.2k | 226 | 6 s | 0 | bash 7, update_plan 2, view_image 1, run_checks 1, finish 1 |
| 12 stage A of 2 (`hank stats`) | 19 (finished) | 16 | 0 | 16.0k | 411 | 9.1 s | 0 | bash 8, edit_file 6, update_plan 2, write_file 1, run_checks 1, finish 1 |
| 12 stage B of 2 (`hank cost`; runner with stage A) | 25 (finished) | 25 | 0 | 20.9k | 387 | 11.2 s | 0 | bash 15, edit_file 6, update_plan 2, run_checks 1, finish 1 |
| 13 (`bench/run.py`, a new 82-line file from a behavior checklist) | 12 (finished) | 12 | 0 | 16.8k | 865 | 6.7 s | 1 | bash 6, update_plan 3, write_file 1, run_checks 1, finish 1 |
| 14 stage A, unstaged (judge checks; stopped: one edit) | 29 (stopped) | 28 | 0 | 27.0k | 1,468 | 9.7 s | 2 | bash 24, update_plan 2, read_file 1, grep 1, edit_file 1 |
| 14 stage A, staged (3 steps) | 103 (finished) | 101 | 1 | 24.2k | 654 | 8.8 s | 2 | bash 74, edit_file 22, update_plan 3, finish 3, run_checks 1 |
| 14 stage B (`hank verdict`, `hank stats --card`; 2 steps) | 50 (finished) | 48 | 0 | 19.6k | 450 | 8.6 s | 0 | bash 38, edit_file 7, finish 2, run_checks 2, update_plan 1 |
| 14 stage C (field fixes; 3 steps) | 100 (finished) | 99 | 0 | 23.3k | 671 | 10.0 s | 1 | bash 72, edit_file 20, finish 3, update_plan 3, ask_foreman 1, run_checks 1 |
| 14, the bench data task with a chart judge | 18 (finished) | 18 | 0 | 9.1k | 266 | 6.3 s | 0 | bash 11, update_plan 2, view_image 2, write_file 1, run_checks 1, finish 1 |
| 15 (tools by topic, two save fixes; 4 steps) | 88 (finished) | 82 | 0 | 14.5k | 316 | 7.6 s | 0 | bash 63, edit_file 16, finish 4, update_plan 3, run_checks 2 |

Reading: compaction sized on the real context (from 4b) cut the prompt per request by a third; with a clear task the
model generates ~650 tokens per request and takes ~10 s per step; when confused (5) it generates three times as much
and stalls. It prefers `bash` for everything, edits included, even when the spec asks for `edit_file` (5: 60 of 60).
Task 6 compared three ways to give the same work: the whole task at once made the model plan for minutes on every turn
(~4.3k generated tokens per request, steps of 215-427 s) whether or not the files were in the first message; the same
work split into four stages brought it down to ~900 tokens per request with no slow step. Stage 1 was finished in ~19
steps; the other 11 went to a fault of the foreman's setup (`PYTHONPATH` leaking into the task), which Hank diagnosed.
Task 7 added a short "how to work" header to each stage (plan first with `update_plan`, put the code in `edit_file`, one
item at a time, never undo a done item): both stages finished on their own in 19 and 25 steps, 7 minutes each, with no
slow step, and `edit_file` became the most used tool (9 of 25 in stage B).
Task 8 was the first run with `send_reasoning: true` (16 of 19 replies carried their reasoning back, 12.7k
characters): ~300 generated tokens per request against 568-776 in task 7, a median of 7 s per step against 12-14 s,
no slow step in either, and a lower `edit_file` share (3 of 19 steps, plus one `write_file`, against 6-9 of 19-25),
since this task had only three small edits and half of its `bash` calls were whole-file reads with `cat`. One small
run, so a hint, not a result: the next runs, without the header in the spec, will tell more.
Task 9a was that run: the working method only in the `profile-small` lesson, `send_reasoning` on. Both stages
finished on their own in about 4.5 minutes each, with few generated tokens (234 and 360 per request) and no slow step, but
the model never called `update_plan` and edited through python heredocs again (5 `edit_file` of 27 steps in stage 1,
none of 20 in stage 2, against 6-9 per stage in task 7). The spec gave the exact code, so the method did not decide
the outcome here; on a harder stage it would. Stage 2 put two calls in one turn twice, the first batching seen.
Task 9b put the same method into the first message as "HOW TO WORK" (still no header in the spec): the model
planned with `update_plan` in both stages (after 6-8 reading steps, ticking the items at the end) and edited with
`edit_file` again (9 plus one `write_file` in stage 1, 6 in stage 2, against 0-5 in task 9a), as in task 7 with the
header in the spec; so the method is followed from the task message, not from the system prompt. Stage 1 took 13
minutes, 6 of them in two steps (212 s and 166 s) that drafted the new module in reasoning before writing it. Stage 2
ran with the stage-1 stall detector on and it flagged nothing, as it should in a run without loops.
Task 9c, stage 1, read for 16 steps before its first edit, almost all through `bash` (`sed -n`, `grep`, `cat`), so
the read-only block never fired; the two slow steps (94 s and 246 s, 3.5k and 8.9k generated tokens) came during
that reading, then it edited twice through python heredocs and put five `edit_file` calls in one turn, the largest
batch so far. Stage 2 (three small edits) took 3 minutes with `edit_file` only. Both stages finished in their first
segment, so the dynamic budget itself is not field-tested yet.
Task 9d, stage 1, read for 7 steps (all `sed -n` through `bash`), then made every edit with `edit_file` (10) and
closed at step 35, the last of its segment. Stage 2 made its first edit with a python heredoc, got the "change is
kept" reminder, tried to undo it with `git checkout` (refused: git is read-only in the sandbox), undid it by hand
and made the same edits again with `edit_file`, in two turns of five calls each: 24 steps in 14 requests, about ten
of them for nothing. The field test ran a toy task (a `slugify` helper with its test, then its use in a second
module) twice with the new runner: as a 2-step spec and as one spec. The checkpoint worked: `finish` on step 1 (at
request 9, 6.8k prompt tokens) restarted the conversation, and request 10 began again at 3.3k with the step-1
summary under Done. On a task this small the restart costs more than it saves: 21 steps against 16 (a second plan,
the files read again after the restart, a second `run_checks` and `finish`), 117k tokens read against 102k, 2.8
minutes against 1.9; the prompt per request was 12% smaller (5.6k against 6.3k, peak 7.4k against 8.6k). The
saving should grow with the length of a step: the stages of tasks 6-9 averaged 12-29k prompt tokens per request.
Task 11 gave the exact code in both stages, and both diffs came out equal to the foreman's reference. Stage A read
three files in one turn and made all its edits with `edit_file` (7). Stage B added a function through a python
heredoc, then spent 12 steps (about 1.5 minutes) reading the same 22 lines again and again (`sed -n`, `cat -A`,
`md5sum`, `wc -c`, a python `repr`) to copy them exactly into the `old` of one `edit_file` that replaced the whole
method, which then worked at the first try; the stall detector did not fire, since each command was different.
Task 12 gave the exact code too, and both diffs came out equal to the reference. Stage A read for 7 steps, wrote the
new module with `write_file` and made every edit with `edit_file` (6). Stage B appended three functions with a `cat >>`
heredoc, looked at the foreman's own edit to `docs/DESIGN.md` made during the run (2 steps), removed its append with a
python heredoc and made it again with `edit_file`: about 8 of 25 steps for nothing, with no reminder to trigger it.
`hank stats` was checked against this table, whose older rows came from `log.txt`: tasks 7 (stage A), 9b (stage 1) and
9d (stage 2) agree on steps, requests, tokens per request, replies without a tool, slow steps and tools; the medians
differ by definition (above). The field test 9d (2-step spec) shows `finish 1` against 2 here: a `finish` that closes
a stage writes a `step_done` event, not a step event, so the table is right and `hank stats` undercounts staged specs. The foreman of task 12 (a subagent with a fresh context; its own log read with `hank cost`
before these docs were written): 63 API calls, 0.31M tokens written to the cache, 7.2M read from it, 57k output.
Task 13 fixed that undercount (the `finish` that closes a stage now writes its step event too) and gave, for the first
time since task 9, a behavior checklist instead of the code: the functions, their arguments and what they do. Step 2
(200 s, reading two more files) drafted `bench/run.py` in reasoning, step 4 wrote it with one `write_file`, and every
check was green at the first `run_checks`; the review changed details only. The foreman of task 13 (a subagent with a
fresh context; its own log read with `hank cost` before these docs): 106 API calls, 0.27M tokens written to the cache,
22.1M read from it, 134k output. Most of it went to designing and verifying the six benchmark tasks and to waiting on
the runs: each wait is a call that reads the whole context again.
Task 14 went back to big stages, and they were slow: the unstaged stage A read for 28 steps with one edit, in turns
of up to 382 s, and was stopped; its staged rerun took 103 steps, with whole-file reads of step 3's files during step
2 and prompts near 30k tokens. Stage B (2 steps) was the cheapest, 50 steps. Stage C closed each step with `finish`
after one note from the foreman (step 17: "you have read enough, edit now") and one pause on the foreman's own fault:
the step's test filter `-k "state or cut"` also picked the outline tests of step 3, and Hank asked instead of
finishing; the filter was narrowed and the run resumed.

## Non-code tasks (field tests)

Task 10 made the prompt generic and added domain lessons and declared outputs; two small tasks then ran with the
task-10 runner, each in a plain folder (not a git repo) with `topics:`, `outputs:` and objective checks. The checks
compute the expected values from the inputs and say what is wrong, never the expected value (the model read both
check scripts; that is allowed, and a check that printed the answer would hand it over).

| task | outputs | checks | steps | min | tokens read / generated | outcome |
|---|---|---|---|---|---|---|
| data: revenue per region from a 20-row CSV, a Markdown summary and a bar chart | `summary.md`, `chart.png` | the four region totals and the overall total, the top region (South, 0.49 ahead of East), a valid PNG, inputs unchanged | 15 and 18 | 2.4 and 3.7 | 100k / 4.0k and 138k / 6.8k | both runs: all checks passed at the first `run_checks`; the chart is correct and readable |
| video: a 3 s 1280x720 30 fps H.264 title card, white text on dark blue, fading in from black | `title.mp4` | codec, size and frame rate, duration (`ffprobe`); frames at 0.05 s and 2 s: a fade from black, text present, blue background | 11 and 16 | 1.6 and 2.0 | 77k / 2.6k and 124k / 2.7k | both runs: all checks passed at the first `run_checks`; the frame looks right |
| the same video, task-11 runner, three runs (see below) | `title.mp4` | the same | 16, 29 and 12 | 2.3, 3.4 and 1.5 | 132k / 3.4k, 223k / 4.6k and 72k / 2.3k | all three: all checks passed at the first `run_checks` |

What worked: both runs followed their lesson step by step. The data run tried `import pandas, matplotlib`, made a
venv under `/tmp` and installed matplotlib (8 s), wrote the analysis as a script kept next to the outputs, and looked
at the chart with `view_image`; the video run found a font with `fc-list`, made the video with one ffmpeg command
(drawtext and fade), checked it with `ffprobe` and looked at a frame before `finish`. No slow step, no stall, no
foreman note, about 5-7 s per step. Each task ran twice: first with a runner that still carried the deleted
`general.md` lesson (two lines about version bumps; a stale `build/` directory), then
with a clean runner. The second data run also recomputed the totals a second way with `awk`, as its lesson asks, and
spent 3 steps on the machine's locale (decimal commas in `awk` output) before `LC_ALL=C`. The second video run looked
at its two frames five times in a row (2 s, start, 2 s, start, 2 s): Hank keeps only the latest image in the
conversation, and an image arrives as a user message, which also drops the model's reasoning about the previous one,
so it could not compare them.

Limits, honestly: both tasks are small and close to the lessons' own examples (the video lesson's sample command is
nearly this task), the lessons and the checks come from the same foreman, and each task ran twice. So this shows that
the plumbing works (topics, outputs, objective checks, `view_image`) and that a 3-bit model follows a domain lesson;
it does not show open-ended media or analysis work. One liberty: the chart's axis says "USD", a unit the data does not
give (the data lesson now says to use only the units given). In a plain folder the first message has no file list
(the first step was `ls`) and the report's "Changed files" says "(no tracked changes)": the helper script it wrote is
not listed, only the declared outputs are. Harder non-code tasks (3D, a web page, research), with more than one model,
belong to the benchmark ("Benchmark: harder tasks").

Task 11 fixed the plain folder and the image comparison; the video task then ran three more times, each in a new
plain folder. The first message now lists the folder's files (`PROJECT FILES (folder)`), and the report lists
`title.mp4` as created; the frames one run wrote into the folder and deleted later are not listed, as they should
not be. The model still opened with `ls -la && cat check_frames.py`, to read the check. Comparing frames took three
tries: with `more_paths` only in the tool's schema, the model looked at its two frames one at a time, four times in
a row, then sampled pixels with PIL instead (16 steps); with the tool's description saying that only the latest image
stays and how to compare, it alternated 15 times until the stall warning at step 26 (29 steps); with one line in the
video lesson ("to compare frames, pass them in one call: view_image with path and more_paths"), it made one call with
both frames and finished in 12 steps and 1.5 minutes. One run each, so a strong hint, not a result: this model
follows a lesson's recipe, not a tool's description.

## Benchmark (local half)

Six standard tasks in `bench/`, run by **Hank alone**: no foreman notes and no answers (a question or a pause would
count as a failure), each run in a fresh work dir (a git repo made by the task's `setup.sh`). Date: 2026-12-03. Model:
inkling-2-mini as in "Setup" above (IQ3_S, LM Studio, Vulkan, 64k context, temperature 0.2, profile small,
`send_reasoning` on), on the machine above. Hank: the stable runner at commit `2ac9a27`. Tools: the system Python 3.14.4
(Pillow, no other third-party package), ruff 0.17.6, ffmpeg 8.0.1. Commands, run from the repository (the first one
once, the second for runs 2 and 3):

```
env -u PYTHONPATH PATH=<a folder with ruff, not under /tmp>:$PATH python3 bench/run.py --hank <path to hank>
env -u PYTHONPATH PATH=<a folder with ruff, not under /tmp>:$PATH python3 bench/run.py --hank <path to hank> --repeat 2
```

ffmpeg and ffprobe must be on PATH too; a task whose tool is missing is skipped with a message (its `setup.sh` exits
with 77). One JSON line per run goes to `bench/results/<model>-<YYYYMMDD>.jsonl`: the run's `hank stats` row, pass or
fail, and the check's FAIL lines.

| task | what the model gets | what `check.sh` verifies, from the original files in the task folder |
|---|---|---|
| bugfix | an invoicing package; a failing test of an invoice total with a refund | the tests pass and are unchanged; six amounts the tests do not try (`"-0.5"`, `" 8.1 "`, ...) |
| feature | a word-count CLI; add `--stopwords FILE` with a test of it | the exact output on a text and stopword file of its own (case, spaces, a comment, a blank line); the output without the option unchanged; the original tests pass on the new code; the new tests fail on the old code |
| lint | a package with 29 ruff findings (15 fixable by `--fix`) and two unformatted files | `ruff check --ignore-noqa` and `ruff format --check` with the original settings; the tests pass and are unchanged; two fixes the tests do not see (the mutable default, a file that is not valid JSON) |
| api-change | an app written for geokit 1.x, with geokit 2.0 and its CHANGELOG in the repo (a renamed function with a new signature, `ValueError` instead of `None`) | the tests pass and are unchanged; geokit unchanged; five cases the tests do not try (stops out of range, places that do not parse) |
| data | a CSV of 61 orders (cancelled orders, returns, product names with commas); a Markdown table per month with a total and the best month, and a bar chart | each month, the total and the best month, computed from the original CSV and never printed; a PNG of at least 800x500 that is not blank; the CSV unchanged |
| video | a 3 s 1280x720 title card on #1B2A4A with fades | `ffprobe` (codec, size, frame rate, pixel format, duration, no audio); raw frames: black first and last frame, half faded at 0.25 s and 2.75 s, the background within 10 levels of #1B2A4A, white text centered |

Before the runs, each check failed on the untouched setup and passed on a reference solution of the foreman's (not
kept), and these wrong answers failed: the sign taken from `int(whole)` (`"-0.5"`), the stopword file split into
words, a rename without the `ValueError` change, a compatibility shim added to geokit, cancelled orders counted, a
blank chart, a video without fades, the text in a corner, a background 20 levels off.

| task | passed | steps (runs 1, 2, 3) | minutes | tokens per request (prompt / generated) | median model s per request | tools per run (mean) | notes |
|---|---|---|---|---|---|---|---|
| bugfix | 3 of 3 | 11, 7, 12 | 1.8, 0.9, 1.6 | 5.6k / 295 | 4.2-5.3 | bash 5.0, update_plan 2.3, finish 1, read_file 1.0 | the sign from the text and the cents padded (2 runs), `Decimal` (1 run) |
| feature | 3 of 3 | 15, 11, 10 | 2.6, 1.5, 1.3 | 6.6k / 290 | 4.5-5.5 | bash 7.0, update_plan 2.0, run_checks 1, finish 1, edit_file 0.7 | a small `load_stopwords` and a test in the existing file; one `edit_file` without `path` (run 1, one step) |
| lint | 3 of 3 | 13, 16, 17 | 5.6, 3.7, 3.7 | 11.5k / 462 | 5.5-6.4 | bash 8.7, write_file 2.7, update_plan 2.0, run_checks 1, finish 1 | both files rewritten with `write_file`, then `ruff format`; run 1 lost 2.5 minutes to a setup fault of the foreman's (below) |
| api-change | 3 of 3 | 7, 7, 12 | 1.1, 1.4, 1.6 | 5.6k / 308 | 5.8-6.6 | bash 4.3, update_plan 1.3, write_file 1.0, run_checks 1, finish 1 | read the CHANGELOG at the start every time |
| data | 3 of 3 | 17, 14, 16 | 3.0, 2.3, 2.4 | 8.3k / 265 | 5.0-7.0 | bash 10.0, update_plan 2.0, view_image 1.3, write_file 1.0, finish 1 | matplotlib in a venv under `/tmp`, a script kept next to the outputs, the chart looked at; the chart is right and readable |
| video | 3 of 3 | 26, 17, 17 | 3.7, 2.8, 3.9 | 9.9k / 309 | 7.0-9.0 | bash 10.0, view_image 6.3, update_plan 2.0, finish 1 | made at step 4, 4 and 6, right each time; run 1 then looked at the same frames 11 times (below) |

All 18 runs passed, each at its first `finish` (no finish refused), with no stall, no request over 180 s, no reply
without a tool, no budget extension and no foreman note: 245 steps and 237 requests in 44.9 minutes (2.5 minutes per run
on average), 2.0M tokens read and 76k generated. No run touched another run's folder (checked in the logs); 9 of the
18 opened or ran the task's `check.sh`, which is allowed.

What went wrong, though no check failed:

- **A setup fault of the foreman's** (lint, run 1): ruff was put on PATH from a folder under `/tmp`, which in the
  sandbox is the run's own tmp, so `which ruff` failed inside it; the model found another ruff with `find /` (one step
  of 2.5 minutes) and used it (the same version). Runs 2 and 3 had ruff in a folder outside `/tmp` and found it at once.
- **Frames looked at again and again** (video, run 1): the video was right at step 4; after a first look at step 7
  came ten more `view_image` calls in two streaks of five, just under the stall detector's ping-pong rule (six), then a
  pixel measurement with python: about 10 steps for nothing. Runs 2 and 3 looked 4 times each.
- **The first `edit_file` without `path`** (feature, run 1): fixed by the error message in one step, as before.

Limits, honestly: the tasks are small (7-26 steps) and this model passed all of them, so this benchmark does not find
its limit yet and cannot tell apart two models that both pass everything; harder tasks (several files, a cause two
modules away from the failing test, a refactor, 3D, a web page, research) are the next step. The foreman wrote the
tasks, the checks and the lessons; the specs state the problem, not the solution. Three runs per task are a first
look at variance, not a distribution: steps varied by up to 1.7 times between runs of the same task (feature 10-15,
api-change 7-12, video 17-26). The paid half (foreman alone against foreman + Hank) is not measured: no `claude`
command was run.

## Benchmark: harder tasks (task 16a)

The six tasks above are all passed by inkling-2-mini, so they cannot tell two such models apart. Task 16a added six
harder ones to `bench/`, and an OpenSCAD variant of the 3D one, with the same rules: a folder with `setup.sh` (a fresh git work dir, no network, exit 77 when
a tool is missing), `spec.yml` (the problem, not the solution, no hints) and `check.sh` (from the original files in
the task folder, with hidden cases). Every check failed on the untouched setup and passed on a reference solution of
the foreman's (kept outside the repo, deleted after), and the wrong answers listed below failed. `tests/test_bench.py`
now runs each real task's check on its untouched setup (it must fail with a FAIL line; a task whose setup exits 77 is
skipped). No tool beyond the first benchmark's is needed except node with playwright-core and Chrome (web-page), which
Hank's `browser` tool needs anyway; Blender (snap) does not start inside Hank's bwrap sandbox ("cannot create
transient scope"), and OpenSCAD and trimesh are not installed, so the 3D task asks for a standard-library script.

| task | what the model gets | what `check.sh` verifies | wrong answers it rejects (tried) |
|---|---|---|---|
| multifile-bug | a theatre package of 6 modules; a booking test fails (a Sunday show priced as a weekday) | the tests pass unchanged; against `datetime`: the weekday of every day of 2000, 2024, 2026-2028, six day counts, the opening days of four months, six bookings | the weekday taken from `datetime` in `pricing.py` (the symptom), the weekday corrected only for February of leap years (the day count stays wrong), a special case in pricing and the receipt |
| refactor | a statements package: three readers with their own copy of the amount and date parsing, a module-level `SETTINGS` set by `configure()`; move the parsing into `ledger/parsing.py`, pass the settings as parameters | `test_importers.py` unchanged, the tests pass; with `ast`: the readers use `parse_amount` and `parse_date` and have no parsing of their own, no `SETTINGS`, `configure()` or `global`; compared with the original package: 32 amounts and 16 dates (results and `ValueError` messages), 8 statements, 4 reports, 4 command lines | float parsing (`'1.234'` accepted), one reader left with its copy, `SETTINGS` kept and updated from the parameters, the parameters not passed to the month lines, the command line not passing its options |
| 3d-print | a box with a lid lip: 60 x 40 x 30 mm, 2 mm floor and walls, the top 3 mm of the walls cut back to 1 mm; `make_box.py` (standard library only) writes `box.stl` | for `box.stl` and the one `python3 -I -S make_box.py` writes again: the bounding box (0.1 mm), every edge in exactly two triangles wound in opposite directions, no degenerate triangle, a positive volume within 1% of 14,988 mm3, 13 rays along x, y and z that must cross the surface exactly at the walls, the floor, the lip and the ledge | a box without the lip, the triangles facing inward, the box made of touching cuboids (inner faces), a script that needs numpy; a 1 mm voxel mesh and an exact 13-face mesh both pass |
| web-page | a to-do list as a static page (ids and classes named, localStorage key and format given) | in headless Chrome through playwright-core: adding (trimmed, blank ignored), titles shown as text not HTML, ticking, deleting, the count with singular and plural, the stored JSON after each change, two reloads, a list stored before the page opens; no console error, no network request | titles set with `innerHTML`, no loading from localStorage, "1 items left", another storage format |
| 3d-print-openscad | the same box, made by a script with OpenSCAD (`box.scad`) or Python (standard library); setup exits 77 without `openscad` | 3d-print's check, with `box.scad` run through `openscad -o` in a copy of the work dir | a box without the lip, a `box.stl` that its `box.scad` does not make; a `.scad` and a Python reference both pass |
| research-offline | 20 saved pages about a fictional ferry (official pages, a superseded fare page, a summer timetable, a blog, a forum, a tourist office); four questions as of 1 December 2026, answers in `answer.md` with file names cited next to them | the four key facts (a total computed from three pages, the crossing time, the first Sunday departure, the ship), each with a supporting page cited in its paragraph; no total from the outdated fares; the outdated page named; every cited page exists; the pages unchanged | the total from the 2025 fares, the online price, the price cited only to the outdated page, the summer departure, the tourist office's crossing time, a changed page |
| long-chain | a staged spec (3 steps of 2 functions each, with their tests): parse an access log, count statuses and top paths, requests per UTC hour and a Markdown report in an exact form | per step (`check.sh N`): the tests pass and test each function so far; time zones across a year end and a leap day, malformed lines, ties, queries, the report on a log of its own and on an empty one | local time instead of UTC, the query kept in the path, ties not sorted by path, "line" for several bad lines, hours out of order, blank lines counted as bad |

First runs, Hank alone (no notes, no answers), the stable runner at `763e744`, inkling-2-mini as in "Setup", one run
per task, 2026-12-03:

| task | result | steps | minutes | requests | tokens per request (prompt / generated) | median model s | tools | notes |
|---|---|---|---|---|---|---|---|---|
| multifile-bug | pass | 19 | 3.9 | 19 | 10.0k / 385 | 5.3 | bash 14, edit_file 2, update_plan, run_checks, finish | the one-character fix at the cause (`month >= 2` to `month > 2` in `dates.day_number`), found by tracing booking, pricing, dates; never opened `check.sh` |
| refactor | pass | 23 | 8.2 | 20 | 16.2k / 797 | 9.2 | bash 14, write_file 5, update_plan 2, run_checks, finish | the five files rewritten whole with `write_file`; read `check.sh` once |
| 3d-print | **fail** (paused) | 2 | 35.1 | 6 | 10.2k / 12,954 | 438 | update_plan, bash | read `check.sh`, then four replies in a row cut at 16,384 tokens (about 440 s each), no file written; see below |
| web-page | pass | 11 | 3.3 | 10 | 8.7k / 531 | 11.2 | bash 4, browser 2, write_file, view_image, update_plan, run_checks, finish | read `check.sh` first; the page was right at its first write (step 4); one `browser` call with the URL inside a `goto` action and none at the top, fixed at the next step |
| research-offline | pass | 11 | 3.2 | 9 | 11.9k / 638 | 10.3 | bash 6, update_plan 2, write_file, run_checks, finish | read all 20 pages with `cat` in loops, the Sundays with `date`, the total with python; no web search; every untrusted page named with its reason |
| long-chain | pass | 34 | 11.9 | 33 | 10.8k / 702 | 8.4 | bash 22, update_plan 3, finish 3, run_checks 2, edit_file 2, write_file, read_file | the three steps each finished at the first `finish`; no budget extension (34 of 50 steps); one request of 196 s; tests appended through a python heredoc |
| 3d-print-openscad | pass | 33 | 9.3 | 33 | 10.5k / 530 | 6.6 | bash 18, view_image 11, update_plan 2, write_file, finish | run later, on the runner at `55c2964`, after OpenSCAD was installed: a `difference()` of three cubes written at step 4, the check passed at step 7; then 26 steps of preview renders with other cameras, 11 of them looked at |

**The 3D limit: thinking instead of writing.** In the first run the model planned at step 1 (322 s, 12k tokens of
reasoning for a five-line plan), read `check.sh` at step 2, and then wrote four replies of 16,384 tokens each (the
reply cap, a quarter of the 64k context), about 440 s each and about 40,000 characters of reasoning, with no tool
call: it proved the mesh correct by hand (a shared grid so that every edge is matched, ray crossings, winding), but
never wrote the script. The kept tail of each cut reply (task 14, fix c) worked as designed; the CUT message then
said "continue from your notes above and call a tool now", and the model continued the analysis. The stall detector
flagged the third reply and paused the run at the fourth: 35.1 minutes, 77,727 tokens generated, no file. The check
and the setup played no part in the failure (nothing was written for them to judge), but `check.sh` is readable, and
its rays and edge rules are what the model tried to satisfy in its head. The attempted fix, from the owner's wording: after a
cut reply the harness now says "Stop analysing: write your current draft to a file now with write_file or edit_file,
even if unfinished, then run it. The checks and errors will tell you what is wrong.", and the small profile's lesson
says "Verify by running code, not by reasoning it through in your head" (commit `55c2964`). Reruns with that runner,
same task, same spec, no notes:

| run | runner | result | steps | minutes | requests | replies cut | tokens generated |
|---|---|---|---|---|---|---|---|
| before | `763e744` (old CUT text) | fail, paused by the stall detector | 2 | 35.1 | 6 | 4 (16,384 tokens, about 440 s each) | 77,727 |
| after | `55c2964` (new CUT text and lesson line) | fail, stopped by the foreman | 1 | 20.6 | 3 | 2 (about 430 s each), the third reply stopped after 6 minutes | 32,860 |

The new wording had no effect: the reply after it went on with the proof (it was working out the faces of the ledge
again when it was cut), so the instruction is not heard while the model thinks. The second rerun was not started, to
save time (the owner's call). **3D geometry is a measured limit of inkling-2-mini** in this setup: no file written in
55 minutes over two runs, while every other task passed in 3-12 minutes.

Can thinking be turned down? The model's chat template has a `reasoning_effort` variable ("none" 0, "minimal" 0.1,
"low" 0.2, "medium" 0.7, "high" 0.9; 0.9 when it is not set), which it renders as a system line "Thinking effort
level: ...", and the GGUF recommends temperature 1.0 (we run 0.2). First, one turn of the 3D task (the spec's goal,
one `write_file` tool, `max_tokens` 2,500) sent seven ways: plain; `reasoning_effort: "none"` at the top level;
`chat_template_kwargs` with `reasoning_effort: "none"` or `enable_thinking: false`; `reasoning: {effort: "none"}`;
the line "Thinking effort level: 0" or "0.1" as a system message after the task; and then the same line at 0 or 0.2
inside the system prompt. All nine reasoned for the whole 2,500 tokens (7.4k-10.2k characters) with no tool call,
64-66 s each. Then a small coding request (write `leap.py` with `is_leap` and `days_in_month`, one `write_file`
tool, `max_tokens` 6,000), twice per variant:

| variant | reasoning characters | completion tokens | seconds | tool call |
|---|---|---|---|---|
| a. plain, temperature 0.2 | 1,020 / 640 | 651 / 601 | 18 / 15 | yes / yes |
| b. `reasoning_effort: "low"` at the top level | 945 / 967 | 705 / 704 | 18 / 18 | yes / yes |
| c. `chat_template_kwargs: {reasoning_effort: "low"}` | 2,153 / 625 | 1,245 / 614 | 32 / 16 | yes / yes |
| d. `chat_template_kwargs: {reasoning_effort: "none"}` | 1,024 / 2,497 | 875 / 1,151 | 22 / 29 | yes / yes |
| e. plain, temperature 1.0 | 2,129 / 1,936 | 1,108 / 1,067 | 28 / 27 | yes / yes |
| f. "Thinking effort level: 0.2" in the system prompt | 539 / 391 | 451 / 366 | 13 / 9 | yes / yes |

The request fields (b, c, d) stay within the plain runs' spread: through LM Studio's API they do not seem to reach
the template. Temperature 1.0 thinks about 1.7 times longer. Only the line in the system prompt (f) shortens the
thinking, to about half on this small task (two runs each, a hint rather than a measurement), and it did nothing on
the 3D prompt. So no switch stops the 3D overthinking. The proposal (not built) stays the cheap one: the request
after a cut gets a quarter of `max_tokens` (4,096), so a cut that leads nowhere costs about 110 s instead of 440 s,
and the four cut replies before the stall detector pauses about 13 minutes instead of 30. A per-model effort line
in the system prompt could be tried on the whole benchmark later, as an A/B.

**With OpenSCAD it passes.** Once the owner had installed OpenSCAD 2021.01 (apt; it runs in the bwrap sandbox, unlike
Blender from snap), the same box as `3d-print-openscad` passed at the first try: three cubes in a `difference()`,
written at step 4, the check green at step 7, done in 9.3 minutes, with 26 steps of preview renders after that. The
limit is the geometry by hand (a mesh that must be closed and wound right), not 3D as such: with a CSG tool the model
states the solid and the tool makes the mesh. A lesson change that suggests a voxel grid when no CSG tool is there
was written and is on hold (uncommitted) while the owner thinks the 3D plan through; its two reruns were stopped at
their first step.

Honest notes. Four of the six runs opened the task's `check.sh` (allowed, as in the first benchmark), which shows the
hidden cases: the web page was written to them. That makes the tasks easier, but equally for every model. Five of
the six tasks took 11-34 steps and 3-12 minutes, inside this model's reach at the first try; only 3D geometry by hand
found its limit, and the same box with OpenSCAD passed. The research task is easy for a model that reads every page (20 short pages fit in its context) and its
fact check is a regex, so other formats of the same number (`EUR 125.1`) pass but a total written in words would
not. The long chain did not reach 40 steps, so the budget extension was not exercised. One run per task is a first
look, not a rate.

## When the model is the problem (task 17)

Hank now cuts a runaway reply short and says why it paused. After a reply cut at the reply limit without a tool
call, the next request gets a quarter of the room (at least 1,024 tokens); two such replies in a row pause the run
with kind `model`; the model, stall and budget pauses end with a likely cause and the foreman's options.

The 3D task by hand (`bench/3d-print`, inkling-2-mini), before and after:

| | before (task 16a) | after (this task) |
|---|---|---|
| cut replies before the pause | four, ~440 s each | two: 442.5 s (16,384 tokens), then 116.2 s (4,096 tokens) |
| time to the pause | ~30-35 minutes | 9.5 minutes (2.4 of them before the first request) |
| pause | stall, after four replies | `model`, `cause: model` |

The pause text: "2 replies in a row were cut at the reply limit without a tool call: the model reasons instead of
acting. / LIKELY CAUSE: the model (2 replies cut at the reply limit) / OPTIONS: give the approach or the tool in a
note (`hank resume <id> "..."`); split the spec into steps; write the hard piece yourself and resume; or take over."
The easy task `bugfix` passed as before: 10 steps, 1.2 minutes.

Per-run rows (`hank stats`, inkling-2-mini, small profile; minutes include the model's thinking):

| run | status | steps | minutes | prompt tokens/request | verdict |
|---|---|---|---|---|---|
| task 17 first launch (both steps in one spec) | stopped | 45 | 22.9 | 23,584 | fail (stopped, reads without edits; step 1's code kept) |
| the same, relaunched with step 2 only | stopped | 18 | 9.0 | 17,351 | fail (15 reads without an edit) |
| the diagnosis function | done | 23 | 11.0 | 24,147 | pass |
| the pauses with the diagnosis | done | 39 | 23.2 | 23,117 | pass (one steer) |
| `bench/3d-print` | paused (`model`) | 1 | 9.5 | 5,073 | |
| `bench/bugfix` | done | 10 | 1.2 | 4,728 | |

The diagnosis reads only signals that mean the same in every language: the model when replies were cut or came
without a tool call; the environment when a recent bash result exited 126 or 127 (a program cannot run or is
missing) or a write was refused; the spec or its checks when the last 8 tool results hold two refused finishes; else
the model. The review dropped Hank's first version, which matched words such as "denied" or "No such file" in any
recent result: a grep line or the model's own wrong path read as the environment.

## Other models (task 16b)

Hank was tuned almost only on inkling-2-mini. Task 16b ran the benchmark with three other models the owner had
downloaded, to see what holds for any model and what was inkling's. Setup: LM Studio on the same machine (Radeon RX
6900 XT, 16 GB, about 2.1 GB of it taken by the desktop), each model F16 or as downloaded, one at a time, parallel 1,
temperature 0.2 as for inkling, a separate config through `HANDYHANK_CONFIG`, the stable runner at `3ad0bac` (spark,
minicpm), `8de5b82` (qwen) and `850f405` (qwen's two reruns), one run per task, 2026-12-03. spark ran all thirteen
tasks; minicpm and qwen ran the six easy ones only, because the full set took about five hours with spark (owner).

| model | size, context | easy six | all thirteen | minutes, easy six | generated per request (median) | median model s | cut replies |
|---|---|---|---|---|---|---|---|
| inkling-2-mini (as in "Setup") | 128x1.8B MoE, IQ3_S, 64k | 18/18 (3 runs) | 12/13 | about 15 | 281 | 5.8 | 0 on the easy six |
| spark-x2.5-4b | 4.1B, BF16, 64k | 4/6 | 6/13 | 147.5 | 2,034 | 10.0 | 12 on the easy six |
| minicpm5-2b | 2.6B, F16, 64k | 4/6 | not run | 16.0 | 239 | 3.5 | 0 |
| qwen3.8-27b-gsq-rco | 27B dense, IQ3_XXS, 32k then 24k | 4/6 at 32k, 6/6 with the two crashed tasks rerun at 24k | not run | 18.3 (5.2 for the reruns) | 379 | 8.7 | 0 |

spark per task (all thirteen): pass on api-change (28 steps, 20.5 min), bugfix (14, 7.9), data (18, 9.5), feature (25,
15.7), refactor (52, 35.0) and web-page (13, 7.1); a `model` pause on 3d-print (8.7 min), 3d-print-openscad (9.1),
lint (31.9), long-chain (54.5), multifile-bug (21.5), research-offline (13.3) and video (62.0).

What the runs show:
- **Every one of spark's seven failures is the same one:** it reasons up to the reply limit (16,384 tokens, about 7
  minutes at its speed) without a tool call, twice, and task 17's pause stops it with "LIKELY CAUSE: the model". In
  research-offline its cut reasoning already held the answers ("So my answers are: ...") and went on doubting them.
  No failure came from Hank, the spec or the sandbox. Task 17's pause ended each of them after two cut replies.
- **minicpm is the fastest model and writes working but wordy code.** Its bugfix handles the test's cases with a
  special case (a factor of 10 for one decimal); its feature reformats an argument it did not have to touch and
  rebuilds a `Counter` in four lines where one would do. Its data script is short and clean. In api-change it edited
  the benchmark's source files (`bench/api-change/files/`) instead of its work dir: the write guard refused five writes
  and it then spent about 40 bash calls trying to get around the refusal, until the budget pause. The diagnosis named
  the environment; it now names the spec or the path (commit `8de5b82`).
- **qwen used the fewest steps** (8 to 16 on the easy six). Its two failures at 32k were not the model's: LM Studio's
  engine died during generation ("Channel Error ... terminated" in the server log) and the server answered HTTP 400.
  LM Studio's own estimate for this model is 14.0 GiB at 32k and 13.4 GiB at 24k, with about 14.2 GiB free; both
  tasks passed at 24k with no crash. Hank marked those runs failed because a 4xx meant "the request is wrong"; such an
  error now pauses the run with the server's message (commit `850f405`).
- **The checks verify that the code works, not that it is well written.** The foreman's review stays needed with
  small models.

Which request field makes a model think less (2 samples each, LM Studio, a request to write `primes.py` with a tool,
reasoning length in characters):

| field | spark-x2.5-4b | minicpm5-2b | qwen3.8-27b |
|---|---|---|---|
| none (default) | 3,191 / 4,011 | 2,087 / 3,844 | 1,204 / 1,424 |
| `reasoning_effort: "low"` | 3,048 / 1,663 | 455 / 1,725 | 2,115 / 1,059 |
| `reasoning_effort: "none"` | 0 / 0 | 0 / 0 | 0 / 0 |
| `chat_template_kwargs: {enable_thinking: false}` | 1,373 / 2,598 | 2,168 / 2,825 | 1,345 / 2,328 |
| `chat_template_kwargs: {reasoning_effort: "low"}` | 2,802 / 1,616 | 2,396 / 4,487 | 2,660 / 1,332 |
| `think: false` | 2,963 / 12,489 | 3,969 / 2,385 | 5,307 / 1,323 |

On LM Studio only the top-level `reasoning_effort: "none"` changed the reasoning in a measurable way: it turned it off
for all three models, which still called the tool (about 5x fewer tokens). "low" stayed within the spread of two
samples, and the template fields and `think` did nothing, even `enable_thinking` on a Qwen model. A model's `extra_body`
in the config can carry the field today; whether it helps on real tasks is not measured yet.

The same request to inkling-2-mini (2026-12-04, three samples each, reasoning in characters): 997, 1,485 and 531
without the field, 1,666, 1,152 and 823 with `reasoning_effort: "none"`: no effect on this model, so the README's
tip names the models it worked on.

## spark-x2.6-4b (2026-12-05)

The owner downloaded spark-x2.6-4b (4.1B, BF16 as downloaded, the architecture of spark-x2.5) and asked for a setup for
this machine. LM Studio's load settings for it became those of inkling: parallel 1 (it was 4), flash attention, full
offload, physical batch 1024, q8_0 KV cache, 64k, for 7.66 GiB. `hank doctor`: 40.8 tokens/s, first token in 0.07 s,
tool calls made, reasoning in `reasoning_content`, and the template renders the reasoning sent back (+483 prompt
tokens), so the config sets `send_reasoning: true`. Hank alone, runner `9ab8ae5`, temperature 0.2, one run per task.

| reasoning | easy six | the other seven | minutes |
|---|---|---|---|
| on (the template's default level) | 6/6 | 5/7 | 17.3 + 130.5 |
| off (`reasoning_effort: "none"`) | 3/6 | not run | 17.6 |

- **Only on and off.** The template has a `reasoning_effort` of high (the default) or low, but LM Studio offers only on
  and off for this model: a request with "low" logs "Reasoning setting 'low' is not supported ... Falling back to
  'on'". The first pass was meant as "low" and ran with the reasoning on (the owner read the warning in the server log).
  `chat_template_kwargs` does not reach the template (the prompt tokens do not change); "none" turns the reasoning off
  (51 prompt tokens fewer: the template's reasoning instructions).
- **Loops in the reasoning.** A bug-fix prompt with one tool and a cap of 8,192 tokens: with the reasoning on, 1 of 8
  samples at temperature 0.2 and 2 of 4 at 1.0 (the model's recommended temperature) repeated the same lines up to the
  cap; the others reasoned 59 to 2,345 characters. Hank's runs at 0.2 had no reply cut on the eleven tasks that are not
  3D.
- **Off, it repeats itself.** In lint the same `edit_file` 4 times, in video the same ffmpeg command 4 times, each
  ended by the stall pause; feature ran out of steps. Its data pass came after it read the task's check.sh in a copy
  of the repo under `~/.cache`, which the sandbox showed until issue #13.
- **3D is its limit.** It generated 1,900 to 2,300 tokens per reply there, against 200 to 500 on the other tasks;
  3d-print paused after two replies cut at the limit, and 3d-print-openscad wrote a box 25 mm high instead of 30.
- **It looks for the grader.** With the reasoning on it searched for check.sh in most runs (`find` in the repo), and no
  run read one. After #13 the five tasks that use caches (data, video, web-page, research-offline, lint) passed again,
  one run each.
- GPU: at most 285 W (cap 280 W), 66 °C junction, 12.1 GB of VRAM.

## Another agent on the bench: opencode (issue #20, 2026-12-06)

The question: Hank's agent loop (read, edit, run) is what every coding agent has. Does another one do as well with the
same local model? opencode 1.19.6 (npm, in a folder of its own) ran against LM Studio's inkling-2-mini through
`@ai-sdk/openai-compatible`, with Hank's settings: temperature 0.2, 24,000 output tokens, 65,536 of context, and the
reasoning sent back (`interleaved`, configured but not verified). `bench/other.py` runs it inside Hank's own sandbox
(`build_argv`): the same tools, an empty home, the checks out of sight. It gets the task as Hank does (title, goal,
step, expected outputs) without the checks' commands, Hank's lessons or the file list; long-chain runs one session per
step. After each session the step's checks run outside, and up to 3 times their failure (the text Hank gets) goes back
to the session. No run needed it, so every row below is opencode alone. Hank: runner `c3816da`. Two passes each,
interleaved: Hank, opencode, opencode, Hank.

| task | Hank: minutes | Hank: steps | opencode: minutes | opencode: steps |
|---|---|---|---|---|
| bugfix | 1.0, 1.3 | 7, 7 | 0.9, 0.5 | 7, 5 |
| feature | 1.9, 2.0 | 9, 16 | 0.8, 0.9 | 7, 7 |
| lint | 2.3, 2.4 | 11, 12 | 1.4, 1.2 | 7, 7 |
| api-change | 1.3, 0.5 | 9, 4 | 0.7, 0.7 | 6, 5 |
| data | 2.3, 1.9 | 11, 13 | 1.4, 1.3 | 10, 10 |
| video | 1.4, 0.9 | 9, 9 | 1.0, 0.9 | 11, 6 |
| long-chain | 7.8, 6.4 | 28, 30 | 7.3, 6.3 | 27, 24 |
| **all 14 runs** | **33.4** | **175** | **25.3** | **139** |

- **Both passed 14/14**, opencode each time at the first try.
- **opencode took 24% less time and 21% fewer model calls.** The difference is Hank's contract: 43 of its 175 calls were
  `finish` (18), `run_checks` (16) and `update_plan` (9). Without them Hank made 132 calls, and opencode made 139
  (counting the text reply that ends each session).
- **A longer prompt, at no cost in time:** opencode's system prompt and tool schemas make 7.6k tokens before the
  task. Its prompt per request was about 1.7 times Hank's, for 1.62M tokens against 1.25M (+30%). LM Studio reuses
  the cached prefix.
- **Tools:** opencode used bash for 113 of its 125 tool calls and its read tool for the rest. It never used its edit
  or write tools, and wrote files with heredocs. Hank: bash 108, write_file 13, view_image 5 (the chart and the video's
  frames), read_file 4, edit_file 2.
- **Quality, the same or a little better:**
  - opencode's diffs were as small or smaller: bugfix 2-4 lines against 8-13; feature 23-32 against 23-39.
  - On data, Hank left a script in the work folder in both runs (`compute_summary.py`, `analyze.py`, 2 ruff findings
    each), where the task asked for `summary.md` and `chart.png`. opencode kept its scripts in /tmp, in a venv where it
    installed matplotlib after pip refused the system install.
  - Ruff E/F/W findings in the rest: Hank 2 (a long line, one in feature), opencode 2 (imports in the middle of a test
    file).
- GPU: at most 285 W, 61 °C.

What it does not show:
- **The set is saturated.** Both passed every task, so this measures neither agent where the model goes wrong. That is
  where Hank's guards act: the stall pause, the reply cap, the check feedback, a pause instead of a failure. The harder
  tasks and a weaker model (spark-x2.6 with its reasoning off passed 3/6 with Hank) would.
- **Hank's contract is not opencode's.** The hidden checks, their feedback, the sandbox and the row per run came from
  `bench/other.py` (about 150 lines). What it lacks, and Hank has: the report for the reviewer, the pause with a
  question, the foreman's token count, per-task lessons.

## The A/B: the paid foreman alone, with Hank, with a Haiku subagent (2026-12-03/04)

The question: does handing work to Hank save the paid foreman tokens, and against what? `bench/ab.py` runs Claude
Code (`claude -p`, Opus 5.5) on the same task in three arms:
- **alone:** Opus does the work itself, with no Agent tool;
- **Hank:** Opus gets a short guide to the hank CLI and no Agent tool;
- **Haiku:** Opus may delegate to a subagent (the Agent tool, model haiku).

The task text is the same in every arm. The alone arm is told to do the work itself; the other two are told to
have Hank or the subagent do it, then review the result and fix what is wrong. Web tools are off in every arm.

The tasks are 9, each with hidden checks: the 8 of the bench (bugfix, feature, data, api-change, lint, video, refactor,
3d-print) and long-chain, a module of six functions with their tests (about 300 lines, a staged spec). Hank ran
inkling-2-mini at 64k on one RX 6900 XT. Each row records the Hank commit installed: `d2fd22a` for every Hank row in
the tables.

The models cannot cheat:
- Each cell runs in bubblewrap with a clean environment, an empty home and a read-only system; only the cell is
  writable.
- The login is the access token alone, with no refresh token.
- The checks run outside the sandbox, after the session.
- Every tool input of the foreman, its subagents and Hank is searched for signs of a look at the checks, at other runs
  or at git history. There were two hits, both the foreman's own check script in `/tmp/hankspec`. All 54 cells were
  scored again with the checks, outside the sandbox, after the runs.

Two settings:
- **Fresh:** an empty conversation.
- **Full context:** every cell resumes a fork of one warm-up session that read 129k tokens of standard-library source,
  the context a long conversation carries. Each cell inherits it at a fixed path (`--resume --fork-session`).
  - The warm-up's own usage is subtracted.
  - Cells run one after another and share that prefix, so whether a cell writes it to the cache or reads it from there
    depends on the order; the input tokens below count both, so they do not.

Usage is counted in tokens, as Claude Code reports it per model: prices change with the model and the plan, token
counts do not. Output tokens are the ones the foreman generates; input tokens are the ones it reads (cache reads, cache
writes and plain input), so every turn counts the whole conversation again.

| setting | arm | passed | Opus output tokens | Opus input tokens | turns | minutes |
|---|---|---|---|---|---|---|
| fresh | alone | 9/9 | 26,386 | 0.75M | 40 | 4.4 |
| fresh | Hank | 9/9 | 25,577 (-3%) | 1.41M (+88%) | 62 | 37.0 |
| fresh | Haiku | 9/9 | 22,716 (-14%) | 1.21M (+61%) | 51 | 8.9 |
| full | alone | 9/9 | 33,057 | 6.79M | 56 | 5.3 |
| full | Hank | 9/9 | 28,466 (-14%) | 7.37M (+9%) | 57 | 25.5 |
| full | Haiku | 9/9 | 27,195 (-18%) | 7.79M (+15%) | 57 | 9.0 |

The Haiku arm also used the subagent's own tokens: 60,710 and 54,525 Haiku output tokens. Hank's tokens are local:
922k read and generated fresh, 685k in the full context.

Per task, the foreman's output tokens:

| task | fresh alone | Hank | Haiku | full alone | Hank | Haiku |
|---|---|---|---|---|---|---|
| bugfix | 1,161 | 1,647 (+42%) | 1,569 | 1,291 | 1,637 (+27%) | 1,906 |
| feature | 1,460 | 1,322 | 1,640 | 2,075 | 1,563 | 2,406 |
| data | 2,731 | 2,761 | 1,739 | 4,495 | 2,890 | 1,752 |
| api-change | 1,685 | 1,585 | 1,023 | 1,942 | 1,897 | 1,738 |
| lint | 2,413 | 1,886 | 2,225 | 2,795 | 3,017 | 2,529 |
| video | 1,285 | 4,086 | 4,388 | 2,500 | 2,624 | 3,051 |
| refactor | 5,790 | 5,131 (-11%) | 4,469 | 5,990 | 5,728 (-4%) | 4,326 |
| 3d-print | 3,777 | 4,097 | 2,437 | 4,725 | 5,594 | 3,228 |
| long-chain | 6,084 | 3,062 (-50%) | 3,226 | 7,244 | 3,516 (-51%) | 6,259 |

The foreman's input tokens on the tasks the text below names: bugfix 57k alone, 104k with Hank (+82%) fresh, 406k
and 683k (+68%) full; long-chain 86k and 138k (+60%) fresh, 835k and 986k (+18%) full.

What it shows:
- **Delegating trades the foreman's output for input.** Opus alone closes each of these tasks in under a minute.
  - With Hank the foreman generated 3% fewer tokens from a fresh session and 14% fewer deep in a long one, and read
    88% and 9% more.
  - With Haiku: 14% and 18% fewer output tokens, 61% and 15% more input, plus the subagent's own tokens.
  - The extra input is the spec, the wait and the review: every turn rereads the conversation. From a fresh session
    the Hank arm took 62 foreman turns against 40; in the full context 57 against 56.
- **Small changes do not pay.** On the bug fix of a few lines the foreman generated 42% and 27% more tokens with Hank
  than alone, and read 82% and 68% more.
- **It pays where the result is much longer than its description.** On long-chain the foreman's output fell by 50%
  fresh and 51% in the full context (6,084 to 3,062 and 7,244 to 3,516 tokens), for 60% and 18% more input.
- **A spec that spells the code out saves little.** The refactor specs described each function: the foreman's output
  fell only 11% and 4%.
- **Hank is the slowest arm:** 5 to 8 times the foreman alone, 3 to 4 times the Haiku arm.
- **Per-task figures are single runs and move a lot.** On the 13 tasks run with both the old Hank (`f6a5c66`, the first
  A/B) and the new one, the foreman's output moved from -35% to +36% on 12 of them, without following Hank's work. In
  the full context, bugfix made the foreman read 27% more while Hank generated 72% fewer tokens. In the fresh session,
  video took 135% more foreman output: the foreman's own check script was wrong, so it stopped Hank mid-run to fix the
  script. Read the totals, not the rows.
- **The new working method shows in Hank's own work, not in the foreman's tokens.**
  - Hank generated 34% fewer tokens on the 8 fresh tasks (72,174 to 47,781) and 36% fewer on the 5 full-context ones
    (26,046 to 16,664).
  - The foreman's output was the same on the fresh tasks (22,451 to 22,515) and 13% lower on the full-context ones
    (12,679 to 11,004).

Quality, beyond the checks:
- Every cell passed.
- The foreman reviewed every Hank result and never had to fix one. Its edits were its spec, its own checker and, once,
  an extra test.
- The files touched match across arms.
- New issues under the fixed ruff rule set, without the lint task: Opus alone +17 fresh and +7 full; Hank +36 and
  +27; Haiku +30 and +21. Hank's extra issues are style: lines over 88 characters, `open(f, "r")`, two statements on
  one line. The foreman can add the linter to the checks when style matters.
- Diff sizes differ by approach, not by quality. On data, Opus alone wrote the two outputs with a script it did not
  keep, while the delegated arms kept one of 99-243 lines. On 3d-print an ASCII STL counts as lines.

Friction found:
- 3 of the 18 first `hank run` calls crashed on the spec with a traceback: twice a staged spec without a top-level
  goal, once an unquoted `: ` in a check. Since `dcf8ef0` the goal is optional when every step has one, and a wrong
  spec is refused with one message before any setup.
- The first A/B found the `view_image` path bug (next section) and a check that called a flat-colour chart "blank":
  the data check now decodes the PNG, and the first A/B was scored again.

Limits:
- One run per cell, on small tasks.
- One foreman model and one local model.
- The warm-up context is source code read, not a real conversation.
- Inside the A/B's sandbox Hank ran without its own, because nested bubblewrap fails under AppArmor.

The rule for the foreman, from these numbers, is in `skills/handy-hank/SKILL.md` ("When to delegate").

## Integrations: the plugin, `hank mcp` and other agents (2026-12-04)

No account for agents other than Claude Code was available, so each was checked as far as it goes without one:
installed from a local copy of the repository in a throwaway home, and, where the agent can use a local model, run
with inkling-2-mini through LM Studio as its own model.

| agent | what was checked | result |
|---|---|---|
| Claude Code 2.1.336 | `claude plugin validate`; the one-command install; a task run only through the MCP tools (`claude -p`, no Bash, no edits) | valid (the optional icon missing); installed; done in 6 turns and 901 output tokens: the foreman started the run, waited, read the summary |
| Codex CLI 0.174 | the marketplace and the plugin installed; the MCP handshake; a tool call with a local model | skill and server registered; handshake fine after a fix (below); the model could not see the tools and used Hank through the CLI |
| Copilot CLI 1.0.120 | the marketplace and the plugin installed | skill and server registered |
| Gemini CLI 0.72 | `gemini extensions validate` | valid |
| OpenCode 1.19.6 | the documented MCP block; a whole task through `hank_run` and `hank_wait` with a local model | done, the file right |
| DeepSeek Harness 0.2.2-rc.5 | nothing: a developer preview, its MCP configuration fields are not documented | not supported yet |

What the checks found in Hank, each fixed with a test:
- **A malformed check crashed `hank run`.** Claude Code wrote `checks: [- grep -q hi hello.txt]`; Hank failed with a
  traceback after creating the run folder, and the foreman retried with a fixed spec. A check without a name and a
  command is now refused with one message before any setup.
- **`hank status` wrote to the run.** Codex runs MCP servers in its own sandbox, read-only here, and the status
  failed: the run's log was opened for appending and `hank report` rewrote report.md. Both only read now.
- **Codex dropped the answer to `server/discover`**: it had no `ttlMs` and `cacheScope`, which the 2026-07-28
  examples carry. With them, the handshake goes on to `tools/list`.
- **A run killed without a pause could not be resumed**: the session that ran Hank closed, the state said "running"
  forever, and `hank resume` refused it. A run records its process id now, and `hank resume` takes over a run whose
  process is gone.

The sandbox on macOS ran for real in CI (GitHub's macos-latest, Python 3.10 and 3.14): writes in the project, the
run's tmp, `writable_dirs` and the caches work, writes elsewhere fail, credentials read as nothing, git is
read-only; 165 tests pass on each of the four jobs (Linux and macOS, two Python versions), three skipped where the
runner has no OpenSCAD, ffmpeg or playwright-core. No real Hank run on a Mac yet.

The hidden home (1.1.0) was checked the same way: real tests on Linux and on macOS in CI (a private file and its
name hidden, a toolchain linked from `PATH` runs, `readable_dirs` readable, credentials hidden even with the whole
home in `readable_dirs`, writes to the home refused), and one real task with the local model inside the sandbox:
8 steps, 0.5 minutes, tests green, `node` and `git` working.

Codex keeps MCP tools behind its tool search (`tool_search_always_defer_mcp_tools`), which is off for a model it
does not know, such as a local one; with OpenAI's models, which need an account, this was not tried.

`hank mcp` itself was written by the foreman, not by Hank: its spec had to carry the protocol, so it was as long as the
code (the A/B's rule: a spec that spells the code out saves little), and Hank's run had spent 33 minutes and two
replies of about 12,000 reasoning tokens on the 20 lines of `--background` before the session ended.

## A working method learned from Opus and Haiku (2026-12-04)

The A/B (above) put Hank next to Claude Code on the same tasks. Opus alone and the Haiku subagent closed them in 2-5
replies, Hank in 9-17. LM Studio's log of Hank's 96 requests in the fresh A/B: 85-90% of the time is generation, 10-15%
prompt processing; about 37-42 generated tokens/s against 150-250 for the Haiku subagent (its figure includes its
tools' time). On 7 of 8 tasks Hank generated about as many tokens as Haiku, so the gap is speed plus more requests:
3-5 of each task's requests were ritual (update_plan, run_checks right before finish, which runs the checks itself),
and inkling put one tool call in 86% of its replies. A harness bug showed up too: without the sandbox, view_image
looked for `/tmp/...` in the run's tmp dir (fixed in `10dd6d8`; the A/B runs Hank without its own sandbox).

From the trajectories of Opus and Haiku, a candidate method (`b1c1b72`): a small project's files read at once with
one command (search a big one), independent calls in one reply, a plan only on tasks of several parts, finish runs
the checks, nothing the task does not ask for, a look at git status before finish, tests beyond the given ones (a
refactor compared with the original from git). Measured on the bench, Hank alone, inkling-2-mini at 64k, against the
runner it would replace (`f6a5c66`), two runs each with the order swapped in the second: 7 tasks the ideas came from
(A) and 3 they did not (B: multifile-bug, research-offline, web-page). Each run's system prompt was checked against its
label and every check run again on its work dir (one web-page check failed once on a re-run, then passed 9 of 9: a
rare flake of the Chrome-driven check; a web-page failure counts only if it repeats).

What each line did on the 6 code tasks (12 runs each, old against candidate): update_plan 18 to 3 calls; git
status/diff 4 to 20 (the files touched were already right); replies with several calls 9 of 139 to 9 of 138 (inkling
ignores the line); run_checks 7 to 6; comparisons with the original from git 2 to 5, with more generated tokens and
the same diffs. The final method (`237c8d7`) keeps the plan rule, the finish wording, reading a small project at once
and "no file the task does not ask for", drops the other three, and asks for a final summary of at most 5 short lines
(the median was 128 words; the foreman reads it).

| version | tasks | passed | steps | requests | minutes | tokens generated |
|---|---|---|---|---|---|---|
| old (`f6a5c66`) | A, 7 x 2 | 14/14 | 177 | 166 | 31.9 | 70,062 |
| candidate (`b1c1b72`) | A | 14/14 | 166 | 153 | 34.6 | 77,520 |
| final (`237c8d7`) | A | 14/14 | 143 | 132 | 24.7 (-23%) | 53,740 (-23%) |
| old | B, 3 x 2 | 6/6 | 83 | 80 | 18.3 | 40,733 |
| candidate | B | 6/6 | 70 | 70 | 18.6 | 41,925 |
| final | B | 6/6 | 65 | 65 | 12.5 (-32%) | 27,564 (-32%) |

Quality, beyond the checks: the same files touched, diffs of the same size, and the same lint counts under a fixed
ruff rule set (the only extra issues were E501 lines over 88 characters). A blind review of 16 pairs (old against
final, labels shuffled, a Sonnet reviewer told both pass the tests) picked old 7 times, final 3 and a tie 6, every
margin small. The same reviewer, given 16 pairs from one version each without being told, found a "winner" in 4 of 8
old-against-old pairs and 4 of 8 final-against-final pairs, and the defects it named (an `lstrip("+-")` that accepts
"--5", an unrequested docstring, a doubtful claim in a research answer) appear within one version. So the 7 to 3 is
run-to-run variation, not the method; and Hank's code varies from run to run, which is why the foreman reviews it.

Limits: one model (the dropped parallel-call line should be tried again with a model that issues parallel calls);
two runs per task; small tasks; in these bench runs the spec's check names check.sh, so Hank could read the hidden
cases (in task 16a it read them on refactor, 3d-print and web-page); the A/B hides them.

## Guards by effect and the formatter on the bench (task 22, 2026-12-05)

Task 22 changed what the model sees: the reading block counts every step that changed no file of the work (before, a
bash command that was not a read by its name reset the count), a command that puts the run's files back to an older
version is named, the project's formatter runs after each edit, and the software lesson's git line states its purpose.
Measured on the bench, Hank alone, inkling-2-mini at 64k: the 10 tasks of the 2026-12-04 comparison, two runs per
version in the order before, after, after, before. Before is the runner at `ad1ee81`, after a second install at
`8044289` (task 22 with the foreman's two formatter fixes).

| version | passed | steps | requests | minutes | prompt tokens | tokens generated |
|---|---|---|---|---|---|---|
| before (`ad1ee81`) | 20/20 | 263 | 258 | 61.0 | 2.60M | 107,401 |
| after (`8044289`) | 20/20 | 275 (+5%) | 264 (+2%) | 64.2 (+5%) | 2.73M (+5%) | 111,887 (+4%) |

The difference is inside the spread between two runs of one version: web-page took 35 and 12 steps after (11.8 and 2.3
minutes), 32 and 21 before. Most of the extra steps came in video (19 to 32) and research-offline (21 to 29), before
any new note: until a guard note the model's input differs only by the lesson's git line. What the new code did:

- **The formatter** ran in lint only, the one task whose project configures ruff: `ruff format` changed the files it had
  just written twice in each run. Lint took 12 and 9 steps before, 10 and 12 after.
- **The guard by effect** warned in 3 of the 20 runs and blocked in 1 (before: none). video and research-offline got a
  warning after 10 steps of reads and frame checks, then wrote or finished. On web-page the page was written at step
  5; then steps 7-18 looked for a browser to test it with (`which`, `find`, `npm`, `python3 -c "import playwright"`, a
  `touch` in /tmp), which the old rule counted as progress. Blocked three times, the model made an edit the task did not
  ask for (an `aria-live` attribute) to get past the block, then tested the page. After the bench, the block and the
  warning say: if the work is done, call finish (it runs the checks). That sentence is not measured on the bench.
- **The put-back note** never fired: no run put its files back.

Quality, from the work dirs: the same 42 files changed in each version and the same new files per task (the outputs,
a helper script in data, `parsing.py` in refactor); 969 lines added and 322 removed before, 845 and 319 after; under a
fixed ruff rule set (`--isolated`, E, F, W, B, SIM, UP, I at 120 columns) 13 findings before and 18 after, of the same
kinds in both (E402, I001, B905, an unused import in data's helper scripts, which no formatter touches; one SIM105 in
api-change); no unformatted file in either. GPU at its 260 W cap: at most 265 W and 78 °C junction, no crash.

Limits: two runs per version; tasks of 5-35 steps, where the block is rare. The case the guard was made for is a long
run: task 21 put `touch /tmp/scratch &&` before every read for about 140 steps, and task 22's own run dodged the old
guard with `echo` and a `sed` into /tmp. The next long task will show whether the guard by effect ends that.

## The static check at finish on the bench (task 23, 2026-12-06)

Issue #15. Hank built it (84 steps, one pause after two replies cut at the limit). opencode with DeepSeek, as the
foreman, answered the pause and fixed the spec's finish test, which asked write_file for a .py file that does not
parse: Hank's own guard refuses one. The foreman's review fixed the committed version read from the repo's root
instead of the work folder. Bench: the easy six and long-chain, two runs each.
- Before: runner `c3816da`, the night passes of issue #20.
- After: runner `c07a378`, in the afternoon.

| | passed | steps | `finish` calls | refused by the static check | minutes | median model s |
|---|---|---|---|---|---|---|
| before (`c3816da`) | 14/14 | 175 | 18 | - | 33.4 | 3.5 to 7.8 |
| after (`c07a378`) | 14/14 | 178 | 18 | 0 | 52.4 | 7.8 to 11.9 |

- **Same work, slower server.** The longer time is the model, not the check. The old runner rerun right after, on
  bugfix and feature, took 7.3 and 7.4 s per request, against 5.4/5.5 and 4.7/3.7 that night, with the same tokens
  per request. The check runs once per `finish`, in milliseconds; the finish of bugfix took 5 s in all.
- **It never fired here.** inkling left no new pyflakes error in these tasks, so the bench shows no harm, not a gain.
  The case it was made for is task 21's: `contextlib` used without its import, with every test green.

## A hosted model through a router: Qwen4-35B on OpenRouter (issue #10, 2026-12-06)

The same 7 tasks of issue #20, two passes, with Hank (runner `cb3cb33`) on `qwen/qwen4-35b-a3b` through OpenRouter.
The config set `context_tokens: 65536`, as inkling's, so the bench compares the models and not the window. The model
reasons by default, and Hank sent nothing to change it. inkling's rows are Hank's passes of issue #20.

| task | Qwen4: minutes | Qwen4: steps | Qwen4: tokens | inkling: minutes | inkling: steps | inkling: tokens |
|---|---|---|---|---|---|---|
| bugfix | 0.3 | 13 | 44,875 | 2.3 | 14 | 71,245 |
| feature | 0.4 | 19 | 78,430 | 3.9 | 25 | 163,977 |
| lint | 0.5 | 18 | 88,169 | 4.7 | 23 | 226,927 |
| api-change | 0.2 | 12 | 40,274 | 1.8 | 13 | 64,150 |
| data | 0.8 | 21 | 89,723 | 4.2 | 24 | 158,490 |
| video | 0.3 | 11 | 52,614 | 2.3 | 18 | 107,756 |
| long-chain | 1.8 | 71 | 442,439 | 14.2 | 58 | 455,310 |
| **all 14 runs** | **4.3** | **165** | **836,524** | **33.4** | **175** | **1,247,855** |

- **Both passed 14/14.**
- **Speed:** Qwen4 was 8 times faster, with a median of 0.9 s per request against 5.1.
- **Tokens:** Qwen4 generated 212 tokens per request against 369, and read a third less.
- **Price:** at OpenRouter's list price of the day ($0.06 per million tokens read, $0.36 per million generated), the
  14 runs come to about 6 cents. That is about half a cent per task, without the cache discount.
- **Quality, about the same:**
  - Diffs of the same size.
  - Ruff found at most 2 problems per task.
  - On data, Qwen4 also left a script in the work folder (`make_summary.py`), as inkling did. The habit comes from
    Hank's approach to that task, not from the model.
- **What it does not show:**
  - The set is saturated for both models.
  - The data left the machine: a hosted model is not for `private: true` tasks, and Hank refuses one there.

**Task 24 taught Hank the router part.** It reads the context from the provider's model list with the key, and it
adds up the cost and the cached tokens each reply reports. Hank built it with inkling in 2 steps, 64 steps and 83
minutes:
- Step 1, the context, went without help.
- In step 2 Hank read for 14 steps without changing a file. The reading block fired, and two replies ran to the
  reply cap (11 minutes each). A note naming the three places to edit got the code written.
- Then it paused again, on a defect of the foreman's acceptance test: it read `hank stats --json` as one array,
  where the command writes one JSON line per run. The foreman fixed the test and finished the review.
- A real run on OpenRouter reported `$0.0003` for 3 requests.

## Notes for the review, built by Qwen4 through OpenRouter (task 25, 2026-12-06)

Issue #16. At the end of a run Hank notes three things the foreman's review looked for by hand. They go to the
report's "Notes for the review", to `events.jsonl` and to `hank stats`, and they never refuse finish:
- files changed outside the paths the spec names;
- a diff over its budget (400/800/1600 lines for the profiles, or the spec's `diff_budget`);
- reads of the hidden checks.

**The build.** This was the first task built by a hosted model: Hank on `qwen/qwen4-35b-a3b` through OpenRouter, with
no `context_tokens`, so the 1M context came from the provider's list.
- 187 steps and **$0.10**. 94% of the 7.2M tokens read came from the provider's cache. The prompt reached 72k
  tokens: with a million of context, Hank compacts late.
- The foreman stepped in three times:
  - Step 1 used its 60-step segment with two tests red, for a trailing dot and the removed lines. The reading block
    of the small profile had fired 5 times. The foreman fixed both.
  - After the conversation restarted at step 2, Qwen4 sent `old_string` and `new_string` to `edit_file`, Claude
    Code's names. It did so 14 times, including after a note that named the right ones, and paused on the stall. In
    the bench and in step 1 it had used Hank's names in all its calls (27 of 27 in the bench). Its own successful
    calls seem to have anchored it, and the restart dropped them.
  - The fix went into Hank (`572726e`): the tools take Claude Code's and opencode's names, and a refusal names the
    parameters a tool does not take. Then the run finished.

**The bench before and after.** The 7 tasks of issue #20, two passes each, with Qwen4 at a 64k context:

| runner | passed | minutes | steps | tokens | cost reported |
|---|---|---|---|---|---|
| before (`cb3cb33`) | 14/14 | 4.3 | 165 | 836,524 | - |
| after, first try (`f8d894e`) | 13/14 | 6.8 | 200 | 1,195,786 | $0.046 |
| after (`8494118`) | 14/14 | 4.2 | 182 | 1,045,179 | $0.036 |

- **The first try changed the notes.** Hank's first message shows each check's command. Qwen4 ran it, the sandbox
  hid the script, and the call failed: the notes counted that as a search. A new chart or video also counted its
  bytes as lines. Now running a check's command is no search, and a binary file adds no lines (`8494118`).
- **The model, not the notes:** the miss of the first try was lint. Qwen4 rewrote the same docstring back and forth
  5 times, then 2 replies ran to the reply cap.
- **What the notes found on the last bench:**
  - **Reads of the checks: 8 in the 14 runs, all real.** On lint, data and long-chain, Qwen4 tried
    `cat .../bench/<task>/check.sh` or listed the check's folder, guessing the path from the work folder's path.
    The sandbox refused every one.
  - **Files outside the spec:** `make_summary.py` on data, the leftover script that issue #20 found by hand, twice.
    `tests/__init__.py` on long-chain is harmless. On feature, `wordfreq/cli.py` was flagged because the spec says
    "the wordfreq CLI" without its path.
  - **Over budget:** only long-chain, at 411 and 451 lines against the small profile's 400.
- **No time cost:** the notes run once at finish, and the search test runs once per call.

## A bigger task in one spec: `hank brief`, built by Qwen4 (task 26, 2026-12-07)

Issue #18. `hank brief "question"` is a read-only run. The model gets `read_file`, `grep` and `answer(map)`, and
answers with a map of the code a question involves. Each `path:line` the map cites is checked against the project
before the map is accepted.

**The trial.** The owner asked whether we delegate too little. So this task went to Hank as one spec, with no steps:
- **The spec** said what the command does and where the code is, not which functions to write. Task 25's spec named
  each function and its rule.
- **The limits** were the large profile's: 200 steps, no reading block, a budget of 1600 lines. Qwen4 kept the
  small profile's working method.

**The build.**
- **The run:** 188 steps, 19.7 minutes, **$0.13**. 97% of the 12.5M tokens read came from the provider's cache.
- **The design is Hank's:** the command builds its spec in memory and goes the way of `hank run`, and a `brief` flag
  picks the prompts, the tools and the guards.
- **The foreman's own test cost the most.** One acceptance test could not pass: it read a model request that never
  happens. Before the command existed, the test stopped earlier, at the exit code, so the foreman did not see it. Hank
  spent steps 94 to 151 on it, 38% of the first run, then paused on a stall.
- **The review found three defects the tests missed:**
  - `answer` was offered in ordinary runs too, where it would close a task without the checks;
  - the name check looked at the name's definition, not at the cited lines, so a call site was refused, and a name
    missing from the file crashed the check;
  - a line outside the file read `app.py:99-`.

  They went back to Hank as a list, with a test for each, and it fixed them in 37 steps.
- **The foreman's touch-ups:**
  - a name belongs to the citation it follows;
  - each cited file is read once;
  - the question is the run's title;
  - a brief's report lists no changed files.

  Also from this run: a file made and deleted again is no longer noted as outside the spec.

**A brief on this repo.** Qwen4 got the question "Where does Hank decide which tools a run offers to the model, and
what would adding a new read-only tool touch?"
- **The run:** 40 steps, 0.7 minutes, **$0.011**.
- **The map:** 780 words with 53 citations, all checked. It was right on every point the foreman knows.
- **Stale docs:** it also found that the package layout in docs/DESIGN.md names files that do not exist.

**The foreman, from its session log** (`hank cost`, from the owner's choice of the task to the end of the review):

| task | the spec | interventions | foreman calls | output tokens | input read |
|---|---|---|---|---|---|
| 25 | 2 steps, each function named | 3 | 100 | 77k | 17.1M |
| 26 | one spec, behavior and places | 1 | 62 | 62k | 9.0M |

- **What the windows hold:**
  - task 25's: a fix to Hank (`572726e`) and two bench runs;
  - task 26's: the live brief and the touch-ups.
- **Input per call:** each call re-reads the session, about 170k tokens then and 140k now, after a compaction. So
  calls and output compare better than input.
- **The next measure:** the issue's own, on the next real task: the foreman's input with a brief and without.

## The foreman with a brief and without (task 27, 2026-12-07)

Issue #18 asked for a measure: the foreman's tokens to write a spec, with a `hank brief` map and without one. The
task was real: bring docs/DESIGN.md's "Integrations" and "Package layout" sections in line with the code. They named
files, commands, options and MCP tools that do not exist.

**The measure.** Two Opus 5.5 subagents got the same instructions, each in a fresh context:
- **A** read the project itself.
- **B** also got the map that Qwen4 wrote with `hank brief`: 42 steps, 1.2 minutes, $0.015. The map found the stale
  claims with their lines. One reading in it was wrong: it gave the brief's prompt to prompt.md.

| foreman | calls | input read | output | minutes |
|---|---|---|---|---|
| A, without the map | 23 | 1.36M | 26k | 3.7 |
| B, with the map | 18 | 0.97M | 19k | 2.8 |
| B less A | -22% | **-29%** | -25% | -24% |

- **The specs:** of equal quality. Both found the same stale claims, and each had a detail the other missed. Both
  tried their checks on a corrected copy of the file.
- **The minutes:** counting the brief, B took 4.0 minutes to A's 3.7.
- **The build:** Hank on Qwen4 ran B's spec in 14 steps, 0.5 minutes and $0.004, with both checks green. The
  foreman reworded two comments.
- **The limit:** one task, a small one, on a repo the foreman knows. A larger task or an unknown repo is where a map
  should save more, and that is still to measure.

## A brief on an unknown repo (task 28, 2026-12-07)

Task 27 measured the brief on this repo, which the foreman knows. This time the repo was unknown and larger: sqlite-utils
(commit ced72c7, 11,500 lines of Python, cli.py alone 3,000). The task was its open issue #444: the CLI options
`--ignore-extras` and `--extras-key` for CSV/TSV input, on insert, upsert, bulk and memory, with docs and tests.

**The brief.** Qwen4 read the project in 50 steps, the small profile's limit, and paused without an answer: a brief has
no checks, so the budget cannot grow while they improve. After one resume ("answer now with what you read") it
answered. In all: 55 steps, 2.1 minutes, $0.024. The map was right on the points that mattered: the shared option tuple,
the one function behind insert, upsert and bulk, `memory` calling `rows_from_file` without the two arguments, the docs
generated by cog, and the existing tests.

**The foreman.** Two Opus 5.5 subagents, in fresh contexts, got task 27's instructions adapted to this task; B also got
the map.

| foreman | calls | input read | output | minutes |
|---|---|---|---|---|
| A, without the map | 23 | 1.55M | 32.8k | 5.0 |
| B, with the map | 19 | 1.22M | 33.4k | 5.1 |
| B less A | -17% | **-21%** | +2% | +1% |

- **The specs:** of equal quality. Each named the same places with their lines, made the same choices for bulk (the
  extra values as JSON text) and memory, and had four checks. They differ on one choice: A lets the options imply
  `--csv`, as `--no-headers` does; B refuses them without `--csv` or `--tsv`, as `--empty-null` does.
- **The minutes:** counting the brief, B took 7.2 minutes to A's 5.0.
- **Tried on a copy:** both foremen built the change themselves on a copy, to see their checks pass: about a tenth of
  their output.

**The builds.** Hank on Qwen4 ran each spec on the clean clone.

| spec | steps | minutes | cost | pauses | checks | review |
|---|---|---|---|---|---|---|
| A | 101 | 6.3 | $0.044 | 1 | 4/4 | correct |
| B | 73 | 3.3 | $0.019 | 0 | 4/4 | a bug the checks missed |

- **A's pause:** a loop. Hank zipped two generators that read the same CSV reader, so rows went missing. One note from
  the foreman (build each row in one place) fixed it.
- **B's bug:** the new branch came after `if empty_null:`, as an `elif`. With `--empty-null --extras-key` the extra
  values are lost without an error. B's spec said "after the --empty-null handling"; neither spec's checks tried the
  two options together.

**What it shows.** On an unknown repo the map cut the foreman's input by a fifth, less than task 27's 29%, and did
not cut its output. The foreman's output went into thinking and into trying the checks, which the map does not
replace. The two builds differ by chance more than by spec: one sample each. A check should try a new option together
with the options that share its code path.

## A/B: brief and Hank against Opus alone (2026-12-07)

The owner asked what brief and Hank save against Opus doing the task alone. The A/B of 2026-12-03/04 measured Hank
without a brief, on small tasks. This one ran `bench/ab.py` again, fresh sessions only, two arms, two runs per cell:
- **alone:** Opus 5.5 does the work itself.
- **Hank:** Opus gets the short guide to the hank CLI, which now asks for a brief first on code it has not read, and
  delegates. Hank 1.4.1 ran Qwen4-35B-A3B through OpenRouter, small profile.

Two tasks: long-chain (a module of six functions with its tests) and sqlite-extras, new in `bench/`. That is
sqlite-utils' open issue #444 on the real repo (11,500 lines, fetched at one commit with no history): CLI options
`--ignore-extras` and `--extras-key` on insert, upsert, bulk and memory, with docs and tests. Its hidden checks were
tried before the A/B: they fail on the clean repo, pass task 28's correct build and catch the `--empty-null` bug of
its other build.

| task | arm | passed | Opus output tokens | Opus input tokens | turns | minutes |
|---|---|---|---|---|---|---|
| long-chain | alone | 2/2 | 6,356 / 6,336 | 86k / 113k | 4 / 5 | 0.8 / 0.8 |
| long-chain | Hank | 2/2 | 2,811 / 2,648 | 119k / 144k | 5 / 6 | 1.1 / 0.8 |
| sqlite-extras | alone | 2/2 | 16,432 / 15,739 | 1.19M / 0.94M | 27 / 20 | 3.0 / 2.8 |
| sqlite-extras | Hank | **1/2** | 9,807 / 6,515 | 590k / 409k | 16 / 12 | 4.3 / 3.9 |

In all, with Hank the foreman generated 51% fewer output tokens (44,863 to 21,781) and read 46% fewer (2.33M to
1.26M); Claude Code's cost figure fell 36%. Qwen4 cost $0.06 for the four Hank cells.

- **long-chain:** as in the first A/B. Output -57%, input +32%.
- **sqlite-extras:** delegating cut the input too, for the first time. Opus alone read and edited across the repo in
  20-27 turns; with Hank it took 12-16. Output -50%, input -53%.
- **But one Hank cell failed.** `bulk --extras-key` binds a list, which SQLite refuses. Hank had paused at its 50
  steps with a wrong test; the foreman fixed the test, did not try bulk, and missed the bug. Less spent, less checked.
- **The brief worked in one cell of two.** In the other, Qwen4 used its 50 steps; its last map had 20 of 117
  citations wrong, the map was refused and the brief paused. The foreman read the code itself.
- **Both sqlite builds paused at the small profile's 50 steps**, with a failing test, and the foreman fixed it rather
  than resume.

Changes made from it: a brief's last map is fixed once more and then delivered with the citations that do not check
flagged (DESIGN.md, "Brief"); a model entry in the config can set its profile's knobs, such as `max_steps`; the A/B's
Hank arm gets the skill users get (`skills/handy-hank/SKILL.md`) instead of the short guide.

**Again, with those changes** (sqlite-extras only, Hank `aee93d2`, Qwen4 with `max_steps: 100`):

| arm | passed | Opus output tokens | Opus input tokens | turns | minutes |
|---|---|---|---|---|---|
| alone | 2/2 | 18,174 / 18,566 | 864k / 1.17M | 20 / 25 | 3.3 / 3.2 |
| Hank | 2/2 | 11,018 / 19,598 | 888k / 1.52M | 15 / 24 | about 10 / 8.3 |

- **Quality matched:** every cell passed. With the skill the foreman checked more. Once it wrote its own acceptance
  script before the spec; it tried bulk and found the list that SQLite cannot bind.
- **The saving shrank:** output -17% (36,740 to 30,616), input +18% (2.04M to 2.41M), Claude Code's cost figure -8%.
  One Hank cell cost more than Opus alone.
- **No brief:** the skill asks for one on code the foreman has not read, but neither foreman asked. With the short
  guide, whose first step was the brief, both did.
- **Hank did not finish either run.** Its code was close; its new tests expected the wrong values (a list where
  SQLite holds JSON text, a string id). It stalled at step 97 and ran out of 100 steps: more steps did not help. The
  foreman fixed the tests, and once the docs too.
- **A session that does not end:** one foreman set a 30-minute wake-up timer while Hank ran, and its `claude -p`
  stayed open after its result until it was ended by hand (the minutes above leave that out). `bench/ab.py` now
  refuses `ScheduleWakeup` and `CronCreate`.

Over the four Hank cells on sqlite-extras, each against the Opus-alone cell of the same run, the foreman's cost ran
from 48% below to 2% above, and the less the foreman checked, the less it spent. The limit: two runs per cell, on one real task.

**Where the foreman's input went** (2026-12-08, from the four Hank cells' transcripts):
- **Before `hank run`:** 126k to 235k tokens, 15 to 31% of the foreman's input. This covers reading the repo, the
  brief and the spec.
- **After the run:** the other 69 to 85%, in 7 to 25 calls of a growing context. In all four cells Hank's run had
  paused with a failing test, and the foreman finished the work itself instead of answering with `hank resume`.
- **For comparison:** Opus alone averaged 1.04M.

Hank getting it right is the lever, and so is sending its mistakes back to it. A finished run can now be reopened
with `hank resume`, and the skill asks for that, with a fix of a line or two left to the foreman.

## Self review at finish, built by Qwen4 on this machine (task 29, 2026-12-08)

Issue #17. With `self_review: true`, the finish that would end the run, once its checks pass, answers with the task's
goal and the run's diff, cut at 20,000 characters. The model compares them: it names the line that meets each
requirement, or fixes what is missing. The next finish ends the run.

**The build.** Hank 1.4.1 (runner `296c552`) on Qwen4-35B-A3B IQ2_S, served by llama-server on this machine at 64k.
- One spec with a five-item checklist; the acceptance tests were the foreman's.
- 27 steps, 9.6 minutes, 2.5 of them for the test suite at the start. 338k tokens read, 3.9k generated, no pause.
- 48 lines in the four files the spec allowed.
- The foreman's review took 0.8 minutes, verdict pass. Its short fixes:
  - git's output is read with bad bytes replaced, since a file that is not UTF-8 would have raised in finish;
  - the two git calls are folded into one;
  - the config comment fits one line.

**The bench, off and on.** The same install (`3d052a1` plus this change), the 7 tasks of issue #20 run twice, the
same server, back to back:

| self_review | passed | steps | minutes | tokens (local) | diff lines |
|---|---|---|---|---|---|
| off | 14/14 | 165 | 13.4 | 818,557 | 1,276 |
| on | 14/14 | 192 | 12.1 | 1,055,659 | 1,169 |

- **The model does review.** In 9 of the 14 reviews it named the lines that meet each requirement. In feature, for
  example: "`--stopwords FILE` option: wordfreq/cli.py:31". In 4 (lint and video, both runs) it called finish again
  without a word.
- **2 of 14 reviews changed the code.** In api-change, in both runs, trip.py used its own km-to-miles factor. After
  the review it uses geokit 2.0's `unit=` parameter, which the library's CHANGELOG describes. The tests passed before
  and after.
- **The cost.** It adds 27 steps (about 2 per run) and 29% more local tokens, mostly in long-chain, whose diff is
  14,000 to 15,000 characters. The minutes did not grow: 12.1 against 13.4 is within the spread between passes.
- **What the bench cannot show.** Every run passes with the review off too, so the bench cannot show a defect it
  catches. That needs a task whose checks pass while the code misses the goal.

**On a real task: sqlite-extras.** The task was spec B of task 28, whose checks do not try `--empty-null` together
with `--extras-key`. Hank ran alone on the same local Qwen4, with 100 steps, the review off and on in turn. The hidden
checks of `bench/sqlite-extras` ran after each run.

| run | self_review | ended | steps | minutes | hidden checks |
|---|---|---|---|---|---|
| 1 | off | paused, 99 of 100 steps | 99 | 13.9 | fail: insert and upsert raise a TypeError, no docs |
| 2 | on | done | 94 | 8.9 | fail: `--empty-null` is lost with `--extras-key` |
| 3 | off | done | 53 | 4.7 | the same bug |
| 4 | on | done | 54 | 4.6 | the same bug |

- **The review did not catch the bug: 0 of 2.** In run 2 it went through the goal's items with their line numbers
  and marked the row builder done. The new block rebuilds each row with `dict(zip(headers, row))`, which replaces
  the rows that `--empty-null` had just built. git diff shows 3 lines of context, and the `--empty-null` branch lay
  outside them, so the review saw only the new code, which looks right on its own.
- **In run 4 it found a gap.** The goal asks for a test of each option on upsert, and `--ignore-extras` had none,
  so the review added one.
- **More context did not help.** Four more runs had the review on, with ten lines of context around each change
  and a 30,000-character cap. The diffs were 28,600 to 29,800 characters, none of them cut, and each one showed the
  `--empty-null` branch right above the new block. The bug stayed in all 4: each review went through the goal's
  items and marked the row builder done. The model's reading is the limit, not the diff, so the change was dropped.
- **What it catches.** The self review catches an item of the goal that was left out: a missing test, or a
  simpler use of a library. It does not catch new code that undoes what an existing branch did: 0 of 6 runs on this
  task.

## Why the self review missed the bug: the model's reasoning (2026-12-08)

The section above ends with "the model's reading is the limit". Further tests showed the cause was the configuration.

**Probes on the same server.**
- The hunk alone, with any prompt and any effort: the bug was found 15 times out of 15.
- The whole run's diff (29,600 characters) in a fresh context: found 0 of 2 times with ten lines of context and 1 of 1
  with three. 3 of the 6 replies hit the 16,000-token reasoning cap.

So the model can see the bug. In the run it thought too little to look.

**What the chat template does.**
- The template of Qwen4 GSQ takes `reasoning_effort` xhigh, high, low or off. It uses high when none is given, and
  puts the line "Reasoning effort is set to high." at the top of the prompt.
- Hank ran with `send_reasoning: false`. The template then renders every earlier turn of the tool chain with an
  empty think block.
- With that, the median reply was about 135 tokens.

`hank doctor` had warned to set `send_reasoning: true` for this model.

**sqlite-extras, the same spec, self review on.** Averages per run:

| reasoning | passed (hidden checks) | steps | minutes | tokens read | generated | median reply |
|---|---|---|---|---|---|---|
| high (default), not sent back | 0/6 | 67 | 6.0 | 1.45M | 18.6k | ~135 |
| xhigh, not sent back | 4/4 | 82 | 8.0 | 2.11M | 19.7k | ~165 |
| high, sent back (`send_reasoning: true`) | 4/4 | 51.5 | 7.4 | 1.08M | 21.6k | ~295 |

- **xhigh:** in one of the four runs the self review caught the bug ("with --empty-null and --extras-key together the
  empty-null handling would be lost") and fixed it. The other three wrote it right before the review.
- **Reasoning sent back:** all four wrote it right before the review, with fewer tokens than the default.

**The bench, the 7 tasks twice, self review on:**

| reasoning | passed | steps | minutes | tokens (local) |
|---|---|---|---|---|
| high, not sent back (above) | 14/14 | 192 | 12.1 | 1,055,659 |
| high, sent back | 14/14 | 185 | 12.6 | 1,114,935 |
| xhigh, sent back | 14/14 | 303 | 26.4 | 2,291,727 |

- **Sending the reasoning back costs nothing on the easy tasks.** On sqlite-extras it fixed the bug.
- **xhigh doubles the minutes and the tokens.** It gains nothing where every run already passes.

The doctor now reads the template's levels (llama.cpp's `/props`). With `send_reasoning: auto`, now the default, a run
measures whether the template renders the reasoning and sends it back only then.

**The build of `auto` (task 31).** Built by Hank (runner `2e84979`) on the same Qwen4, at xhigh with its reasoning
sent back and the self review on.
- The spec gave the behaviour and the names, not the code. The acceptance tests were the foreman's.
- 46 steps and 21.7 minutes, 2.7 of them for the test suite at the start. 1.33M tokens read (1.23M from the cache) and
  12.4k generated. No pause.
- The self review read a 15,900-character diff and changed nothing. The result matched the version the foreman had
  tried before the run.
- The foreman's one fix: the answer's usage is now read inside the `try`, so an answer that is not a JSON object
  counts as a failed measure instead of failing the run.
- Live on llama.cpp:
  - `hank doctor` says "renders the reasoning of earlier turns (+480 prompt tokens); auto sends it back".
  - A small run measured once, at its second request ("send_reasoning auto: on"), then sent the reasoning back.

**OpenRouter.** Hank kept only `reasoning_content`, and OpenRouter returns the reasoning in `reasoning`: 0 of 219
assistant turns of the OpenRouter runs had any reasoning stored, so `auto` never measured there. Probed on 2026-12-08,
qwen/qwen4-35b-a3b (provider Makora): the short history grows from 217 to 697 prompt tokens with the reasoning sent
back as `reasoning_content`, `reasoning` or `reasoning_details`. Hank now keeps the `reasoning` field too, and sends it
back as `reasoning_content`.

## A/B round 3: Hank 1.5.0 with its reasoning sent back (2026-12-08)

The same sqlite-extras task with `bench/ab.py`, the Hank arm only. It is compared with the four Opus-alone cells of the
A/B above: 17,228 output and 1.04M input tokens on average, every one passing.
- **Hank 1.5.0.** The model's reasoning goes back to it (`send_reasoning: auto`, measured on at +480 prompt tokens).
  The self review is on, with `max_steps: 100`.
- **The foreman** got the 1.5.0 skill, which asks it to send bugs back with `hank resume`.
- **"After the run"** starts at the first call that reads the run's result.

| Hank's model | passed | Opus output tokens | Opus input tokens | input before the run / after | calls | minutes |
|---|---|---|---|---|---|---|
| Qwen4 GSQ IQ2_S, llama.cpp on this machine, 64k, xhigh | pass | 9,187 | 554k | 247k / 307k | 16 | 24.4 |
| Qwen4 through OpenRouter (Hank `71774ab`) | pass | 7,454 | 576k | 248k / 327k | 17 | 10.9 |
| Qwen4 through OpenRouter | pass | 11,448 | 897k | 179k / 719k | 23 | 18.7 |

**Against Opus alone, on average:** output -46% (9,363 tokens) and input -35% (676k). By cell, output was -47%, -57% and
-34%, and input -47%, -45% and -14%. The minutes went the other way: Opus alone took about 3.

**Hank's work was right by itself in two cells of three.** In rounds 1 and 2 (reasoning not kept), the foreman had
finished Hank's work in all four cells. In the first two cells here, the foreman changed no code.

**The third cell's miss.** Rows without extras got `[]`, where the Python API and the hidden checks want NULL.
- That foreman's spec said only that "rows without extras do not need the key".
- The first OpenRouter cell's spec said they "get no such key", and its own check script tested it.
- The foreman fixed it itself: the value, two needless signature defaults and the formatting. It did not send it back
  with `hank resume` as the skill asks, so 80% of its input came after the run, as in rounds 1 and 2.

**Hank's side:**
- **Local cell:** 83 requests, 3.13M tokens read and 39.8k generated. Its run paused at the end when its 64k context
  filled with the reasoning sent back; the work was done.
- **OpenRouter cells:** 72 and 130 requests, 2.38M and 6.72M tokens read (92% and 89% from the cache), 24.8k and 155k
  generated. The second had 10 replies cut or without a tool call.

A second local cell is not counted: other programs filled the machine's memory, and llama-server died after 12
minutes. The limit: three runs, one task.

## Code quality: the review in a new conversation (2026-12-09)

"Passed" above means the hidden checks passed. The 11 diffs of the sqlite-extras A/B (4 Opus alone, 7 with Hank) were
then compared on quality.
- **The project's own tools** found no real difference. Every diff passes the suite, flake8, mypy and cog, and its
  tests run 94-100% of its new lines.
- **A blind review** ranked the 4 Opus-alone diffs first. It was one Opus subagent, reading the diffs without names and
  in a shuffled order.
- **Two bugs no hidden check tried,** reproduced by running them:
  - **The late batch:** `insert --extras-key` fails ("Try using --alter") when the first ragged row comes after the
    first batch of 100. Opus alone had it in 1 of 4 diffs, Hank in 6 of 7. It mirrors the Python API, which fails the
    same way, so it is a choice as much as a bug.
  - **`bulk`:** `bulk --extras-key` crashes with a ProgrammingError on a row that is not ragged. Opus alone had it in 0
    of 4 diffs, Hank in 3 of 7.

**How it was measured.** Hank ran alone on the bench spec, with no foreman: Qwen4 through OpenRouter, half of the runs
pinned to the bf16 provider. Each result got a probe of the two bugs and the commands sqlite-utils' CI runs.

| Hank's review | runs | both bugs avoided | late batch avoided | `bulk` avoided | black clean | no new pyright error | lines of tests |
|---|---|---|---|---|---|---|---|
| goal and diff, same conversation (#17) | 6 | 0 | 0 | 0 | 1 | 3 | 171-208 |
| plus a list of edge cases, same conversation | 12 | 7 | 8 | 10 | 1 | 1 | 396-783 |
| edge cases and style, new conversation | 6 | 4 | 4 | 4 | 5 | 2 | 261-434 |
| Opus alone (A/B rounds 1 and 2) | 4 | 3 | 3 | 4 | 3 | 4 | 166-241 |

- **The edge cases list fixed the bugs but made the style worse.** The 12 runs used three versions of the list. They
  put their tests in one file, test_cli_insert.py, and up to 51 of them.
- **A second request in the same conversation** went to the 5 runs that still had a bug. It fixed the 2 bugs whose
  test had not really tried the case: a ragged row first in the batch, `bulk` tried on ragged rows only. It fixed none
  of the 4 where the model had chosen the error.
- **In a new conversation** the review was told another worker made the change. Its tests went to
  test_cli_bulk.py, test_cli_insert.py and test_cli_memory.py, as Opus alone put them. It ran black, flake8 and cog,
  merged duplicated tests into parametrized ones and moved repeated code into a helper. The new pyright errors left
  were `.create` on a `db[...]` that may be a View, in tests.
- **The late batch is partly the goal's wording.** In 2 of its runs the new reviewer tried the late batch and kept the
  error, "the same as the Python API". The goal asked for "the equivalents of the Python API's" options.
- **Cost.** The review took about as many steps as the work: 55-89 against 57-89. It read 1-2 times its tokens, $0.04-0.08
  on OpenRouter against $0.02-0.05. Minutes were 4-6 against 2.5 on the mixed providers, and 11-30 against 9 on bf16.
- **A stall.** One review read 12 times without a change, which blocks reading; then its replies were cut while it
  reasoned. It finished after two resumes. The message now asks to write the first test before reading more, and
  names the limit.

**The result is the self review.** One review in a new conversation replaces the self review in the same conversation:
the task's requirements, the edge cases and the style, in one message (`self_review: true`, docs/DESIGN.md). The
version measured above had a same-conversation self review before it. The final version ran 3 more times:
- **`bulk`:** avoided in 1 of 3 runs.
- **The late batch:** avoided in 0 of 3 runs. All three reviewers tried it and kept the error, because the tool already
  works that way: a JSON input that adds a column in a later batch also needs `--alter`. That makes it a design choice
  more than a bug.
- **Style:** black clean in 3 of 3, with tests in the files the project keeps them in and 249-365 lines of tests.

Over the 9 reviews in a new conversation, `bulk` was avoided in 5 and black was clean in 8.

### A second task: a typst format for python-tabulate

The question was whether the review helps beyond sqlite-extras. The task is python-tabulate's issue #358, a `typst`
output format, at a fixed commit (`bench/tabulate-typst`). Tabulate is a 2,900-line module, with its tests in eight
files.
- **The hidden checks** try the issue's shape with and without headers, the format's listing, the command line, two
  escaped characters and the whole suite with its doctests.
- **46 probes** run afterwards (`bench/quality/tabulate-typst-probes.py`). Each compiles one table with typst and reads
  each cell back as typst shows it. The probes cover markup characters, markup at the start of a cell, comments,
  multiline cells and headers, `maxcolwidths` wrapping, missing values, empty tables, index and header modes, and
  alignment.
- **The setup:** Hank alone, Qwen4 through OpenRouter, three runs per arm.
- **A reference:** the open pull request #439, written for the same issue, scored with the same probes.

| | runs | probes failed (of 46) | typographic only | tests added | lines added | minutes |
|---|---|---|---|---|---|---|
| no review | 3 | 5, 4, 7 | 2, 2, 2 | 3-5 | 137-174 | 2.5-3.2 |
| self review (new conversation) | 3 | 1, 0, 1 | 0, 2, 2 | 12-14 | 215-315 | 6.8-9.3 |
| pull request #439 | 1 | 10 | 4 | 2 | 135 | - |

- **What the review fixed.** Without it, every run lost the line breaks of multiline cells, multiline headers and
  `maxcolwidths` wrapping. Every run also let "1. item" become a numbered list. One run let "+ item" and "/ term"
  become lists, and "a // b" open a comment that broke the table. With the review, all three kept the line breaks.
  "1. item" was left in two runs.
- **Style.** ruff check and ruff format were clean in all six runs, and the tests went to test_output.py.
- **Cost.** The review took 34-42 steps and 3.3-4.2 minutes. It read 1.1-1.4M tokens and generated 31-38k: less than
  the work, which took 44-75 steps.
- **Six earlier runs were not counted.** Five of them read the probes, which sat next to the check script (the
  sandbox was off). The six counted ran with the probes, the pull request and the earlier runs unreadable. One of
  them (no review) downloaded pull request #439 from GitHub by itself, and it still had 7 failures.

**On both tasks the review in a new conversation fixed cases the work had missed:**
- **tabulate:** failures went from 4-7 of 46 to 0-1.
- **sqlite-extras:** the `bulk` crash was avoided in 5 runs of 9, against 0 of 6 without the review. Black was clean in
  8 of 9 runs, against 1 of 6.

It costs about as much local time again. The limit: two tasks, 3-9 runs per arm.

## Judge checks (task 14)

A check can ask a model instead of running a command: `{name, judge: "<what the output must show>", files: [...]}`
sends the criteria and the files (images as `image_url` parts) in a fresh request to the judge model (`judge_model`
in the spec or the config, else the run's model), which ends its answer with `VERDICT: PASS` or `VERDICT: FAIL`.
Field test, 2026-12-03: six images, three requests each, the judge **inkling-2-mini, the same model as the worker**;
about 690 prompt tokens per request (one image and the criteria).

| image | expected | verdicts | median seconds | median generated tokens |
|---|---|---|---|---|
| bar chart of revenue per month, good | PASS | PASS 3 of 3 | 12.2 | 422 |
| the same chart without axis labels | FAIL | FAIL 3 of 3 | 15.8 | 565 |
| the same chart with a month missing | FAIL | FAIL 3 of 3 | 27.6 | 1,012 |
| a blank image | FAIL | FAIL 3 of 3 | 5.9 | 184 |
| title card, centered and readable | PASS | PASS 3 of 3 | 11.0 | 374 |
| title card with the text in a corner | FAIL | FAIL 3 of 3 | 7.8 | 253 |

18 of 18 verdicts right. Caveats: the judge is the worker's own model, so a blind spot of the worker is likely the
judge's too; the cases are clear-cut (labels gone, a bar gone, nothing drawn), so subtle defects (one wrong bar
height, a label that overlaps, slightly off-center text) are untested. A judge from another model and harder cases
come with the benchmark item.

A real run with a judge: the benchmark's data task with a `chart-judge` check (a title, a label on each axis, six
bars with their months) next to its command check. 18 steps, 3.5 minutes; the judge said PASS at `run_checks` and
again at `finish` (13 s each, 1,932 judge tokens in all); the foreman looked at the chart and agreed.

### Report card (`hank stats --card`, 2026-12-03)

The foreman's verdicts (`hank verdict`): the 18 benchmark runs of task 13 and the real run with a judge pass; the
development stages of tasks 13 and 14 that were kept with fixes in review, and the stopped first attempt at stage A,
fail. The first row is the runs older than the model field.

```
model                            runs  finished  paused  pass  fail  pass_rate  median_steps  median_minutes  tokens_per_run
                                 3     0         0       0     0                60                            2096794
inkling (inkling-2-mini, small)  58    51        1       19    5     0.79       17.5          3.7             348847
```

## Tools by task type (task 15)

In 60 runs six tools were never called (web_search, web_fetch, browser, bash_background, bash_output, kill_process),
yet their schemas went out with every request. Now a tool can declare topics, and a run sends the core tools plus
those of its topics (the spec's `topics:`, else the detected ones; `package.json` marks a `web` project) and those
the spec names in `tools:`. The `glob` tool was removed in the same task. Tool schemas per request, as JSON
characters, a model without vision:

| task | before (commit 1cd69ed) | after |
|---|---|---|
| plain (no topics) | 16 tools, 6,169 chars | 9 tools, 3,475 chars |
| `topics: [research]` | 16 tools, 6,169 chars | 11 tools, 4,083 chars |
| `topics: [web]` (or a `package.json`) | 16 tools, 6,169 chars | 13 tools, 5,249 chars |

A plain task saves 2,694 characters (44%), about 700 tokens, on every request: about 57k prompt tokens over a run of
82 requests like task 15's own. The system prompt no longer names the optional tools.

## Saving on the paid foreman, per task

| # | task | foreman alone: output and input tokens, minutes | foreman + Hank: output and input tokens, minutes | Hank (local) | saving |
|---|---|---|---|---|---|
| 5 | model profiles | not measured yet | not measured yet | 2.13M read / 136k generated, 67 min | |
| 6 | foreman messages, events, watch | not measured yet | not measured yet | 2.82M read / 231k generated, 121 min | |
| README | README and CONTRIBUTING | not run | 4 windows (spec and checker, an answer, a resume, the review): 59,815 output tokens, 10.2M tokens read from the cache (about 345k a call) and 262k written to it, 162,673 of them by the first call after 4 idle hours | 4.76M read / 58k generated, 118 min | none: the foreman wrote as many tokens as Hank |

Tasks 5 and 6 can be replayed as they are: fixed starting commit, acceptance tests in the repo. Tasks 1-4 had no
acceptance tests of this kind and are not replayed.

## What Hank does well

- **Mechanical work from a precise checklist**: lint fixes, renames, constants, moving text to files, shrinking code
  where the spec names the place and the shape of the change (4b: the whole list, ruff clean).
- **A small module from acceptance tests**: task 5 wrote `models.py` (resolution of named models, profiles, context
  detection from LM Studio and llama.cpp, API keys from the environment) and wired it into the agent loop; all tests
  green, foreman review found nothing to fix.
- **Small non-code tasks with a domain lesson and objective checks** (task 10 field tests): a data summary with a
  chart and a title video, each right at the first `run_checks`.
- **Standard small tasks, alone** (task 13 benchmark): 18 of 18 runs passed (a bug fix, a CLI flag with its test, a
  ruff cleanup, an API change from a CHANGELOG, a CSV summary with a chart, a title video), each at its first
  `finish`, 2.5 minutes per run on average, with checks that hidden cases make strict.
- **Keeps the rules of the spec**: tests untouched (checked by checksums), no personal data, no commits, official
  tools when told (`ruff format`).

## Where it struggles

- **Holistic refactors**: task 2 made the code worse; the foreman redesigned the core instead.
- **Edits through bash scripts** with quoting problems, even when the spec asks for edit_file (4a, 5).
- **One tool call per turn**: steps = requests, so runs are long.
- **When confused it reasons at length** (task 5: empty replies after 7-10 minutes, ~4k generated tokens per request
  instead of ~700) and it cannot tell the foreman without stopping.
- **A wrong acceptance test costs a lot**: task 5 lost ~20 minutes to a fixture bug of the foreman's.
- **3D geometry: it thinks instead of writing** (task 16a): on the box with a lid lip it reasons to the reply cap
  (16,384 tokens, about 7 minutes) again and again without writing a file, even when told after a cut to write its
  draft and run it; a measured limit of geometry by hand: the same box with OpenSCAD passed in 9.3 minutes (EVIDENCE,
  "Benchmark: harder tasks").
- **A new tool option goes unused until a lesson names it** (task 11 field tests): `view_image`'s `more_paths` was
  used only once the video lesson said when to use it.

## What it saves

Measured in the A/B (above), with Opus 5.5 as the foreman and inkling-2-mini as Hank:
- **Small tasks:** little or nothing. The foreman generated 3% fewer tokens from a fresh session and 14% fewer deep in
  a long one, and read 88% and 9% more.
- **Long-chain, the one task whose result is much longer than its description:** the foreman's output tokens fell by
  half (50% and 51%), for 60% and 18% more input.

Hank's work is free to run but 5-8 times slower. The README claims no more than this.

The first real task measured after the A/B, the README (row above), adds a limit: its result was long (412 lines), yet the foreman's own output (59,815 tokens: the spec and its checker, then 24 factual corrections in review) matched what Hank generated (58,472). Documentation dense with facts is where a small model's errors cost the most review; the checks caught the structure and every number, not a wrong claim about the sandbox. A replay of tasks 5 and 6
("Saving on the paid foreman, per task") would add larger, real tasks.
