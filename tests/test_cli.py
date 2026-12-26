"""The command-line tool starts, on every supported Python.

`asyncio.get_event_loop()` no longer creates a loop when none is running
(Python 3.14 raises instead), and the tool called it before starting one: every
command, and running the module itself, ended in a RuntimeError.
"""

import json
import subprocess
import sys
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("click")

from click.testing import CliRunner  # noqa: E402

from pymadoka import cli as cli_module  # noqa: E402

ADDRESS = "00:11:22:33:44:55"
INFO = {"Model Number String": "BRC1H"}


def run(*args):
    with patch.object(cli_module, "discover_devices", AsyncMock()), \
         patch.object(cli_module, "force_device_disconnect", AsyncMock()), \
         patch.object(cli_module.Controller, "start", AsyncMock()), \
         patch.object(cli_module.Controller, "read_info", AsyncMock(return_value=INFO)):
        return CliRunner().invoke(cli_module.cli, ["-a", ADDRESS, *args, "get-info"])


def test_command_runs_and_prints_its_result():
    result = run("--clean")

    assert result.exception is None, result.exception
    assert json.loads(result.output.strip().splitlines()[-1]) == INFO


def test_command_runs_in_verbose_mode():
    """No progress dots in verbose mode: the command must still run."""
    result = run("--verbose")

    assert result.exception is None, result.exception
    assert json.loads(result.output.strip().splitlines()[-1]) == INFO


def test_module_can_be_run_directly():
    done = subprocess.run([sys.executable, "-m", "pymadoka.cli", "--help"],
                          capture_output=True, text=True, check=False)

    assert done.returncode == 0, done.stderr
    assert "Usage" in done.stdout
