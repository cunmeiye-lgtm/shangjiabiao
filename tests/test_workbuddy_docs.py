"""Check the actual documentation shipped with the Windows skill."""

import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/jingzhi-listing-workbuddy"
SPEC = importlib.util.spec_from_file_location(
    "workbuddy_docs", SKILL / "scripts/workbuddy_docs.py"
)
DOCS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DOCS)


def read(path):
    return path.read_text(encoding="utf-8")


class WorkBuddyDocsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs = {"GUIDE.md": ROOT / "SKILL.md"}
        inputs.update({p.name: p for p in (ROOT / "references").glob("*.md")})
        inputs["editor-routing.md"] = SKILL / "references/editor-routing.md"
        cls.docs = {
            name: DOCS.render(read(path), name) for name, path in inputs.items()
        }
        cls.docs["SKILL.md"] = read(SKILL / "SKILL.md.in")

    def test_local_instructions_and_links(self):
        forbidden = re.compile(
            r"codex|artifact|node_modules|\bnode\b|workspace_dependencies|\.mjs|"
            r"spreadsheets|python scripts/|replace_input|fallback_output|"
            r"三阶段|--finish|原地改业务表|明确要求覆盖|junction|quick_validate",
            re.I,
        )
        for name, page in self.docs.items():
            with self.subTest(name=name):
                self.assertNotRegex(page, forbidden)
                self.assertEqual(page.count("```") % 2, 0)
                for link in re.findall(r"\]\(([^)]+\.md)(?:#[^)]*)?\)", page):
                    self.assertIn(Path(link).name, self.docs)

    def test_entry_and_commands(self):
        for word in (
            "python.txt",
            "-Encoding UTF8",
            "& $py -I -B -X utf8 $bridge doctor",
            "ConvertFrom-Json",
            "$rt.core",
            "editor-routing.md",
            "preview.json",
        ):
            self.assertIn(word, self.docs["SKILL.md"])
        for page, command in [
            ("allocation-config", "allocate plan"),
            ("ready-images", "ready_book prepare"),
            ("ready-images", "ready_book verify"),
            ("history-and-versions", "listing_state register"),
            ("business-rules", "business"),
            ("workbook-io", "book"),
        ]:
            self.assertIn(
                "& $py -I -B -X utf8 $bridge " + command, self.docs[page + ".md"]
            )

    def test_workbook_contract(self):
        io = self.docs["workbook-io.md"]
        for word in (
            "lxml",
            "openpyxl",
            "preview.json",
            "公式",
            "工作表",
            "全新",
            "变更与核验失效",
        ):
            self.assertIn(word, io)
        for name in ("history-and-versions.md", "workbook-io.md"):
            for key in (
                "native_verified",
                "native_sha256",
                "workbuddy-native",
                "verification.json",
                "uploaded",
            ):
                self.assertIn(key, self.docs[name])
        jobs = [
            json.loads(block) for block in re.findall(r"```json\n(.*?)```", io, re.S)
        ]
        self.assertEqual([j["operation"] for j in jobs], ["batch", "patch"])
        self.assertIn("expected", jobs[1]["changes"][0])

    def test_windows_line_endings(self):
        source = read(ROOT / "references/allocation-config.md")
        page = DOCS.render(source.replace("\n", "\r\n"), "allocation-config.md")
        self.assertEqual(page.replace("\r\n", "\n"), self.docs["allocation-config.md"])

    def test_common_rules_survive(self):
        for name, word in [
            ("GUIDE", "头图"),
            ("GUIDE", "tiktok-indonesia.md"),
            ("GUIDE", "SKU名称"),
            ("history-and-versions", "--parent-sha256"),
            ("allocation-config", "verify_ready"),
            ("tiktok-indonesia", "不能用来直接生成印尼任务"),
            ("verification", "太极误写八卦"),
        ]:
            self.assertIn(word, self.docs[name + ".md"])
        for name in ("store-identity.md", "psd-template-requirements.md"):
            self.assertEqual(self.docs[name], read(ROOT / "references" / name))
        self.assertEqual(
            self.docs["editor-routing.md"], read(SKILL / "references/editor-routing.md")
        )
        self.assertTrue(self.docs["GUIDE.md"].startswith("# 精制"))
