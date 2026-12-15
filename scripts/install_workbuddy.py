"""Build and verify the standalone WorkBuddy skill in a staging directory."""

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "wb_install_state", Path(__file__).with_name("wb_install_state.py")
)
state = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(state)
NAME = state.NAME
SCRIPTS = (
    "allocate.py",
    "business.py",
    "pricing_api.py",
    "listing_state.py",
    "materials.py",
    "preserve_xlsx.py",
    "ready_images.py",
    "ready_book.py",
    "template_cache.py",
)
REFERENCES = (
    "allocation-config.md",
    "business-rules.md",
    "history-and-versions.md",
    "psd-template-requirements.md",
    "ready-images.md",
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
    for command in ("allocate", "ready_book"):
        subprocess.run([*cmd, command, "--help"], check=True, stdout=subprocess.DEVNULL)


def prepare_pair(stage):
    package = stage / NAME
    assemble(package)
    check(package)
    src = ROOT / "skills" / state.UPDATER
    updater = stage / state.UPDATER
    scripts = updater / "scripts"
    scripts.mkdir(parents=True)
    shutil.copyfile(src / "SKILL.md.in", updater / "SKILL.md")
    shutil.copyfile(src / "scripts/update.py", scripts / "update.py")
    shutil.copyfile(
        ROOT / "scripts/wb_install_state.py", scripts / "wb_install_state.py"
    )
    (scripts / "python.txt").write_text(sys.executable, encoding="utf-8")
    subprocess.run(
        [*PYTHON, scripts / "update.py", "--help"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    for skill in (package, updater):
        shutil.copyfile(ROOT / "VERSION", skill / "VERSION")
        state.seal(skill)


def install(target, update=False):
    skills = target.parent
    if target.name != NAME:
        raise ValueError(f"技能目录名称应为 {NAME}")
    for part in reversed([skills, *skills.parents]):
        state.reject_links(part)
    for name in state.NAMES:
        state.reject_links(skills / name)
        if not update and (skills / name).exists():
            raise FileExistsError(
                f"已存在，未覆盖。请使用 --update 更新 {skills / name}"
            )
    skills.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=skills.parent, prefix=".jingzhi-") as tmp:
        prepare_pair(Path(tmp))
        state.deploy(skills, Path(tmp), update)


def setup_pricing(target):
    command = [*PYTHON, target / "core/scripts/pricing_api.py", "--setup"]
    try:
        status = subprocess.run(command, timeout=50).returncode
    except (OSError, subprocess.TimeoutExpired):
        status = 2
    if status:
        print("印尼报价未就绪。请检查 NAS 权限与网络后重新执行 --setup。拼多多仍可使用。",file=sys.stderr)


def main():
    if sys.platform != "win32":
        raise SystemExit("此安装器仅支持 Windows。")
    args = sys.argv[1:]
    if args == ["--probe"]:
        raise SystemExit(probe())
    skills = Path.home() / ".workbuddy/skills"
    if args == ["--check"]:
        with tempfile.TemporaryDirectory() as tmp:
            prepare_pair(Path(tmp))
        print("安装预检通过。未写入 WorkBuddy 技能目录。")
    elif args == ["--rollback"]:
        state.rollback(skills)
    elif args in ([], ["--update"]):
        install(skills / NAME, update=bool(args))
        print(f"{NAME} 和 {state.UPDATER} 安装及自检通过，请新开 WorkBuddy 会话。")
        setup_pricing(skills / NAME)
    else:
        raise SystemExit("Usage: install-workbuddy.cmd [--check|--update|--rollback]")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"安装失败。{error}") from error
