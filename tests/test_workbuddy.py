"""WorkBuddy packaging tests. All installed files live in a temporary profile."""

import json
import importlib.util
import zipfile
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


installer = load_module("install_workbuddy", ROOT / "scripts/install_workbuddy.py")


class WorkBuddyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "新电脑 模拟 [1]"
        self.dest = self.root / ".workbuddy/skills/jingzhi-listing-workbuddy"

    def test_package(self):
        with patch.object(installer, "check") as doctor:
            installer.install(self.dest)
        doctor.assert_called_once()
        self.assertEqual(list(self.dest.rglob("SKILL.md")), [self.dest / "SKILL.md"])
        guide = (self.dest / "core/GUIDE.md").read_text(encoding="utf8")
        self.assertIn("tiktok-indonesia.md", guide)
        self.assertNotIn("load_workspace_dependencies", guide)
        for path in [
            *ROOT.glob("scripts/*.py"),
            *ROOT.glob("scripts/*.mjs"),
            *ROOT.glob("references/*.md"),
        ]:
            if path.name == "install_workbuddy.py":
                continue
            out = self.dest / "core" / path.relative_to(ROOT)
            self.assertEqual(path.read_bytes(), out.read_bytes())
        self.assertEqual(
            {p.suffix for p in self.dest.rglob("*") if p.is_file()},
            {".py", ".mjs", ".md"},
        )

    def test_existing_install_or_empty_folder_protected(self):
        self.dest.mkdir(parents=True)
        for populated in [False, True]:
            if populated:
                (self.dest / "SKILL.md").write_bytes(b"custom")
            with self.assertRaises(FileExistsError):
                installer.install(self.dest)
            self.assertEqual(
                [f.read_bytes() for f in self.dest.iterdir()],
                [b"custom"] if populated else [],
            )

    def test_failed_check_leaves_no_skill(self):
        with patch.object(
            installer, "check", side_effect=RuntimeError("doctor failed")
        ):
            with self.assertRaises(RuntimeError):
                installer.install(self.dest)
        self.assertFalse(self.dest.exists())

    def test_missing_source(self):
        with patch.object(installer, "ROOT", self.root):
            with self.assertRaises(FileNotFoundError):
                installer.install(self.dest)
        self.assertFalse(self.dest.exists())

    @unittest.skipUnless(os.name == "nt", "Windows command launcher")
    def test_invalid_argument(self):
        result = subprocess.run(
            [str(ROOT / "install-workbuddy.cmd"), "--check", "extra"]
        )
        self.assertEqual(result.returncode, 2)

    def test_cli(self):
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(installer, "check"),
            patch.object(Path, "home", return_value=self.root),
        ):
            with patch.object(sys, "argv", ["setup", "--check"]):
                installer.main()
                self.assertFalse(self.dest.exists())
            with patch.object(sys, "argv", ["setup"]):
                installer.main()
                self.assertTrue(self.dest.is_dir())

    @unittest.skipUnless(os.name == "nt", "Windows adapter")
    def test_guards(self):
        bridge = load_bridge()
        src = self.root / "a.xlsx"
        for job in (
            {},
            {"source": str(src), "output": str(src)},
            {"source": str(src), "output": "relative.xlsx"},
        ):
            with self.assertRaises(ValueError):
                bridge.safe_job(job)
        with self.assertRaises(ValueError):
            bridge.check_report({"artifact_verified": False}, src)
        with self.assertRaises(ValueError):
            bridge.dispatch({}, ["unknown"])
        with patch.object(bridge, "run") as run:
            bridge.dispatch({"python": "python"}, ["allocate", "plan", "settings.json"])
            self.assertEqual(
                run.call_args.args[-3:],
                (bridge.SCRIPTS / "allocate.py", "plan", "settings.json"),
            )

    @unittest.skipUnless(
        os.name == "nt" and os.getenv("WB_INTEGRATION") == "1", "Windows Codex runtime"
    )
    def test_remote_install_and_book(self):
        from test_preserve_xlsx import fixture

        installer.install(self.dest)
        entry = self.dest / "scripts/bridge.py"
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(entry)]
        for mode in ("allocate", "business", "listing_state"):
            subprocess.run(
                [*cmd, mode, "--help"],
                check=True,
                cwd=self.root,
                stdout=subprocess.DEVNULL,
            )
        src = self.root / "sample.xlsx"
        # The tiny preservation fixture lacks the calculation flags required by Spreadsheets.
        seed = self.root / "seed.xlsx"
        fixture(seed)
        with zipfile.ZipFile(seed) as raw, zipfile.ZipFile(src, "x") as ready:
            for name in raw.namelist():
                data = raw.read(name)
                if name == "xl/workbook.xml":
                    data = data.replace(
                        b"</workbook>",
                        b'<calcPr calcMode="autoNoTable" iterate="1"/></workbook>',
                    )
                ready.writestr(name, data)
        original = src.read_bytes()
        out = self.root / "result.xlsx"
        job = dict(
            source=str(src),
            output=str(out),
            operation="patch",
            headers={"SPU": ["编号", "保存草稿箱", "说明"]},
            changes=[dict(sheet="SPU", cell="B2", expected=0, value=1)],
        )
        cfg = self.root / "job.json"
        cfg.write_text(json.dumps(job), encoding="utf8")
        work = self.root / "scratch"
        bridge = load_bridge()
        with (
            patch.object(bridge, "CORE", self.dest / "core"),
            patch.object(bridge, "SCRIPTS", self.dest / "core/scripts"),
        ):
            rt = bridge.runtime()
            bridge.dispatch(rt, ["doctor"])
            bridge.dispatch(rt, ["book", str(cfg), str(work)])
            with self.assertRaises(FileExistsError):
                bridge.dispatch(rt, ["book", str(cfg), str(work)])
        self.assertEqual(original, src.read_bytes())
        self.assertTrue(out.is_file())
        self.assertFalse((work / "node_modules").exists())
        self.assertTrue(
            json.loads((work / "verification.json").read_text(encoding="utf8"))[
                "artifact_verified"
            ]
        )


def load_bridge():
    path = ROOT / "skills" / installer.NAME / "scripts/bridge.py"
    return load_module("bridge", path)
