"""WorkBuddy adapter for an existing Windows installation of jingzhi-listing."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import _winapi

CODEX = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
CORE = Path(__file__).resolve().parents[1] / "core"
SCRIPTS = CORE / "scripts"


def run(*args):
    subprocess.run(
        [str(a) for a in args],
        check=True,
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "PYTHONPATH": "",
            "NODE_OPTIONS": "",
        },
    )


def runtime():
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    query = (
        "Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' | "
        "Sort-Object { [version]$_.Version } -Descending | Select-Object -ExpandProperty InstallLocation"
    )
    packages = subprocess.check_output(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", query], text=True
    ).splitlines()
    docs = CODEX / "plugins/cache/openai-primary-runtime/spreadsheets"
    for package in packages:
        dep = Path(package) / "dependencies"
        rt = {
            "python": dep / "python/python.exe",
            "node": dep / "node/bin/node.exe",
            "modules": dep / "node/node_modules",
        }
        if (
            all(p.exists() for p in rt.values())
            and (rt["modules"] / "@oai/artifact-tool").is_dir()
        ):
            break
    else:
        raise FileNotFoundError(
            "未发现完整的 Codex 本地表格运行环境。请检查 Codex 桌面端运行时。"
        )
    candidates = [
        p
        for p in docs.glob("*/skills/spreadsheets")
        if all(part.isdigit() for part in p.parents[1].name.split("."))
    ]
    if not candidates:
        raise FileNotFoundError("缺少本机 Spreadsheets 技能。")
    rt["docs"] = max(
        candidates, key=lambda p: tuple(map(int, p.parents[1].name.split(".")))
    )
    rt["core"] = CORE
    for f in [
        CORE / "GUIDE.md",
        SCRIPTS / "materials.py",
        SCRIPTS / "template_cache.py",
        rt["docs"] / "SKILL.md",
        SCRIPTS / "allocate.py",
        SCRIPTS / "business.py",
        SCRIPTS / "listing_state.py",
        SCRIPTS / "workbook.mjs",
        SCRIPTS / "preserve_xlsx.py",
        rt["docs"] / "container_tools/check_formulas.py",
        rt["docs"] / "container_tools/check_worksheet_order.py",
    ]:
        if not f.is_file():
            raise FileNotFoundError(f)
    return rt


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def safe_job(job):
    src = Path(job.get("source", ""))
    out = Path(job.get("output", ""))
    if (
        not src.is_absolute()
        or not out.is_absolute()
        or job.get("replace_input")
        or src.resolve() == out.resolve()
        or out.suffix.lower() != ".xlsx"
    ):
        raise ValueError("这里只支持绝对路径和另存为新 XLSX，不会覆盖原件。")
    if out.exists():
        raise FileExistsError(out)
    return out


def check_report(report, out):
    if (
        report.get("artifact_verified") is not True
        or not sha(out) == report["sha256"] == report["artifact_sha256"]
    ):
        raise ValueError("最终文件与回读核验不符，请检查任务目录。")


def book(rt, cfg, work):
    job = json.loads(cfg.read_text(encoding="utf-8-sig"))
    out = safe_job(job)
    src = Path(job["source"])
    digest = sha(src)
    if job.get("source_sha256", digest) != digest:
        raise ValueError("源表版本已变化，请重新核验。")
    if not work.is_absolute() or work.exists():
        raise ValueError("请指定全新、独立的本地暂存目录绝对路径。")
    if (
        work.resolve().anchor.lower()
        != Path(os.environ["TEMP"]).resolve().anchor.lower()
    ):
        raise ValueError("暂存目录请放在本机 TEMP 所在盘。")
    work.mkdir(parents=True, exist_ok=False)
    frozen = work / "checked-job.json"
    with frozen.open("x", encoding="utf-8") as f:
        json.dump({**job, "source_sha256": digest}, f, ensure_ascii=False)
    link = work / "node_modules"
    _winapi.CreateJunction(str(rt["modules"]), str(link))
    try:
        cmd = [
            rt["node"],
            SCRIPTS / "workbook.mjs",
            frozen,
            "--work-dir",
            work,
            "--python",
            rt["python"],
        ]
        run(*cmd)
        prepared = json.loads((work / "prepared.json").read_text(encoding="utf-8-sig"))
        if prepared["source_sha256"] != digest or sha(src) != digest:
            raise ValueError("制表期间源表版本已变化。")
        run(
            rt["python"],
            SCRIPTS / "preserve_xlsx.py",
            "--finish",
            work / "prepared.json",
        )
        run(*cmd, "--verify")
        for tool in ["check_formulas.py", "check_worksheet_order.py"]:
            run(rt["python"], rt["docs"] / "container_tools" / tool, out)
        check_report(
            json.loads((work / "verification.json").read_text(encoding="utf-8-sig")),
            out,
        )
        print("已回读核验", out, sha(out))
    finally:
        if link.is_junction() and link.resolve() == rt["modules"].resolve():
            link.rmdir()


def dispatch(rt, args):
    mode = args[0] if args else "doctor"
    if mode == "doctor":
        run(
            rt["python"],
            "-I",
            "-B",
            "-c",
            'import PIL,openpyxl,lxml.etree,_winapi,pathlib; assert hasattr(pathlib.Path,"is_junction") and hasattr(_winapi,"CreateJunction"),"Runtime Python 3.12+ required"',
        )
        run(
            rt["node"],
            "-e",
            "const r = require('node:module').createRequire(process.argv[1]);"
            "const url = require('node:url').pathToFileURL(r.resolve('@oai/artifact-tool'));"
            "import(url.href).then(m => {if (!m.SpreadsheetFile || !m.FileBlob) "
            "throw Error('Missing Artifact Tool exports');});",
            rt["modules"].parent / "package.json",
        )
        print(json.dumps(rt, default=str))
    elif mode in ("allocate", "business", "listing_state"):
        run(rt["python"], "-B", "-X", "utf8", SCRIPTS / (mode + ".py"), *args[1:])
    elif mode == "book" and len(args) == 3:
        book(rt, Path(args[1]).resolve(), Path(args[2]))
    else:
        raise ValueError(
            "doctor | allocate ... | business ... | listing_state ... | book JOB_JSON NEW_WORK_DIR"
        )


if __name__ == "__main__":
    dispatch(runtime(), sys.argv[1:])
