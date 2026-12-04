"""The version is written in four places: the package, PyPI's metadata, the plugin and the Gemini extension."""

import json
import re
from pathlib import Path

from handyhank import __version__

ROOT = Path(__file__).resolve().parent.parent


def test_one_version_everywhere():
    pyproject = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"]
    gemini = json.loads((ROOT / "gemini-extension.json").read_text())["version"]
    assert __version__ == pyproject == plugin == gemini
