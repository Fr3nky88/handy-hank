# Security policy

## Reporting a vulnerability

Report it privately on GitHub: **Security → Report a vulnerability** on this repository. Please do not open a public
issue for it. Reports are handled for the latest release.

## What the sandbox covers today

Hank runs the local model's commands without a person approving each one, so the sandbox (bubblewrap on Linux,
sandbox-exec on macOS) keeps the worst case small: writes only in the project, the run's tmp, package caches and the
spec's `writable_dirs`; known credential files hidden; git read-only; the Docker socket blocked unless the spec allows
it. Details in the README, "Security".

Known gaps, each an open issue:
- the model can read the rest of your home and the environment variables of the shell that started Hank, API keys
  included ([#1](https://github.com/Fr3nky88/handy-hank/issues/1));
- the network is open ([#3](https://github.com/Fr3nky88/handy-hank/issues/3)).

Until they are closed, start Hank from a shell without secrets you would not show the model.
