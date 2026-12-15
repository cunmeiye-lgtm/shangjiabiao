"""WorkBuddy-only XLSX editing. Keep template XML, verify with a second reader."""

import copy
import io
import json
from pathlib import Path
import zipfile

from lxml import etree as XML
import openpyxl
from openpyxl.utils import range_boundaries

import listing_state as state
import preserve_xlsx as native

ENGINE = "workbuddy-native"


def verify_receipt(path, workbook, digest):
    raw, receipt_hash = state._read(path)
    info = state._json(raw)
    if not (
        isinstance(info, dict)
        and info.get("engine") == ENGINE
        and info.get("native_verified") is True
        and info.get("sha256") == info.get("native_sha256") == digest
        and info.get("preserved_other_zip_parts") is True
        and info.get("uploaded") is False
        and info.get("operation") in ("batch", "patch")
        and type(info.get("changed_cells")) is int
        and info["changed_cells"] > 0
        and state._path(info.get("output")) == state._path(workbook)
    ):
        raise state.ListingStateError("独立版核验记录与工作簿或哈希不符。")
    return receipt_hash


def validate_paths(job, work):
    src, out = Path(job.get("source", "")), Path(job.get("output", ""))
    if (
        not src.is_absolute()
        or not out.is_absolute()
        or src.resolve() == out.resolve()
        or out.suffix.lower() != ".xlsx"
        or job.get("replace_input")
        or job.get("fallback_output")
    ):
        raise ValueError("请用绝对路径另存为新的 .xlsx 文件，不能覆盖原表。")
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    if (
        not work.is_absolute()
        or work.exists()
        or work.is_symlink()
        or work.resolve().drive.startswith("\\\\")
    ):
        raise ValueError("请使用全新的本地临时目录绝对路径。")
    if out.resolve().is_relative_to(work.resolve()) or work.resolve().is_relative_to(
        out.resolve()
    ):
        raise ValueError("工作表与暂存目录须分开。")
    digest = native.sha256(src)
    if job.get("source_sha256", digest) != digest:
        raise ValueError("源表版本发生变化。")
    return digest


def unchanged(prepared, digest):
    if prepared["source_sha256"] != digest or any(
        native.sha256(prepared[k]) != digest for k in ("source", "snapshot")
    ):
        raise ValueError("制表期间源表或快照发生变化。")


def patched_parts(job, parts, names, strings):
    sheets = native.validate_changes(job, parts, names, strings)
    expected = {name: {} for name in sheets}
    for edit in native.changes_for(job):
        expected[edit["sheet"]][edit["cell"]] = edit["value"]
    edits = {}
    for name, (root, _) in sheets.items():
        payload = native.edit_sheet(job, name, copy.deepcopy(root), expected[name])
        native.verify_rebuilt(job, name, root, payload, expected[name])
        edits[names[name]] = payload
    return edits, expected


def assemble(job):
    parts, names, strings = native.package(job["snapshot"])
    edits, expected = patched_parts(job, parts, names, strings)
    buffer = io.BytesIO()
    with zipfile.ZipFile(job["snapshot"]) as old, zipfile.ZipFile(buffer, "w") as new:
        for member in old.infolist():
            new.writestr(
                copy.copy(member), edits.get(member.filename, parts[member.filename])
            )
    with zipfile.ZipFile(buffer) as result:
        if set(result.namelist()) != set(parts):
            raise ValueError("工作簿内部文件清单变化。")
        for member, data in parts.items():
            actual = result.read(member)
            if actual != edits.get(member, data):
                raise ValueError(f"工作簿内部文件异常 {member}")
            if member in names.values():
                root = XML.fromstring(actual)
                if root.find("s:sheetData/s:row/s:c[@t='e']", native.N) is not None:
                    raise ValueError(f"工作表存在错误值或公式缓存错误 {member}")
    return buffer.getvalue(), list(names), expected


def compare_cells(book, expected):
    for name, cells in expected.items():
        remaining = dict(cells)
        sheet = book[name]
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            for cell in row:
                ref = getattr(cell, "coordinate", None)
                if ref not in remaining:
                    continue
                value = remaining.pop(ref)
                if (
                    cell.data_type in ("f", "e")
                    or cell.value != value
                    or isinstance(value, bool) != isinstance(cell.value, bool)
                ):
                    raise ValueError(f"独立回读结果不符 {name}!{ref}")
        if remaining:
            raise ValueError(f"缺少目标单元格 {name}!{next(iter(remaining))}")


def samples(book, previews, expected):
    ranges = previews or [{"sheet": name, "range": "A1:F5"} for name in expected]
    result = []
    for spec in ranges:
        sheet, area = spec["sheet"], spec["range"]
        left, top, right, bottom = range_boundaries(area)
        if (
            None in (left, top, right, bottom)
            or not 1 <= top <= bottom <= 1048576
            or not 1 <= left <= right <= 16384
            or (bottom - top + 1) * (right - left + 1) > 10000
        ):
            raise ValueError(f"预览范围无效或过大 {area}")
        rows = book[sheet].iter_rows(
            min_row=top, max_row=bottom, min_col=left, max_col=right, values_only=True
        )
        result.append({"sheet": sheet, "range": area, "rows": list(rows)})
    return result


def readback(source, order, expected, previews=None):
    book = openpyxl.load_workbook(
        source, read_only=True, data_only=False, keep_links=False
    )
    try:
        if book.sheetnames != order:
            raise ValueError("工作表顺序或名称变化。")
        compare_cells(book, expected)
        if previews is not None:
            return samples(book, previews, expected)
    finally:
        book.close()


def save_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(
            data, stream, ensure_ascii=False, default=str, allow_nan=False, indent=2
        )


def build(job, work):
    digest = validate_paths(job, work)
    work.mkdir(parents=True, exist_ok=False)
    prepared = native.prepare(job, work)
    unchanged(prepared, digest)
    payload, order, expected = assemble(prepared)
    previews = readback(io.BytesIO(payload), order, expected, job.get("previews") or [])
    save_json(work / "preview.json", previews)
    unchanged(prepared, digest)
    output = native.publish(prepared, payload)
    data, sha = state._read(output)
    if data != payload:
        raise ValueError("成品与已核验的内容不一致。")
    readback(io.BytesIO(data), order, expected)
    unchanged(prepared, digest)
    if native.sha256(output) != sha:
        raise ValueError("回读过程中成品已变化。")
    report = dict(
        engine=ENGINE,
        native_verified=True,
        sha256=sha,
        native_sha256=sha,
        source_sha256=digest,
        output=str(output),
        operation=job["operation"],
        uploaded=False,
        changed_cells=sum(len(v) for v in expected.values()),
        preserved_other_zip_parts=True,
        sheet_order=order,
        error_cells=0,
    )
    receipt = work / "verification.json"
    save_json(receipt, report)
    verify_receipt(receipt, output, sha)
    return report
