"""The pre-commit secret check, run against throwaway repositories."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_secrets.py"


def check(tmp_path, name, content):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / name).write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "-f", name], cwd=tmp_path, check=True)
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True).returncode


# Fake values, assembled here so this file does not trip the check itself.
@pytest.mark.parametrize(
    "name, content",
    [
        ("notes.txt", "key " + "AIza" + "x" * 35),
        ("notes.txt", "GEMINI_API_KEY=" + "Zz9" * 14),
        ("config.py", "API_KEY = " + repr("AB." + "y" * 50)),
        (".env", "DRY_RUN=true"),
    ],
)
def test_secrets_and_private_files_are_blocked(tmp_path, name, content):
    assert check(tmp_path, name, content + "\n") == 1


@pytest.mark.parametrize(
    "content",
    ["api_key = settings.gemini_api_key_from_environment", "# HirePilot \u2708\ufe0f non-ASCII text"],
)
def test_ordinary_code_and_unicode_pass(tmp_path, content):
    assert check(tmp_path, "module.py", content + "\n") == 0
