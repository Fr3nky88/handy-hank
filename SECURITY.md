# Security policy

## Reporting a vulnerability

Report it privately on GitHub: **Security → Report a vulnerability** on this repository. Please do not open a public
issue for it. Reports are handled for the latest release.

## What the sandbox covers today

Hank runs the local model's commands without a person approving each one, so the sandbox (bubblewrap on Linux,
sandbox-exec on macOS) keeps the worst case small: writes only in the project, the run's tmp, package caches and the
spec's `writable_dirs`; your home hidden but for its toolchains and the spec's `readable_dirs`; known credential files
hidden; git read-only; the Docker socket blocked unless the spec allows
it; the commands get only harmless environment variables, no keys or tokens. Details in the README, "Security".

Known gap, an open issue: the network is open ([#3](https://github.com/Fr3nky88/handy-hank/issues/3)). Until it is closed, a task can send what it can read to
the internet: give it only the folders it needs (`readable_dirs`), and use `sandbox: false` only on a machine and a
project you would hand to a stranger's script.
