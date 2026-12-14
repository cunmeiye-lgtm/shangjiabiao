"""Assemble the Windows WorkBuddy skill from the same checkout as the Codex skill."""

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
    "workbook.mjs",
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


def assemble(stage):
    adapter = ROOT / "skills" / NAME
    for folder in ("scripts", "core/scripts", "core/references"):
        (stage / folder).mkdir(parents=True)
    shutil.copyfile(adapter / "SKILL.md.in", stage / "SKILL.md")
    shutil.copyfile(adapter / "scripts/bridge.py", stage / "scripts/bridge.py")
    shutil.copyfile(
        adapter / "references/editor-routing.md",
        stage / "core/references/editor-routing.md",
    )
    for directory, files in [("scripts", SCRIPTS), ("references", REFERENCES)]:
        for file in files:
            shutil.copyfile(ROOT / directory / file, stage / "core" / directory / file)
    guide = (ROOT / "SKILL.md").read_text(encoding="utf-8-sig")
    guide = guide.replace("本仓库附带的独立技能", "另行安装的独立技能")
    guide = guide.replace(
        "通过 `load_workspace_dependencies` 获取运行时",
        "通过外层 SKILL.md 的 doctor 获取运行时",
    )
    (stage / "core/GUIDE.md").write_text(guide, encoding="utf-8")


def check(stage):
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", stage / "scripts/bridge.py"]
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
    main()
