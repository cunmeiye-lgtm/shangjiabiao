"""Install fresh Codex listing skills and authenticate their read-only pricing service."""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"jingzhi-listing": ROOT}


def _regular(path):
    mode = path.lstat()
    if (
        path.is_symlink()
        or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"拒绝链接或重定向目录 {path}")


def _files(source):
    _regular(source)
    for name in ("SKILL.md", "VERSION", "README.md"):
        if (source / name).is_file():
            _regular(source / name)
            yield Path(name)
    for area, extensions in (
        ("agents", {".yaml"}),
        ("scripts", {".py", ".mjs"}),
        ("references", {".md"}),
    ):
        folder = source / area
        if folder.exists():
            _regular(folder)
            for path in folder.iterdir():
                if path.suffix in extensions and path.name != "install_codex.py":
                    _regular(path)
                    yield path.relative_to(source)


def _install(source, dest):
    files = list(_files(source))
    if not {Path("SKILL.md"), Path("scripts/pricing_api.py")} <= set(files):
        raise ValueError("技能源文件不完整")
    if dest.exists():
        _regular(dest)
        for rel in files:
            path = dest / rel
            if not path.is_file():
                raise FileExistsError(f"保留现有技能，先核对版本与本机改动 {dest}")
            _regular(path.parent)
            _regular(path)
            if path.read_bytes().replace(b"\r\n", b"\n") != (
                source / rel
            ).read_bytes().replace(b"\r\n", b"\n"):
                raise FileExistsError(f"已安装的技能有差异，未覆盖 {path}")
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / dest.name
        for rel in files:
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / rel, stage / rel)
        stage.rename(dest)


def main():
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
    if not home.is_absolute():
        raise ValueError("CODEX_HOME 必须是绝对路径")
    skills = home / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    _regular(skills)
    for name, source in PACKAGES.items():
        _install(source, skills / name)
    failed = False
    for name in PACKAGES:
        script = skills / name / "scripts/pricing_api.py"
        print(f"{name} 已安装，正在验证报价。", flush=True)
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", script, "--setup"],
                timeout=50,
            )
            failed = failed or result.returncode != 0
        except (subprocess.TimeoutExpired, OSError):
            failed = True
    if failed:
        print(
            "技能已安装，报价验证未全部通过。请检查内网和 NAS 权限后重试。",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        raise SystemExit(f"安装未完成。{exc}") from None
