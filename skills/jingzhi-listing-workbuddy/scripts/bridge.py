"""Isolated command dispatcher for the installed Windows WorkBuddy skill."""

import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
CORE = BASE / "core"
VENDOR = BASE / "vendor"


def initialize():
    if sys.version_info < (3, 11):
        raise RuntimeError("需要 Python 3.11 或更高版本。")
    for directory, required in [
        (CORE, ("GUIDE.md",)),
        (
            CORE / "references",
            (
                "allocation-config",
                "business-rules",
                "ready-images",
                "history-and-versions",
                "psd-template-requirements",
                "store-identity",
                "template-profiles",
                "verification",
                "tiktok-indonesia",
                "workbook-io",
                "editor-routing",
            ),
        ),
        (
            CORE / "scripts",
            (
                "listing_state.py",
                "preserve_xlsx.py",
                "materials.py",
                "template_cache.py",
                "allocate.py",
                "business.py",
                "ready_images.py",
                "ready_book.py",
            ),
        ),
    ]:
        for filename in required:
            path = directory / filename
            if not path.suffix:
                path = path.with_suffix(".md")
            if not path.is_file():
                raise FileNotFoundError(path)
    sys.path[:0] = [str(BASE / "scripts"), str(CORE / "scripts"), str(VENDOR)]
    import native_book
    import listing_state

    # This process alone consumes native receipts, including via business.check_titles.
    listing_state._verification = native_book.verify_receipt
    return native_book


def doctor(engine):
    from PIL import Image, ImageOps
    from lxml import etree
    import openpyxl
    import et_xmlfile

    if not all([ImageOps, et_xmlfile, etree, Image]):
        raise ImportError("缺少本地图片或表格依赖。")
    print(
        json.dumps(
            dict(
                engine=engine,
                python=sys.executable,
                core=str(CORE),
                vendor=str(VENDOR),
                openpyxl=openpyxl.__version__,
                pillow=Image.__version__,
                lxml=etree.LXML_VERSION,
            )
        )
    )


def main(args):
    native = initialize()
    mode, *options = args or ["doctor"]
    if mode == "doctor" and not options:
        doctor(native.ENGINE)
    elif mode == "book" and len(options) == 2:
        import listing_state

        job = listing_state._json(Path(options[0]).read_bytes())
        report = native.build(job, Path(options[1]))
        print(json.dumps(report, ensure_ascii=False))
    elif mode == "listing_state":
        import listing_state

        return listing_state.main(options)
    elif mode in ("allocate", "business", "ready_book"):
        import importlib

        module = importlib.import_module(mode)
        sys.argv = [module.__file__, *options]
        return module.main()
    else:
        raise ValueError(
            "doctor | allocate ... | business ... | ready_book ... | listing_state ... | book JOB NEW_LOCAL_SCRATCH"
        )


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (ValueError, OSError, ImportError, RuntimeError, KeyError) as error:
        raise SystemExit(f"WorkBuddy 精制技能未完成 — {error}") from None
