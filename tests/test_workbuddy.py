"""WorkBuddy packaging tests. All installed files live in a temporary profile."""

import json
import io
from contextlib import redirect_stdout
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
        self.assertTrue((self.dest / "core/scripts/pricing_api.py").is_file())
        self.assertIn(r"Join-Path $rt.core 'scripts\pricing_api.py'", (self.dest / "core/references/tiktok-indonesia.md").read_text("utf8"))
        self.assertNotIn("load_workspace_dependencies", guide)
        for file in installer.SCRIPTS:
            path = ROOT / "scripts" / file
            out = self.dest / "core" / path.relative_to(ROOT)
            self.assertEqual(path.read_bytes(), out.read_bytes())
        metadata = {self.dest / name for name in ("VERSION", ".jingzhi-manifest.json")}
        self.assertTrue(all(p.is_file() for p in metadata))
        self.assertEqual(
            {
                p.suffix
                for p in self.dest.rglob("*")
                if p.is_file() and p not in metadata
            },
            {".py", ".md", ".txt"},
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

    @patch.object(installer,"setup_pricing")
    def test_cli(self,setup_pricing):
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(installer, "check"),
            patch.object(Path, "home", return_value=self.root),
        ):
            with patch.object(sys, "argv", ["setup", "--check"]):
                installer.main()
                self.assertFalse(self.dest.exists())
                setup_pricing.assert_not_called()
            with patch.object(sys, "argv", ["setup"]):
                installer.main()
                self.assertTrue(self.dest.is_dir())
                setup_pricing.assert_called_once_with(self.dest)

    def test_bridge_routing(self):
        installer.assemble(self.dest)
        src = ROOT / "skills" / installer.NAME / "scripts/bridge.py"
        bridge = load_module("bridge", src)
        with self.assertRaises(FileNotFoundError):
            bridge.initialize()
        with (
            patch.object(sys, "version_info", (3, 10)),
            self.assertRaises(RuntimeError),
        ):
            bridge.initialize()
        bridge.BASE = self.dest
        bridge.CORE = self.dest / "core"
        bridge.VENDOR = self.dest / "vendor"
        with (
            patch.dict(sys.modules),
            patch.object(sys, "path", sys.path.copy()),
            patch.object(sys, "argv", []),
        ):
            for name in (
                "native_book",
                "listing_state",
                "allocate",
                "business",
                "ready_book",
            ):
                sys.modules.pop(name, None)
            output = io.StringIO()
            with redirect_stdout(output):
                bridge.main(["doctor"])
            self.assertEqual(
                json.loads(output.getvalue())["engine"], "workbuddy-native"
            )
            for mode in ("allocate", "business", "listing_state", "ready_book"):
                with (
                    self.assertRaises(SystemExit) as result,
                    redirect_stdout(io.StringIO()),
                ):
                    bridge.main([mode, "--help"])
                self.assertEqual(result.exception.code, 0)
            with self.assertRaises(ValueError):
                bridge.main(["unknown"])
            config = self.root / "job.json"
            config.write_text("{}", encoding="utf8")
            with self.assertRaises(ValueError):
                bridge.main(["book", str(config), str(self.root / "output")])

    def test_without_desktop(self):
        with patch.object(installer, "check"):
            installer.install(self.dest)
        cmd = [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(self.dest / "scripts/bridge.py"),
        ]

        def cli(*args, fail=False):
            result = subprocess.run(
                [*cmd, *map(str, args)],
                cwd=self.root,
                env={
                    **os.environ,
                    "CODEX_HOME": str(self.root / "absent"),
                    "PATH": "",
                    "NODE_OPTIONS": "--not-a-real-option",
                },
                capture_output=True,
                encoding="utf8",
            )
            self.assertEqual(result.returncode != 0, fail, result.stderr)
            return result.stdout

        rt = json.loads(cli("doctor"))
        self.assertEqual(rt["engine"], "workbuddy-native")
        for mode in ("allocate", "business", "listing_state", "ready_book"):
            self.assertIn("usage", cli(mode, "--help"))
        from test_listing_state import xlsx

        src = self.root / "src.xlsx"
        xlsx(src, [("S123", "独立版测试图案", "初始", 1)])
        out = self.root / "result.xlsx"
        cfg = self.root / "config.json"
        job = dict(
            source=str(src),
            output=str(out),
            operation="patch",
            headers={"SPU": ["店铺Uid*", "标题*", "价格", "链接序号"]},
            changes=[dict(sheet="SPU", cell="C2", expected="初始", value=9.87)],
        )
        cfg.write_text(json.dumps(job), encoding="utf8")
        work = self.root / "scratch"
        cli("book", cfg, work)
        cli("book", cfg, work, fail=True)
        receipt = work / "verification.json"
        data = json.loads(receipt.read_text(encoding="utf8"))
        self.assertTrue(data["native_verified"])
        self.assertNotIn("artifact_verified", data)
        args = [
            "--state",
            self.root / "ledger.json",
            "--store-uid",
            "S123",
            "--batch-id",
            "simple",
        ]
        cli(
            "listing_state",
            "register",
            *args,
            "--workbook",
            out,
            "--verification",
            receipt,
        )
        self.assertIn(data["sha256"], cli("listing_state", "resolve", *args))
        out.write_bytes(out.read_bytes() + b"drift")
        cli("listing_state", "resolve", *args, fail=True)


