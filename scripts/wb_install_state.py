"""Local-only WorkBuddy installation transactions; never execute code in a backup."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time
import uuid

NAME = "jingzhi-listing-workbuddy"
UPDATER = "jingzhi-updater"
NAMES = (NAME, UPDATER)
MANIFEST = ".jingzhi-manifest.json"
# Assembled from the standalone release aba29b4, normalized to LF for Git and ZIP.
LEGACY = {
    "core/GUIDE.md": "aa68e465ddc32410765a9b587de93678049d272dd9dcb558eb632843a95fb14d",
    "core/references/allocation-config.md": "de84062f3f72bfa1a5bb5d9908884650cd1eac946233a31cca1b44339af3f8cc",
    "core/references/business-rules.md": "34884de72c265ccc38723b28983032913c701684913400cca7e20b709f15e2d2",
    "core/references/editor-routing.md": "f45e017806b8a6c54b08b8e96bb54054ff705f5b333152cd490cad0a4bb3e195",
    "core/references/history-and-versions.md": "82ce975c42244a2ba184a577896c0757558449421afe1aba5547c18829259c7a",
    "core/references/psd-template-requirements.md": "925b65052fc7dfee6e3059281b779252e65e1ab1dc15a47f1ea161150ee91cc0",
    "core/references/store-identity.md": "e907966bbadb774da2042d35a787d211561bbbdccb4bd5f3e219d778307b527b",
    "core/references/template-profiles.md": "c5f926dec89e2236ddcc694985d2af3c9a2a5cfce8e79829d0f7e5f701a03c33",
    "core/references/tiktok-indonesia.md": "fe7b14f45dc6bd8d6dc8923eb11812535cdd52c7b1d2a499d7b405c0faf84cf1",
    "core/references/verification.md": "31f4f82fad6c5558f6e7be6c887712fe1665c4573b0d918e63f68e260470dd32",
    "core/references/workbook-io.md": "a96ee678d1d81d96229d780244b7526c8640841f6945bea4fd6f6b534a96e643",
    "core/scripts/allocate.py": "236c09211a478254d697920d4bf24028f7513b5f6dc830dea1d29e7b31d8e015",
    "core/scripts/business.py": "dbc7f2c399bcc0d48b06dc676e613d07e646491e048924d331b4ef2c609fe6d6",
    "core/scripts/listing_state.py": "757d751d4d7e7b06fb7ddf68c1c2814eb58014141e6b3e53eb156c2a046df219",
    "core/scripts/materials.py": "be3cc7f35643d4657080dab48e91d1286381a07041bfb25603a94aaae82a0e5b",
    "core/scripts/preserve_xlsx.py": "5dc8f61de002445fe7afc1f4ac1f921d13ad900fedd2c2fbe62e348a636caff2",
    "core/scripts/template_cache.py": "698bef26ed88659e17e65ec090445d3807e1a911d22662b2b4fd6063bfddba9a",
    "scripts/bridge.py": "d824439647b7ddecfb39811e0cbbdab87bd5f9dc9bc44396cb4c48546464237b",
    "scripts/native_book.py": "6f59e62d1cea94444dd89c53febe8993e8d6b49dcb9580e1dc39d158a27de9c3",
    "SKILL.md": "b1d48a854466d760ab3d1f1c3686d1f71207bec09378f665c3e024397373ec5a",
}


def reject_links(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"技能路径含链接或联接，已停止 {path}")


def validate_tree(path):
    reject_links(path)
    for item in path.iterdir():
        reject_links(item)
        if item.is_dir():
            validate_tree(item)
        elif not item.is_file():
            raise ValueError(f"无法安全读取 {item}")


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    validate_tree(root)
    return {
        f.relative_to(root).as_posix(): digest(f)
        for f in root.rglob("*")
        if f.is_file()
    }


def seal(root):
    files = inventory(root)
    with (root / MANIFEST).open("x", encoding="utf-8") as stream:
        json.dump({"files": files}, stream, ensure_ascii=False, sort_keys=True)


def managed(root, actual):
    if MANIFEST not in actual:
        if root.name != NAME or not LEGACY.keys() <= actual.keys():
            raise ValueError(f"同名技能来源不明，请先核查 {root}")
        for item, expected in LEGACY.items():
            data = (root / item).read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"旧版文件有本地修改 {root / item}")
        # Previous releases registered the interpreter per machine.
        return (
            set(LEGACY)
            | {"scripts/python.txt"}
            | {path for path in actual if path.startswith("vendor/")}
        )
    data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    known = data.get("files") if isinstance(data, dict) else None
    if not isinstance(known, dict) or not {"SKILL.md", "VERSION"} <= known.keys():
        raise ValueError(f"安装清单异常，请核查 {root}")
    for path, sha in known.items():
        if (
            any(p in {"", ".", ".."} for p in path.split("/"))
            or "\\" in path
            or ":" in path
            or not isinstance(sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", sha)
        ):
            raise ValueError(f"安装清单条目异常 {root}")
    for item in actual.keys() & known.keys():
        if actual[item] != known[item]:
            raise ValueError(f"受管文件有本地修改，未覆盖 {root / item}")
    return set(known) | {MANIFEST}


def merge_personal(current, new, actual):
    """Keep local additions. During rollback the newest local copy wins."""
    custom = actual.keys() - managed(current, actual)
    package = {f.casefold() for f in managed(new, inventory(new))}
    for path in custom:
        dest = new / path
        if path.casefold() in package or dest.is_dir():
            raise ValueError(f"本地文件与目标版本冲突 {current / path}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(current / path, dest)


@contextmanager
def lock(skills):
    for part in reversed([skills, *skills.parents]):
        reject_links(part)
    skills.mkdir(parents=True, exist_ok=True)
    guard = skills.parent / ".jingzhi-install.lock"
    guard.touch(exist_ok=False)
    try:
        yield
    finally:
        guard.unlink()


def backups(skills):
    root = skills.parent / "jingzhi-backups"
    reject_links(root)
    root.mkdir(exist_ok=True)
    return root


def restorable(backup, names, previous):
    if not previous:
        return False
    # A legacy single-skill install is a valid restore point. A partial repair
    # stays on disk for inspection but cannot hide the last working pair.
    if previous.keys() != set(names) and not (
        set(previous) == {NAME} and MANIFEST not in previous[NAME]
    ):
        return False
    return all(
        managed(backup / name, files) <= files.keys()
        for name, files in previous.items()
    )


def publish(skills, stage, names, previous):
    # The only renamed directories are our exact two skill names. Keep old trees
    # outside all auto-cleaned locations, including if rollback itself fails.
    backup = backups(skills) / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
    backup.mkdir()
    moves = []
    try:
        for name in names:
            live = skills / name
            if name in previous:
                live.rename(backup / name)
                moves.append((backup / name, live))
                if inventory(backup / name) != previous[name]:
                    raise ValueError(f"更新时目录已变动 {live}")
            (stage / name).rename(live)
            moves.append((live, stage / name))
        if restorable(backup, names, previous):
            (backup / "record.tmp").write_text(json.dumps(previous), encoding="utf-8")
            (backup / "record.tmp").rename(backup / "complete.json")
    except BaseException:
        errors = []
        for source, dest in reversed(moves):
            try:
                source.rename(dest)
            except OSError as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError(f"恢复未完成，原文件保留在 {backup}。{errors}")
        raise
    if previous:
        print(f"旧版已备份至 {backup}")


def version(root):
    value = (root / "VERSION").read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", value):
        raise ValueError(f"无法识别版本号 {root}")
    return tuple(map(int, value.split(".")))


def _deploy(skills, stage, names, update, restoring=False):
    previous = {}
    for name in names:
        current = skills / name
        validate_tree(stage / name)
        incoming = None if restoring else version(stage / name)
        reject_links(current)
        if current.exists():
            if not update:
                raise FileExistsError(f"已存在，未覆盖 {current}")
            previous[name] = inventory(current)
            merge_personal(current, stage / name, previous[name])
            if (
                not restoring
                and "VERSION" in previous[name]
                and version(current) > incoming
            ):
                raise ValueError(f"拒绝降级，请使用 --rollback 回退版本 {current}")
    publish(skills, stage, names, previous)


def deploy(skills, stage, update):
    with lock(skills):
        _deploy(skills, stage, NAMES, update)


def latest(skills):
    for backup in sorted(backups(skills).iterdir(), reverse=True):
        reject_links(backup)
        marker = backup / "complete.json"
        reject_links(marker)
        if marker.is_file():
            return backup, json.loads(marker.read_text(encoding="utf-8"))
    raise FileNotFoundError("没有可恢复的完整技能备份。")


def rollback(skills):
    with lock(skills), tempfile.TemporaryDirectory(dir=skills.parent) as tmp:
        backup, record = latest(skills)
        if (
            not isinstance(record, dict)
            or not record
            or not record.keys() <= set(NAMES)
        ):
            raise ValueError("备份清单异常")
        for name, hashes in record.items():
            old = backup / name
            if inventory(old) != hashes or not (old / "SKILL.md").is_file():
                raise ValueError(f"备份不完整或已被改动 {old}")
            if not managed(old, hashes) <= hashes.keys():
                raise ValueError(f"备份缺少受管文件 {old}")
            shutil.copytree(old, Path(tmp) / name)
        _deploy(skills, Path(tmp), tuple(record), update=True, restoring=True)
        print(f"已从 {backup} 恢复。请新开会话。")


if __name__ == "__main__":
    if sys.platform != "win32" or sys.argv[1:] != ["--rollback"]:
        raise SystemExit("Usage: wb_install_state.py --rollback (Windows only)")
    try:
        rollback(Path.home() / ".workbuddy/skills")
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"恢复失败。{exc}") from None
