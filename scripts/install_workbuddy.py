"""Build and verify the standalone WorkBuddy skill in a staging directory."""

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "jingzhi-listing-workbuddy"
SCRIPTS = (
    "allocate.py",
    "business.py",
    "listing_state.py",
    "materials.py",
    "preserve_xlsx.py",
    "template_cache.py",
)
REFERENCES = (
    "allocation-config.md",
    "business-rules.md",
    "history-and-versions.md",
    "psd-template-requirements.md",
    "store-identity.md",
    "template-profiles.md",
    "tiktok-indonesia.md",
    "verification.md",
    "workbook-io.md",
)
WHEELS = ("lxml==6.2.1", "Pillow==13.0.0", "openpyxl==3.1.5", "et-xmlfile==2.0.0")
PYTHON = (sys.executable, "-I", "-B", "-X", "utf8")
NEEDS_WHEELS = 10


def dependencies_ready():
    try:
        import et_xmlfile
        import openpyxl
        from lxml import etree
        from PIL import Image

        return all((et_xmlfile, openpyxl, etree, Image))
    except (ImportError, OSError, RuntimeError, ValueError):
        return False


def probe():
    """Exit 0 for a ready interpreter, 10 for a pip fallback, or 1 to skip."""
    if sys.version_info < (3, 11):
        return 1
    for base in [sys.executable, sys.base_prefix]:
        for location in (Path(base), Path(base).resolve()):
            if any(
                part.casefold() == ".codex"
                or part.casefold().startswith("openai.codex")
                for part in location.parts
            ):
                return 1
    if dependencies_ready():
        return 0
    return NEEDS_WHEELS if importlib.util.find_spec("pip") else 1


def render_docs(adapter, core):
    spec = importlib.util.spec_from_file_location(
        "workbuddy_docs", adapter / "scripts/workbuddy_docs.py"
    )
    docs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(docs)
    references = ROOT / "references"
    sources = {references / name for name in REFERENCES} | set(references.glob("*.md"))
    for src in [ROOT / "SKILL.md", *sorted(sources)]:
        out = core / ("GUIDE.md" if src.parent == ROOT else f"references/{src.name}")
        text = docs.render(src.read_text(encoding="utf-8-sig"), out.name)
        out.write_text(text, encoding="utf-8")


def assemble(stage):
    adapter = ROOT / "skills" / NAME
    for folder in ("scripts", "core/scripts", "core/references"):
        (stage / folder).mkdir(parents=True)
    shutil.copyfile(adapter / "SKILL.md.in", stage / "SKILL.md")
    for name in ("bridge.py", "native_book.py"):
        shutil.copyfile(adapter / "scripts" / name, stage / "scripts" / name)
    (stage / "scripts/python.txt").write_text(sys.executable, encoding="utf-8")
    for name in SCRIPTS:
        shutil.copyfile(ROOT / "scripts" / name, stage / "core/scripts" / name)
    render_docs(adapter, stage / "core")
    shutil.copyfile(
        adapter / "references/editor-routing.md",
        stage / "core/references/editor-routing.md",
    )


def check(stage):
    status = subprocess.run([*PYTHON, Path(__file__).absolute(), "--probe"]).returncode
    if status == NEEDS_WHEELS:
        subprocess.run(
            [
                *PYTHON,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--only-binary=:all:",
                "--no-deps",
                "--no-compile",
                "--target",
                stage / "vendor",
                *WHEELS,
            ],
            check=True,
        )
    elif status:
        raise RuntimeError("请安装带 pip 的 Python 3.11 或更高版本。")
    cmd = [*PYTHON, stage / "scripts/bridge.py"]
    subprocess.run([*cmd, "doctor"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([*cmd, "allocate", "--help"], check=True, stdout=subprocess.DEVNULL)


def install(target):
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"已存在同名目录或文件，未覆盖。请先核对并备份 {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage outside the scanner's skills directory. Windows rename refuses an existing target.
    with tempfile.TemporaryDirectory(
        dir=target.parent.parent, prefix=".jingzhi-"
    ) as tmp:
        stage = Path(tmp) / NAME
        assemble(stage)
        check(stage)
        stage.rename(target)


def main():
    if sys.platform != "win32":
        raise SystemExit("此安装器仅支持 Windows。")
    if sys.argv[1:] == ["--probe"]:
        raise SystemExit(probe())
    if sys.argv[1:] == ["--check"]:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / NAME
            assemble(stage)
            check(stage)
        print("安装预检通过。未写入 WorkBuddy 技能目录。")
    elif len(sys.argv) == 1:
        target = Path.home() / ".workbuddy/skills" / NAME
        install(target)
        print(f"安装及自检通过。请在 WorkBuddy 新会话中使用 {NAME}。目录 {target}")
    else:
        raise SystemExit("Usage: install-workbuddy.cmd [--check]")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"安装失败。{error}") from error
