"""Configuration loading: package defaults + user config overrides.

User config comes from HANDYHANK_CONFIG or ~/.config/handyhank/config.yml.
"""

import os
from pathlib import Path

import yaml

PKG_DIR = Path(__file__).resolve().parent
DEFAULTS_PATH = PKG_DIR / "default_config.yml"
USER_CONFIG_PATH = (
    Path(os.environ["HANDYHANK_CONFIG"])
    if os.environ.get("HANDYHANK_CONFIG")
    else Path.home() / ".config" / "handyhank" / "config.yml"
)
USER_LESSONS_DIR = Path.home() / ".config" / "handyhank" / "lessons"
RUNS_DIR = os.path.expanduser(os.environ.get("HANDYHANK_RUNS", "~/.local/share/handyhank/runs"))


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load():
    cfg = yaml.safe_load(DEFAULTS_PATH.read_text()) or {}
    if USER_CONFIG_PATH.exists():
        cfg = _merge(cfg, yaml.safe_load(USER_CONFIG_PATH.read_text()) or {})
    return cfg


CFG = load()
