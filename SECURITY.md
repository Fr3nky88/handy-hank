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

The network is open by default: a task can send what it can read to the internet. Close it with `network: false`
in the spec, or use `private: true` for data that must not leave your network (no network, and only models on this
machine or its local network). Values a task needs and the foreman must not see go in `secrets:`. An allowlist of
hosts for ordinary tasks is an open issue ([#3](https://github.com/Fr3nky88/handy-hank/issues/3)). Use `sandbox: false` only on a machine and a project you would
hand to a stranger's script.
