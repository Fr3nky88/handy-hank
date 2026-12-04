"""Sandbox argv builder: bubblewrap on Linux, sandbox-exec on macOS.

Whole filesystem read-only; writable: project, run tmp (mounted as /tmp on Linux, $TMPDIR on macOS) and package
caches; credentials hidden; git read-only; docker socket masked unless allow_docker is set in the spec.
"""

import json
import os
import sys

from .config import CFG

HOME = os.path.expanduser("~")
# Paths hidden from the model inside the sandbox: credentials and keys.
SECRET_DIRS = [".ssh", ".gnupg", ".aws", ".kube", ".docker", ".config/gh", ".password-store", ".local/share/keyrings"]
SECRET_FILES = [".git-credentials", ".netrc", ".claude/.credentials.json", ".pgpass", ".my.cnf"]
# Package manager caches that stay writable (npm, maven, pip...).
CACHE_DIRS = [".npm", ".m2", ".cache", ".gradle", ".cargo/registry"]


def git_dir(wt):
    """The project's git directory (a worktree's .git file points to it), or None."""
    gitfile = os.path.join(wt, ".git")
    if os.path.isfile(gitfile):
        with open(gitfile) as f:
            gd = f.read().split("gitdir:", 1)[-1].strip()
        return gd if os.path.isabs(gd) else os.path.join(wt, gd)
    return gitfile if os.path.isdir(gitfile) else None


def sbpl(kind, paths):
    """Seatbelt filters for paths, by real path: rules match real paths (/tmp is /private/tmp on macOS)."""
    return " ".join(f"({kind} {json.dumps(os.path.realpath(p))})" for p in paths)


def seatbelt_argv(command, wt, tmp, extra_rw, env, allow_docker):
    """macOS: sandbox-exec with a profile of the same policy as bubblewrap's (the run's tmp is $TMPDIR)."""
    rw = [wt, tmp, "/tmp", "/dev", *extra_rw, *(os.path.join(HOME, c) for c in CACHE_DIRS)]
    rules = ["(version 1)", "(allow default)", "(deny file-write*)", f"(allow file-write* {sbpl('subpath', rw)})"]
    if gd := git_dir(wt):
        rules.append(f"(deny file-write* {sbpl('subpath', [gd])})")
    dirs = sbpl("subpath", [os.path.join(HOME, d) for d in SECRET_DIRS])
    files = sbpl("literal", [os.path.join(HOME, f) for f in SECRET_FILES])
    rules.append(f"(deny file-read* file-write* {dirs} {files})")
    if not allow_docker:
        socks = ["/var/run/docker.sock", os.path.join(HOME, ".docker/run/docker.sock")]
        sock = " ".join(f"(remote unix-socket (path-literal {json.dumps(os.path.realpath(s))}))" for s in socks)
        rules.append(f"(deny network-outbound {sock})")
    envs = [f"{k}={v}" for k, v in {"TMPDIR": tmp, **env}.items()]
    return ["env", *envs, "/usr/bin/sandbox-exec", "-p", "\n".join(rules), "bash", "-lc", command]


def build_argv(command, wt, tmp, extra_rw=(), env=None, allow_docker=False, extra_env=None):
    if not CFG.get("sandbox", True):
        return ["env", *[f"{k}={v}" for k, v in (extra_env or {}).items()], "bash", "-lc", command]
    if sys.platform == "darwin":
        return seatbelt_argv(command, wt, tmp, extra_rw, {**(env or {}), **(extra_env or {})}, allow_docker)
    if sys.platform != "linux":
        raise OSError(f"no sandbox on {sys.platform}: run Hank in WSL, or set sandbox: false in the config")
    a = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", tmp, "/tmp"]
    for root in [wt, *extra_rw]:
        if os.path.exists(root):
            a += ["--bind", root, root]
    if gd := git_dir(wt):  # git is read-only for the model: no checkout, stash or reset of anyone's work
        a += ["--ro-bind", gd, gd]
    for c in CACHE_DIRS:
        p = os.path.join(HOME, c)
        if os.path.isdir(p):
            a += ["--bind", p, p]
    for s in SECRET_DIRS:
        p = os.path.join(HOME, s)
        if os.path.isdir(p):
            a += ["--tmpfs", p]
    for s in SECRET_FILES:
        p = os.path.join(HOME, s)
        if os.path.isfile(p):
            a += ["--ro-bind", "/dev/null", p]
    if not allow_docker:
        for sock in sorted(
            {os.path.realpath(x) for x in ("/run/docker.sock", "/var/run/docker.sock") if os.path.exists(x)}
        ):
            a += ["--ro-bind", "/dev/null", sock]
    a += ["--unshare-pid", "--die-with-parent", "--chdir", wt, "--setenv", "TMPDIR", "/tmp"]
    for k, v in {**(env or {}), **(extra_env or {})}.items():
        a += ["--setenv", k, v]
    return a + ["bash", "-lc", command]
