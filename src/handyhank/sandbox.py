"""Sandbox argv builder: bubblewrap on Linux, sandbox-exec on macOS.

Whole filesystem read-only, the user's home hidden but for its toolchains; writable: project, run tmp (mounted as /tmp
on Linux, $TMPDIR on macOS) and package caches; credentials hidden; git read-only; docker socket masked unless
allow_docker is set in the spec.
"""

import json
import os
import sys

from .config import CFG

HOME = os.path.expanduser("~")
# Paths hidden from the model inside the sandbox: credentials and keys.
SECRET_DIRS = [".ssh", ".gnupg", ".aws", ".kube", ".docker", ".config/gh", ".password-store", ".local/share/keyrings"]
SECRET_FILES = [".git-credentials", ".netrc", ".claude/.credentials.json", ".pgpass", ".my.cnf"]
# Package manager and tool caches that stay writable: named folders, never all of ~/.cache or ~/Library/Caches, which
# hold mail, browser and other agents' caches too (one held a copy of the bench's checks, issue #13). On Linux the rest
# of ~/.cache is an empty folder for the run.
CACHE_NAMES = ["pip", "uv", "pypoetry", "pnpm", "yarn", "Yarn", "node", "node-gyp", "ms-playwright", "go-build",
               "pre-commit", "deno", "huggingface", "matplotlib", "fontconfig"]  # fmt: skip
CACHE_DIRS = [".npm", ".m2", ".gradle", ".cargo/registry"] + [
    f"{root}/{name}" for root in (".cache", "Library/Caches") for name in CACHE_NAMES
]
# What the hidden home still shows, read-only: toolchains, their variables, and what PATH reaches in it.
TOOL_DIRS = [".local/lib", ".local/share/uv/python", ".nvm", ".pyenv", ".rbenv", ".cargo", ".rustup", ".sdkman",
             ".volta", ".bun", ".deno", "go", ".gitconfig", ".config/git"]  # fmt: skip
TOOL_ENV = ["JAVA_HOME", "GOPATH", "GOROOT", "CARGO_HOME", "RUSTUP_HOME", "NVM_DIR", "PYENV_ROOT", "PNPM_HOME"]
HANK = os.path.dirname(os.path.abspath(__file__))  # Hank's own files: the browser tool's script


def in_home(p):
    return p.startswith(HOME + os.sep)


def readable_home(extra=()):
    """The home's toolchains, shown read-only: TOOL_DIRS, TOOL_ENV, the folders on PATH in the home (with the `lib/`
    beside a `bin/`, as in conda), the toolchain each link in them points to, and the spec's `readable_dirs`."""
    paths = [os.path.join(HOME, d) for d in TOOL_DIRS] + [os.environ[v] for v in TOOL_ENV if v in os.environ]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if in_home(d) and os.path.isdir(d):
            paths.append(d)
            if os.path.basename(d) == "bin":
                paths += [os.path.join(os.path.dirname(d), lib) for lib in ("lib", "lib64")]
            for name in os.listdir(d):  # a link elsewhere: its toolchain; a file in d itself adds nothing
                folder = os.path.dirname(os.path.realpath(os.path.join(d, name)))
                if folder != os.path.realpath(d):
                    paths.append(os.path.dirname(folder) if os.path.basename(folder) == "bin" else folder)
    return sorted({p for p in [*paths, HANK, *extra] if in_home(p) and os.path.exists(p)})


def above(paths):
    """The folders between the home and each path, the home included: macOS's getcwd lists their entries."""
    home, out = os.path.realpath(HOME), set()
    for p in paths:
        p = os.path.dirname(os.path.realpath(p))
        while p == home or p.startswith(home + os.sep):
            out.add(p)
            p = os.path.dirname(p)
    return sorted(out)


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


def seatbelt_argv(command, wt, tmp, extra_rw, env, allow_docker, extra_ro, network=True):
    """macOS: sandbox-exec with a profile of the same policy as bubblewrap's (the run's tmp is $TMPDIR)."""
    rw = [wt, tmp, "/tmp", "/dev", *extra_rw, *(os.path.join(HOME, c) for c in CACHE_DIRS)]
    roots = [*readable_home(extra_ro), *rw]
    rules = [
        *("(version 1)", "(allow default)", f"(deny file-read* {sbpl('subpath', [HOME])})"),
        f"(allow file-read* {sbpl('subpath', roots)})",
        "(allow file-read-metadata (vnode-type DIRECTORY))",  # paths through the hidden home still resolve
        *("(deny file-write*)", f"(allow file-write* {sbpl('subpath', rw)})"),
    ]
    if up := above(roots):  # the names in the folders above (not their files): getcwd needs them, or Python 3.10 fails
        rules.append(f"(allow file-read* {sbpl('literal', up)})")
    if gd := git_dir(wt):
        rules.append(f"(deny file-write* {sbpl('subpath', [gd])})")
    dirs = sbpl("subpath", [os.path.join(HOME, d) for d in SECRET_DIRS])
    files = sbpl("literal", [os.path.join(HOME, f) for f in SECRET_FILES])
    rules.append(f"(deny file-read* file-write* {dirs} {files})")
    if not allow_docker:
        socks = ["/var/run/docker.sock", os.path.join(HOME, ".docker/run/docker.sock")]
        sock = " ".join(f"(remote unix-socket (path-literal {json.dumps(os.path.realpath(s))}))" for s in socks)
        rules.append(f"(deny network-outbound {sock})")
    if not network:  # no internet, but the command keeps its own loopback
        rules.append('(deny network-outbound (remote ip "*:*"))')
        rules.append('(allow network-outbound (remote ip "localhost:*"))')
    envs = [f"{k}={v}" for k, v in {"TMPDIR": tmp, **env}.items()]
    # bash -c: a login shell would try the hidden ~/.bash_profile and print "Operation not permitted" every time
    return ["env", *envs, "/usr/bin/sandbox-exec", "-p", "\n".join(rules), "bash", "-c", command]


def build_argv(command, wt, tmp, extra_rw=(), env=None, allow_docker=False, extra_env=None, extra_ro=(), network=True):
    if not CFG.get("sandbox", True):
        return ["env", *[f"{k}={v}" for k, v in (extra_env or {}).items()], "bash", "-lc", command]
    if sys.platform == "darwin":
        return seatbelt_argv(
            command, wt, tmp, extra_rw, {**(env or {}), **(extra_env or {})}, allow_docker, extra_ro, network=network
        )
    if sys.platform != "linux":
        raise OSError(f"no sandbox on {sys.platform}: run Hank in WSL, or set sandbox: false in the config")
    a = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", tmp, "/tmp", "--tmpfs", HOME]
    a += ["--tmpfs", os.path.join(HOME, ".cache")]  # a tool's other caches land here and go away with the run
    for p in readable_home(extra_ro):
        a += ["--ro-bind", p, p]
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
    a += ["--remount-ro", HOME]  # the empty home itself takes no writes, as before it was hidden
    if not network:  # no internet, but the command keeps its own loopback
        a.append("--unshare-net")
    a += ["--unshare-pid", "--die-with-parent", "--chdir", wt, "--setenv", "TMPDIR", "/tmp"]
    for k, v in {**(env or {}), **(extra_env or {})}.items():
        a += ["--setenv", k, v]
    return a + ["bash", "-lc", command]
