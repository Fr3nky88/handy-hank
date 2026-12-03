"""Bubblewrap sandbox argv builder.

Whole filesystem read-only; writable: project, run tmp (mounted as /tmp) and package caches;
credentials hidden; docker socket masked unless allow_docker is set in the spec.
"""

import os

from .config import CFG

HOME = os.path.expanduser("~")
# Paths hidden from the model inside the sandbox: credentials and keys.
SECRET_DIRS = [".ssh", ".gnupg", ".aws", ".kube", ".docker", ".config/gh", ".password-store", ".local/share/keyrings"]
SECRET_FILES = [".git-credentials", ".netrc", ".claude/.credentials.json", ".pgpass", ".my.cnf"]
# Package manager caches that stay writable (npm, maven, pip...).
CACHE_DIRS = [".npm", ".m2", ".cache", ".gradle", ".cargo/registry"]


def build_argv(command, wt, tmp, extra_rw=(), env=None, allow_docker=False, extra_env=None):
    if not CFG.get("sandbox", True):
        return ["env", *[f"{k}={v}" for k, v in (extra_env or {}).items()], "bash", "-lc", command]
    a = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", tmp, "/tmp"]
    for root in [wt, *extra_rw]:
        if os.path.exists(root):
            a += ["--bind", root, root]
    gitfile = os.path.join(wt, ".git")  # git is read-only for the model: no checkout, stash or reset of anyone's work
    if os.path.isdir(gitfile):
        a += ["--ro-bind", gitfile, gitfile]
    elif os.path.isfile(gitfile):  # a worktree: the .git file points to its git dir
        with open(gitfile) as f:
            gd = f.read().split("gitdir:", 1)[-1].strip()
        gd = gd if os.path.isabs(gd) else os.path.join(wt, gd)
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
