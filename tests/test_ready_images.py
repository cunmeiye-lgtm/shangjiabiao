"""Ready-to-upload image layout, immutable inputs and safe resume."""

import base64
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ready_images as ready  # noqa: E402

# Static PNG test fixture. Business images are never generated or re-encoded.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture
def job(tmp_path):
    f = tmp_path / "input" / "photo.PNG"
    f.parent.mkdir()
    f.write_bytes(PNG)
    return dict(
        root=str(tmp_path / "out"),
        brand="No Brand",
        model="Varian Herbal",
        main=[str(f)],
        detail=[str(f)],
        sku=[str(f)],
        white=str(f),
    )


def base(job):
    return Path(job["root"]) / job["brand"] / job["model"]


def existing(job):
    return {key: job[key] for key in ("root", "brand", "model")}


def test_plan_copy_reuse_and_resumption(job):
    plan = ready.validate(job)
    json.dumps(plan)
    assert not Path(job["root"]).exists()
    assert plan["warnings"] == []
    assert plan["counts"] == {"main": 1, "detail": 1, "sku": 1, "white": 1}
    assert plan == ready.validate(job, copy=True)
    assert plan == ready.validate(job, copy=True)
    expected = {
        "主图/images/主图_01.png",
        "详情/images/详情_01.png",
        "sku/images/sku_01.png",
        "白底/白底.png",
    }
    assert {
        x.relative_to(base(job)).as_posix() for x in base(job).rglob("*.png")
    } == expected
    result = ready.validate(existing(job), copy=True)
    assert result["counts"] == plan["counts"]
    for entry in result["files"]:
        assert Path(entry["destination"]).read_bytes() == PNG
        assert entry["sha256"] == hashlib.sha256(PNG).hexdigest()
        assert entry["width"] == entry["height"] == 1


def test_pdd_names(job):
    ready.validate({**job, "brand": "无", "model": "无"}, copy=True)
    assert (Path(job["root"]) / "无/无/白底/白底.png").is_file()


def test_duplicates(job, tmp_path):
    duplicate = tmp_path / "same.png"
    duplicate.write_bytes(PNG + b"trailing data")
    repeated = [job["white"], str(duplicate)]
    with pytest.raises(ValueError, match="重复"):
        ready.validate({**job, "main": repeated}, copy=True)
    assert not base(job).exists()
    result = ready.validate({**job, "detail": repeated, "sku": repeated})
    assert len(result["warnings"]) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"root": "relative"},
        {"brand": ".."},
        {"model": "中文/child"},
        {"model": "LPT1"},
        {"brand": " "},
        {"model": "name:stream"},
        {"model": "CON .ext"},
        {"root": r"\\?\C:\example"},
        {"white": None},
        {"white": "relative.png"},
        {"extra": 1},
        {"sku": []},
        {"main": "photo.png"},
        {"detail": [0]},
    ],
)
def test_bad_input(job, change):
    with pytest.raises(ValueError):
        ready.validate({**job, **change}, copy=True)
    assert not base(job).exists()


def test_missing_or_invalid_source(job, tmp_path):
    with pytest.raises(ValueError):
        ready.validate({**existing(job), "main": job["main"]})
    for name, content in (("a.gif", PNG), ("b.jpg", PNG), ("c.png", b"bad")):
        f = tmp_path / name
        f.write_bytes(content)
        with pytest.raises((ValueError, OSError)):
            ready.validate({**job, "white": str(f)}, copy=True)
    with pytest.raises((ValueError, OSError)):
        ready.validate(existing(job))
    assert not base(job).exists()


def test_late_collision_blocks_before_first_write(job):
    conflict = base(job) / "白底/白底.png"
    conflict.parent.mkdir(parents=True)
    conflict.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        ready.validate(job, copy=True)
    assert conflict.read_bytes() == b"original"
    assert not (base(job) / "主图").exists()


@pytest.mark.parametrize(
    "bad",
    [
        "主图/images/主图_1.png",
        "主图/images/主图_01.jpg",
        "主图/images/主图_03.png",
        "主图/images/something.txt",
        "sku/sku_01.png",
        "白底/images/白底.png",
        "白底/白底_01.png",
        "详情/images/详情_02.gif",
    ],
)
def test_extra_or_non_contiguous_rejected(job, bad):
    ready.validate(job, copy=True)
    p = base(job) / bad
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(PNG)
    for source in (job, existing(job)):
        with pytest.raises((ValueError, FileExistsError)):
            ready.validate(source, copy=True)


def test_no_overlap_or_traversal(job):
    ready.validate(job, copy=True)
    for p in (
        base(job) / "白底/白底.png",
        Path(job["white"]).parent / "../input/photo.PNG",
    ):
        with pytest.raises(ValueError):
            ready.validate({**job, "white": str(p)}, copy=True)


def test_wrong_case_in_existing_sku_name(job):
    item = base(job) / "sku/images/SKU_01.png"
    item.parent.mkdir(parents=True)
    item.write_bytes(PNG)
    with pytest.raises(ValueError):
        ready.validate(job, copy=True)


def test_recheck_changed_copy(job, monkeypatch):
    original = ready.copy_one

    def change(item):
        original(item)
        Path(item["destination"]).write_bytes(b"changed")

    monkeypatch.setattr(ready, "copy_one", change)
    with pytest.raises(ValueError, match="哈希"):
        ready.validate(job, copy=True)


def test_recheck_unexpected_file(job, monkeypatch):
    original = ready.copy_one

    def extra(item):
        original(item)
        Path(item["destination"]).with_name("unexpected.png").write_bytes(PNG)

    monkeypatch.setattr(ready, "copy_one", extra)
    with pytest.raises(ValueError, match="变化"):
        ready.validate(job, copy=True)


def test_copy_must_be_boolean(job):
    with pytest.raises(ValueError):
        ready.validate(job, copy="false")
    assert not base(job).exists()


def test_reparse_point(job, tmp_path):
    dst = tmp_path / "outside"
    dst.mkdir()
    try:
        Path(job["root"]).symlink_to(dst, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        import _winapi

        _winapi.CreateJunction(str(dst), job["root"])
    try:
        with pytest.raises(ValueError):
            ready.validate(job, copy=True)
        assert not list(dst.iterdir())
    finally:
        link = Path(job["root"])
        link.unlink() if link.is_symlink() else link.rmdir()
