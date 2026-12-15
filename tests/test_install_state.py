"""Offline Windows WorkBuddy dual-skill upgrade, rollback and failure isolation."""

import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "state", ROOT / "scripts/wb_install_state.py"
)
state = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(state)


class PairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "商 店" / ".workbuddy"
        self.skills = self.home / "skills"
        self.skills.mkdir(parents=True)
        self.live = self.skills / state.NAME
        self.updater = self.skills / state.UPDATER

    def staged(self, version):
        parent = self.home / ("stage-" + version)
        for name in state.NAMES:
            root = parent / name
            (root / "scripts").mkdir(parents=True)
            (root / "VERSION").write_text(
                version if "." in version else version + ".0.0"
            )
            (root / "SKILL.md").write_text("skill" + version)
            (root / "scripts/python.txt").write_text(sys.executable)
            state.seal(root)
        return parent

    def versions(self):
        return [
            (self.skills / k / "VERSION").read_text().removesuffix(".0.0")
            for k in state.NAMES
        ]

    def install(self):
        state.deploy(self.skills, self.staged("1"), update=False)

    def test_extra_files_survive_both_directions(self):
        self.install()
        personal = self.live / "rules.txt"
        personal.write_text("custom")
        state.deploy(self.skills, self.staged("2"), update=True)
        self.assertEqual(self.versions(), ["2", "2"])
        self.assertEqual(personal.read_text(), "custom")
        personal.write_text("new")
        state.rollback(self.skills)
        self.assertEqual(self.versions(), ["1", "1"])
        self.assertEqual(personal.read_text(), "new")
        self.assertTrue((self.home / "jingzhi-backups").is_dir())

    def test_damaged_files_and_local_edits(self):
        self.install()
        (self.live / "SKILL.md").unlink()
        state.deploy(self.skills, self.staged("2"), update=True)
        self.assertEqual((self.live / "SKILL.md").read_text(), "skill2")
        (self.updater / "SKILL.md").write_text("local")
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("3"), update=True)
        self.assertEqual((self.updater / "SKILL.md").read_text(), "local")
        self.assertEqual(self.versions(), ["2", "2"])

    def test_second_replacement_error_restores_everything(self):
        self.install()
        stage = self.staged("2")
        original = Path.rename

        def fail(path, dest):
            if path == stage / state.UPDATER:
                raise PermissionError("in use")
            return original(path, dest)

        with patch.object(Path, "rename", fail), self.assertRaises(PermissionError):
            state.deploy(self.skills, stage, update=True)
        self.assertEqual(self.versions(), ["1", "1"])
        with self.assertRaises(FileNotFoundError):
            state.rollback(self.skills)

    def test_broken_backup_cannot_replace_current_pair(self):
        self.install()
        state.deploy(self.skills, self.staged("2"), update=True)
        backup = next(
            (self.home / "jingzhi-backups").glob("*/jingzhi-updater/SKILL.md")
        )
        backup.write_text("tampered")
        with self.assertRaises(ValueError):
            state.rollback(self.skills)
        self.assertEqual(self.versions(), ["2", "2"])

    def test_unknown_dir_lock_and_invalid_metadata(self):
        self.updater.mkdir()
        with self.assertRaises(FileExistsError):
            state.deploy(self.skills, self.staged("1"), update=False)
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("2"), update=True)
        with state.lock(self.skills), self.assertRaises(FileExistsError):
            state.deploy(self.skills, self.staged("3"), update=True)
        (self.updater / state.MANIFEST).write_text(
            json.dumps({"files": {"../bad": "x"}})
        )
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("4"), update=True)

    def test_legacy_migration_and_rollback(self):
        (self.live / "scripts").mkdir(parents=True)
        (self.live / "scripts/python.txt").write_text("python.exe")
        (self.live / "SKILL.md").write_bytes(b"legacy\r\n")
        old = {"SKILL.md": state.hashlib.sha256(b"legacy\n").hexdigest()}
        with patch.object(state, "LEGACY", old):
            state.deploy(self.skills, self.staged("2"), update=True)
            state.rollback(self.skills)
        self.assertEqual((self.live / "SKILL.md").read_bytes(), b"legacy\r\n")
        self.assertTrue((self.updater / "SKILL.md").is_file())

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_directory_junction(self):
        import _winapi

        self.install()
        external = self.home / "outside"
        external.mkdir()
        junction = self.live / "local"
        _winapi.CreateJunction(str(external), str(junction))
        self.addCleanup(junction.rmdir)
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("2"), update=True)
        self.assertEqual(self.versions(), ["1", "1"])

    def test_prevent_local_case_collision(self):
        self.install()
        (self.live / "local.TXT").write_text("settings")
        stage = self.staged("2")
        root = stage / state.NAME
        (root / state.MANIFEST).unlink()
        (root / "local.txt").write_text("package")
        state.seal(root)
        with self.assertRaises(ValueError):
            state.deploy(self.skills, stage, update=True)
        self.assertEqual(self.versions(), ["1", "1"])

    def test_previous_version_with_local_edits(self):
        self.live.mkdir()
        (self.live / "SKILL.md").write_bytes(b"user edits")
        old = {"SKILL.md": state.hashlib.sha256(b"original").hexdigest()}
        with patch.object(state, "LEGACY", old), self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("2"), update=True)
        self.assertEqual((self.live / "SKILL.md").read_bytes(), b"user edits")

    def test_corrupted_manifest_hashes_not_allowed(self):
        self.install()
        path = self.live / state.MANIFEST
        data = json.loads(path.read_text())
        data["files"]["../outside"] = "x"
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("2"), update=True)
        self.assertEqual(self.versions(), ["1", "1"])

    def test_repair_preserves_last_working_restore_point(self):
        self.install()
        state.deploy(self.skills, self.staged("2"), update=True)
        (self.live / "SKILL.md").unlink()
        state.deploy(self.skills, self.staged("3"), update=True)
        backups = self.home / "jingzhi-backups"
        self.assertEqual(len(list(backups.glob("*/complete.json"))), 1)
        self.assertEqual(
            len(list(backups.glob("*/jingzhi-listing-workbuddy/VERSION"))), 2
        )
        state.rollback(self.skills)
        self.assertEqual(self.versions(), ["1", "1"])

    def test_block_manual_downgrade_but_allow_restore(self):
        state.deploy(self.skills, self.staged("1.2.9"), update=False)
        state.deploy(self.skills, self.staged("1.2.10"), update=True)
        with self.assertRaises(ValueError):
            state.deploy(self.skills, self.staged("1.2.8"), update=True)
        self.assertEqual(self.versions(), ["1.2.10", "1.2.10"])
        state.rollback(self.skills)
        self.assertEqual(self.versions(), ["1.2.9", "1.2.9"])
