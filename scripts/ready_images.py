"""Jingzhi mode 1. Check finished images, then copy existing bytes exclusively."""

from pathlib import Path
import re
import stat

from materials import copy_one, file_sha256, inventory_paths, safe_name

_LABELS = {"main": "主图", "detail": "详情", "sku": "sku", "white": "白底"}
_BASE = {"root", "brand", "model"}
_EXT = {".jpg", ".jpeg", ".png"}
_IGNORED = {"thumbs.db", "desktop.ini", ".ds_store"}


def _segment(name):
    safe_name(name)
    stem = name.split(".", 1)[0].rstrip()
    if re.fullmatch(
        r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem, re.I
    ):
        raise ValueError(f"Windows 保留名 {name!r}")
    return name


def _absolute(raw):
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"必须提供绝对路径，收到 {raw!r}")
    clean = raw.replace("/", "\\")
    path = Path(raw)
    if clean.startswith(("\\\\?\\", "\\\\.\\")) or not path.is_absolute():
        raise ValueError(f"不支持的路径 {raw!r}")
    if "." in clean.split("\\") or ".." in clean.split("\\"):
        raise ValueError(f"路径不能包含跳转段 {raw!r}")
    for part in path.parts[1:]:
        _segment(part)
    return path


def _plain(path):
    try:
        data = path.lstat()
    except FileNotFoundError:
        return False
    attrs = getattr(data, "st_file_attributes", 0)
    if stat.S_ISLNK(data.st_mode) or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"不允许链接或重解析点 {path}")
    return True


def _check_chain(path, inspected):
    for part in (*reversed(path.parents), path):
        if part not in inspected:
            _plain(part)
            inspected.add(part)


def _scan(directory, prefix=Path()):
    """Only walk the four exact branches. Reject stale files and unexpected nests."""
    allowed = set(_LABELS.values()) if not prefix.parts else {"images"}
    seen = set()
    if not _plain(directory):
        return seen
    for item in directory.iterdir():
        _plain(item)
        rel = prefix / item.name
        if item.is_dir():
            is_root = not prefix.parts
            is_section = len(prefix.parts) == 1 and prefix.name != "白底"
            if not (is_root or is_section) or item.name not in allowed:
                raise ValueError(f"目录层级不符 {item}")
            seen.update(_scan(item, rel))
        elif item.name.casefold() not in _IGNORED:
            if item.suffix.lower() not in _EXT or not item.is_file():
                raise ValueError(f"只接受 PNG 或 JPEG 图片 {item}")
            seen.add(rel)
    return seen


def _folder(label):
    return Path(label) if label == "白底" else Path(label) / "images"


def _filename(label, index, extension):
    stem = label if label == "白底" else f"{label}_{index:02d}"
    return _folder(label) / (stem + extension)


def _reuse(directory, found):
    slots = []
    for role, label in _LABELS.items():
        matches = sorted(
            (rel for rel in found if rel.parent == _folder(label)),
            key=lambda p: (len(p.stem), p.stem),
        )
        if not matches or (role == "white" and len(matches) != 1):
            raise ValueError(f"缺图或白底数量异常 {directory / label}")
        for n, rel in enumerate(matches, 1):
            if rel.name != _filename(label, n, rel.suffix).name:
                raise ValueError(f"文件名错误或序号不连续 {directory / rel}")
            slots.append((role, n, rel, directory / rel))
    return slots


def _inputs(group, root):
    slots, checked = [], set()
    for role, label in _LABELS.items():
        inputs = [group[role]] if role == "white" else group[role]
        if not isinstance(inputs, list) or not inputs:
            raise ValueError(f"{label} 需要非空路径列表")
        for n, raw in enumerate(inputs, 1):
            path = _absolute(raw)
            _check_chain(path, checked)
            ext = path.suffix.lower()
            if ext not in _EXT or not path.is_file():
                raise ValueError(f"缺少 PNG 或 JPEG {path}")
            if path.resolve().is_relative_to(root):
                raise ValueError(f"输入图不能放在输出根目录内 {path}")
            rel = _filename(label, n, ".jpg" if ext == ".jpeg" else ext)
            slots.append((role, n, rel, path))
    return slots


def _inspect(directory, slots, found):
    # Windows Path equality is case insensitive. The importer requires lowercase sku.
    extra = {str(p) for p in found} - {str(rel) for _, _, rel, _ in slots}
    if extra:
        raise ValueError(f"成品目录存在计划外图片 {directory / min(extra)}")
    inventory = inventory_paths([str(p) for _, _, _, p in slots])
    metadata = {item["source"]: item for item in inventory["images"]}
    counts = dict.fromkeys(_LABELS, 0)
    files, warnings, used = [], [], {}
    for role, n, rel, source in slots:
        target = directory / rel
        info = metadata[str(source)]
        key = (role, info["pixel_sha256"])
        if key in used:
            message = f"{_LABELS[role]}像素重复 {used[key]} 和 {source}"
            if role == "main":
                raise ValueError(message)
            warnings.append(message)
        used[key] = source
        if rel in found and file_sha256(target) != info["sha256"]:
            raise FileExistsError(f"目标文件不同，已保留原文件 {target}")
        files.append(
            dict(
                info,
                role=role,
                index=n,
                relative=rel.as_posix(),
                destination=str(target),
            )
        )
        counts[role] += 1
    return dict(counts=counts, files=files, warnings=warnings)


def _publish(directory, items):
    for item in items:
        _check_chain(Path(item["source"]), set())
        _check_chain(Path(item["destination"]), set())
        copy_one(item)
    _check_chain(directory, set())
    if {x.as_posix() for x in _scan(directory)} != {x["relative"] for x in items}:
        raise ValueError(f"成品目录在复制期间变化 {directory}")
    for item in items:
        if file_sha256(item["destination"]) != item["sha256"]:
            raise ValueError(f"成品哈希不符 {item['destination']}")


def validate(group, *, copy=False):
    """Return a stable JSON manifest. Existing-only groups are always read-only."""
    if not isinstance(group, dict) or set(group) not in (_BASE, _BASE.union(_LABELS)):
        raise ValueError(
            "必须填写 root、brand、model，原图清单必须同时含 main、detail、sku、white"
        )
    if type(copy) is not bool:
        raise ValueError("copy 必须为布尔值")
    root = _absolute(group["root"])
    directory = root / _segment(group["brand"]) / _segment(group["model"])
    _check_chain(directory, set())
    directory = directory.resolve()
    found = _scan(directory)
    reuse = set(group) == _BASE
    slots = _reuse(directory, found) if reuse else _inputs(group, root.resolve())
    report = _inspect(directory, slots, found)
    if copy and not reuse:
        _publish(directory, report["files"])
    return report