class NativeTests(unittest.TestCase):
    def setUp(self):
        from test_preserve_xlsx import fixture

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.src = self.tmp / "source.xlsx"
        self.out = self.tmp / "output.xlsx"
        self.work = self.tmp / "work"
        fixture(self.src)
        self.job = dict(
            source=str(self.src),
            output=str(self.out),
            operation="patch",
            headers={"SPU": ["编号", "保存草稿箱", "说明"]},
            changes=[dict(sheet="SPU", cell="B2", expected=0, value=True)],
        )
        self.native = load_module(
            "native_book", ROOT / "skills" / installer.NAME / "scripts/native_book.py"
        )

    def execute(self, **overrides):
        return self.native.build({**self.job, **overrides}, self.work)

    def test_patch(self):
        original = self.src.read_bytes()
        report = self.execute(previews=[dict(sheet="SPU", range="A1:C3")])
        self.assertEqual(self.src.read_bytes(), original)
        self.assertEqual(report["changed_cells"], 1)
        self.assertTrue((self.work / "preview.json").is_file())
        with zipfile.ZipFile(self.out) as book:
            self.assertIn(b"<f>A2+1</f>", book.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(
                book.read("customXml/item1.xml"), b"<notes>keep verbatim</notes>"
            )
        with self.assertRaises(FileExistsError):
            self.execute()

    def test_batch(self):
        import openpyxl

        rows = [
            [1, 0, "00003"],
            [2, False, " 中文 "],
            [3, None, "contoh"],
            [4, True, 3.65],
        ]
        report = self.execute(
            operation="batch", sheets={"SPU": dict(rows=rows, seed_rows=[2])}
        )
        self.assertEqual(report["changed_cells"], 12)
        book = openpyxl.load_workbook(self.out, read_only=True)
        try:
            self.assertEqual(list(book["SPU"].values)[1:], list(map(tuple, rows)))
        finally:
            book.close()

    def test_source_guard(self):
        for updates in [
            dict(output=str(self.src)),
            dict(output="relative.xlsx"),
            dict(source_sha256="bad"),
            dict(replace_input=True),
        ]:
            with self.assertRaises(ValueError):
                self.execute(**updates)
        self.assertFalse(self.out.exists())

    def test_bad_values(self):
        for i, value in enumerate(["=1+1", ["bad"], float("nan")]):
            self.work = self.tmp / f"fail{i}"
            with self.assertRaises(ValueError):
                self.execute(changes=[dict(sheet="SPU", cell="B2", value=value)])
            self.assertFalse(self.out.exists())
            self.assertFalse((self.work / "verification.json").exists())

    def test_receipt_binding(self):
        import listing_state

        report = self.execute()
        receipt = self.work / "verification.json"
        with self.assertRaises(ValueError):
            listing_state._verification(receipt, self.out, report["sha256"])
        with self.assertRaises(ValueError):
            self.native.verify_receipt(receipt, self.out, "0" * 64)
        receipt.write_text(
            json.dumps({**report, "native_verified": False}), encoding="utf8"
        )
        with self.assertRaises(ValueError):
            self.native.verify_receipt(receipt, self.out, report["sha256"])

    def test_readback_failure_never_publishes(self):
        with patch.object(self.native, "readback", side_effect=ValueError("changed")):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.execute()
        self.assertFalse(self.out.exists())
        self.assertFalse((self.work / "verification.json").exists())

    def test_error_cache_blocks_output(self):
        seed = self.tmp / "error.xlsx"
        with zipfile.ZipFile(self.src) as known, zipfile.ZipFile(seed, "x") as dest:
            for entry in known.namelist():
                data = known.read(entry).replace(
                    b'<c r="A3"><f>A2+1</f><v>2</v></c>',
                    b'<c r="A3" t="e"><f>1/0</f><v>#DIV/0!</v></c>',
                )
                dest.writestr(entry, data)
        with self.assertRaisesRegex(ValueError, "公式"):
            self.execute(source=str(seed))
        self.assertFalse(self.out.exists())

    def test_drift_after_prepare(self):
        prepare = self.native.native.prepare

        def changed(job, work):
            record = prepare(job, work)
            self.src.write_bytes(b"modified")
            return record

        with patch.object(self.native.native, "prepare", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "快照"):
                self.execute()
        self.assertFalse(self.out.exists())
