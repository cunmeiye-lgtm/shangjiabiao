"""Offline coverage for WorkBuddy runtime selection and private dependency installation."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "setup_wb", ROOT / "scripts/install_workbuddy.py"
)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name) / "新 用户 [1]"
        self.stage.mkdir()

    def test_interpreter_probe(self):
        for root in ("OpenAI.CodexPrimaryRuntime.v1", ".codex", "OpenAI.Codex_1.0_x64"):
            with (
                patch.object(sys, "executable", str(self.stage / root / "python.exe")),
                patch.object(installer, "dependencies_ready", return_value=True),
            ):
                self.assertEqual(installer.probe(), 1)
        with patch.object(sys, "version_info", (3, 10)):
            self.assertEqual(installer.probe(), 1)
        with patch.object(installer, "dependencies_ready", return_value=True):
            self.assertEqual(installer.probe(), 0)
        with patch.object(installer, "dependencies_ready", return_value=False):
            with patch("importlib.util.find_spec", return_value=None):
                self.assertEqual(installer.probe(), 1)
            with patch("importlib.util.find_spec", return_value=object()):
                self.assertEqual(installer.probe(), 10)

    def test_complete_runtime_needs_no_download(self):
        with patch.object(subprocess, "run", return_value=Mock(returncode=0)) as run:
            installer.check(self.stage)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertTrue(all("-I" in cmd and "pip" not in cmd for cmd in commands))
        self.assertEqual(commands[0][-1], "--probe")
        self.assertEqual(commands[1][-1], "doctor")
        self.assertEqual(commands[2][-2:], ["allocate", "--help"])
        self.assertEqual(commands[3][-2:], ["ready_book", "--help"])

    def test_only_wheels_in_private_directory(self):
        with patch.object(subprocess, "run", return_value=Mock(returncode=10)) as run:
            installer.check(self.stage)
        command = run.call_args_list[1].args[0]
        self.assertEqual(command[command.index("--target") + 1], self.stage / "vendor")
        for flag in ("-I", "-m", "pip", "install", "--only-binary=:all:", "--no-deps"):
            self.assertIn(flag, command)
        self.assertEqual(
            {arg for arg in command if isinstance(arg, str) and "==" in arg},
            {"lxml==6.2.1", "Pillow==13.0.0", "openpyxl==3.1.5", "et-xmlfile==2.0.0"},
        )

    def test_no_pip_stops_before_installation(self):
        with patch.object(subprocess, "run", return_value=Mock(returncode=1)) as run:
            with self.assertRaisesRegex(RuntimeError, "pip"):
                installer.check(self.stage)
        run.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows command launcher")
    def test_launch_from_chinese_path_with_only_workbuddy(self):
        launcher = self.stage / "install-workbuddy.cmd"
        shutil.copyfile(ROOT / launcher.name, launcher)
        scripts = self.stage / "scripts"
        scripts.mkdir()
        (scripts / "install_workbuddy.py").write_text(
            "import sys\n"
            "assert sys.flags.isolated and sys.flags.utf8_mode\n"
            "assert sys.argv[1:] in (['--probe'], ['--check'])\n"
            "sys.exit(0 if sys.argv[1] == '--probe' else 42)\n",
            encoding="utf-8",
        )
        versions = self.stage / ".workbuddy/binaries/python/versions"
        versions.mkdir(parents=True)
        current = versions / "current"
        current.write_text("3.11.1\n", encoding="utf-8")
        junction = versions / "3.11.1"
        subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                junction,
                Path(sys.executable).parent,
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        self.addCleanup(junction.rmdir)
        env = {**os.environ, "USERPROFILE": str(self.stage), "PATH": ""}
        result = subprocess.run([str(launcher), "--check"], env=env, cwd=self.stage)
        self.assertEqual(result.returncode, 42)
        stub = scripts / "install_workbuddy.py"
        stub.write_text(
            stub.read_text(encoding="utf-8").replace("sys.exit(0 if", "sys.exit(10 if"),
            encoding="utf-8",
        )
        result = subprocess.run([str(launcher), "--check"], env=env, cwd=self.stage)
        self.assertEqual(result.returncode, 42)
        current.write_text("../versions/3.11.1", encoding="utf-8")
        result = subprocess.run(
            [str(launcher), "--check"], env=env, cwd=self.stage, capture_output=True
        )
        self.assertNotEqual(result.returncode, 42)
        self.assertIn(b"Python 3.11", result.stderr)

        path_env = {**env, "PATH": str(Path(sys.executable).parent)}
        result = subprocess.run(
            [str(launcher), "--check"], env=path_env, cwd=self.stage
        )
        self.assertEqual(result.returncode, 42)

    def test_missing_required_reference_fails_closed(self):
        root = self.stage / "repo"
        core = self.stage / "core"
        (core / "references").mkdir(parents=True)
        shutil.copytree(
            ROOT / "references",
            root / "references",
            ignore=shutil.ignore_patterns("verification.md"),
        )
        shutil.copyfile(ROOT / "SKILL.md", root / "SKILL.md")
        with patch.object(installer, "ROOT", root):
            with self.assertRaisesRegex(FileNotFoundError, "verification.md"):
                installer.render_docs(ROOT / "skills" / installer.NAME, core)

    def test_pair_cli_offline(self):
        skills = self.stage / ".workbuddy/skills"
        with (
            patch.object(Path, "home", return_value=self.stage),
            patch.object(sys, "platform", "win32"),
            patch.object(installer, "check"),
        ):
            for arg in (["--check"], [], ["--update"], ["--rollback"]):
                with patch.object(sys, "argv", ["install", *arg]):
                    installer.main()
                if arg == ["--check"]:
                    self.assertFalse(skills.exists())
                    continue
                for name in ("jingzhi-listing-workbuddy", "jingzhi-updater"):
                    self.assertTrue((skills / name / "VERSION").is_file())
                    self.assertTrue(
                        (skills / name / ".jingzhi-manifest.json").is_file()
                    )
                    self.assertTrue((skills / name / "scripts/python.txt").is_file())
                for name in ("ready_images.py", "ready_book.py"):
                    self.assertTrue(
                        (skills / installer.NAME / "core/scripts" / name).is_file()
                    )
                self.assertTrue(
                    (skills / "jingzhi-updater/scripts/wb_install_state.py").is_file()
                )
