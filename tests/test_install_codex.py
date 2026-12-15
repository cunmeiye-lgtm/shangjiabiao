"""Isolated Codex installation and credential bootstrap tests."""

import importlib.util
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "codex_install", ROOT / "scripts/install_codex.py"
)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def test_new_install_verify_repeat_and_protect_local(tmp_path, monkeypatch):
    home = tmp_path / "临时 Codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    expected = (
        {"jingzhi-listing"}
        if (ROOT / "SKILL.md").is_file()
        else {"tiktok-listing-prep", "shopee-listing-prep"}
    )
    with patch.object(installer.subprocess, "run") as run:
        run.return_value.returncode = 0
        assert installer.main() == 0
        folder = home / "skills"
        assert {p.name for p in folder.iterdir()} == expected
        assert run.call_count == len(expected)
        for call in run.call_args_list:
            command = call.args[0]
            assert (
                command[0] == sys.executable
                and command[-1] == "--setup"
                and "-I" in command
            )
            assert (
                Path(command[-2]).is_file()
                and Path(command[-2]).parents[1].name in expected
            )
        assert not list(home.rglob("*.key")) and not list(home.rglob("*.crt"))
        for name in expected:
            assert (folder / name / "SKILL.md").is_file()
        assert installer.main() == 0
        custom = folder / sorted(expected)[0] / "SKILL.md"
        custom.write_text("本机自定义", encoding="utf8")
        with pytest.raises(FileExistsError):
            installer.main()
        assert custom.read_text("utf8") == "本机自定义"


def test_unavailable_keeps_other_features(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    with patch.object(
        installer.subprocess, "run", return_value=subprocess.CompletedProcess([], 2)
    ):
        assert installer.main() == 2
    assert list(tmp_path.glob("skills/*/SKILL.md"))
