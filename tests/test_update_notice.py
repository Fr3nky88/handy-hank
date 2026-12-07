"""Once a day the first command asks PyPI for Hank's latest version, and says on stderr when it is newer."""

import os
import subprocess
import sys
import time

import pytest
from conftest import PAGES

from handyhank import __version__, cli

LATEST = "/pypi/handyhank/json"


@pytest.fixture
def pypi(fake, tmp_path, monkeypatch):
    """PyPI is the fake server; the day's stamp goes next to the runs, in tmp_path."""
    monkeypatch.setattr(cli, "PYPI", fake[3].replace("/v1/chat/completions", LATEST))
    monkeypatch.setattr(cli, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.delenv("HANDYHANK_NO_UPDATE_CHECK")
    return tmp_path / "update-check"


def test_a_newer_version_is_named_once_a_day(pypi, capsys, monkeypatch):
    PAGES[LATEST] = {"info": {"version": "99.0.0"}}
    monkeypatch.setattr(sys, "argv", ["hank", "list"])
    cli.main()
    assert capsys.readouterr().err == f"hank: 99.0.0 is out (this is {__version__}): pipx upgrade handyhank\n"
    cli.update_notice("list")  # the same day: PyPI is not asked again
    assert capsys.readouterr().err == ""
    os.utime(pypi, (time.time() - 25 * 3600,) * 2)
    cli.update_notice("list")
    assert "99.0.0 is out" in capsys.readouterr().err


def test_the_same_version_an_error_mcp_or_turned_off_say_nothing(pypi, capsys, monkeypatch):
    PAGES[LATEST] = {"info": {"version": __version__}}
    cli.update_notice("list")
    assert pypi.exists()
    pypi.unlink()
    del PAGES[LATEST]  # a 404: no traceback, and no new try today
    cli.update_notice("list")
    assert pypi.exists()
    pypi.unlink()
    PAGES[LATEST] = {"info": {"version": "99.0.0"}}
    cli.update_notice("mcp")
    monkeypatch.setenv("HANDYHANK_NO_UPDATE_CHECK", "1")
    cli.update_notice("list")
    assert capsys.readouterr().err == ""
    assert not pypi.exists()


def test_versions_compare_as_numbers():
    assert cli.version_key("1.10.0") > cli.version_key("1.9.2")


def test_version_flag():
    r = subprocess.run([sys.executable, "-m", "handyhank.cli", "--version"], capture_output=True, text=True)
    assert r.stdout == f"hank {__version__}\n"
