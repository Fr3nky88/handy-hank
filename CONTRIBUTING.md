# Contributing

Thanks for helping with Handy Hank. This file says how to set up a checkout and what the project expects from a change.

## Setup

- Linux only (the sandbox is bubblewrap); Python 3.10 or newer.
- Clone the repository, then create a virtual environment and install it:

  ```sh
  git clone https://github.com/Fr3nky88/handy-hank
  cd handy-hank
  python3 -m venv .venv
  .venv/bin/pip install -e '.[images]' pytest ruff
  ```

- Run the tests and the linter before opening a pull request:

  ```sh
  PATH=$PWD/.venv/bin:$PATH .venv/bin/python -m pytest   # ruff on PATH: no test is skipped
  .venv/bin/ruff check .
  .venv/bin/ruff format --check .
  ```

  (`.venv/bin/ruff format .` applies the formatting instead of only checking it.)

## Rules

- English everywhere.
- Short, plain code.
- A change to Hank's prompt, lessons or harness is measured on `bench/` before and after, with the numbers in the pull request.
- Tests for behaviour changes.

## Lessons

Lessons are short facts injected into the system prompt: one file per topic under `src/handyhank/lessons/` (for example `software.md`), plus profile and model lessons. To add or change one, edit the file in place — keep it a few lines of plain facts, not a manual. At runtime you can also add one with `hank lesson <topic> "one fact"`.

## Reporting a bug

Open an issue on the repository (https://github.com/Fr3nky88/handy-hank) and include:

- The run's report — paste `hank report <id>` output, or the end of `hank run`, which prints it.
- `hank stats <id>` for the same run.

## Pull request checklist

- [ ] Tests pass (`pytest`) and `ruff check .` is clean; code formatted with `ruff format`.
- [ ] New behaviour has a test; changed behaviour updates its tests.
- [ ] A prompt, lesson or harness change carries before/after numbers from `bench/` in the pull request.
- [ ] Docs updated if user-facing behaviour, commands or config keys changed.
