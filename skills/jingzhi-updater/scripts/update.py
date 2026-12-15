"""Manage only the two Jingzhi WorkBuddy skills from their fixed upstream."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from zipfile import BadZipFile, ZipFile

REMOTE = "https://github.com/cunmeiye-lgtm/shangjiabiao.git"
ZIP_URL = "https://codeload.github.com/cunmeiye-lgtm/shangjiabiao/zip/refs/heads/main"
ROOT = "shangjiabiao-main"
UPDATER = "jingzhi-updater"
SKILL = "jingzhi-listing-workbuddy"
LIMIT = 16 * 1024 * 1024
EXPANDED_LIMIT = 48 * 1024 * 1024
PYTHON = [sys.executable, "-I", "-B", "-X", "utf8"]


def git_archive(git, tmp):
    # A bare clone avoids running checkout filters or materializing symlinks.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_SSL_NO_VERIFY", "GIT_COMMON_DIR"):
        env.pop(key, None)
    repo = tmp / "src.git"

    def run(*args):
        return subprocess.run(
            [
                git,
                "-c",
                "http.sslVerify=true",
                "-c",
                "http.followRedirects=false",
                "-c",
                "protocol.allow=never",
                "-c",
                "protocol.https.allow=always",
                "-c",
                f"core.hooksPath={tmp / 'no-hooks'}",
                *args,
            ],
            cwd=tmp,
            env=env,
            timeout=90,
            check=True,
            capture_output=True,
        ).stdout

    if run("ls-remote", "--get-url", REMOTE).strip() != REMOTE.encode():
        raise ValueError("Git 更改了仓库地址，已停止。")
    run(
        "clone",
        "--bare",
        "--depth=1",
        "--no-tags",
        "--single-branch",
        "--branch",
        "main",
        "--template=",
        REMOTE,
        repo,
    )
    return io.BytesIO(
        run(
            "-C",
            repo,
            "archive",
            "--format=zip",
            f"--prefix={ROOT}/",
            "refs/heads/main",
        )
    )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_archive():
    with urllib.request.build_opener(NoRedirect()).open(ZIP_URL, timeout=45) as resp:
        if resp.geturl() != ZIP_URL:
            raise ValueError("下载地址发生变化，已停止。")
        return io.BytesIO(resp.read(LIMIT + 1))


def checked_path(item):
    parts = item.filename.removesuffix("/").split("/")
    kind = stat.S_IFMT(item.external_attr >> 16)
    invalid = (
        item.filename != item.orig_filename
        or parts[0] != ROOT
        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
        or item.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )
    if invalid or any(
        p in ("", ".", "..")
        or p.endswith((" ", "."))
        or re.search(r'[\\:*?"<>|\x00-\x1f]', p)
        or PureWindowsPath(p).is_reserved()
        for p in parts
    ):
        raise ValueError("更新包含无效文件名或链接。")
    return Path(*parts)


def unpack(data, tmp):
    if data.getbuffer().nbytes > LIMIT:
        raise ValueError("下载文件超过上限。")
    seen, total = set(), 0
    with ZipFile(data) as z:
        for item in z.infolist():
            dst = tmp / checked_path(item)
            key = str(dst).casefold()
            total += item.file_size
            if key in seen or len(seen) >= 2048 or total > EXPANDED_LIMIT:
                raise ValueError("更新包重复或超出限制。")
            seen.add(key)
            if not item.is_dir():
                dst.parent.mkdir(parents=True, exist_ok=True)
                with dst.open("xb") as stream:
                    stream.write(z.read(item))
    repo = tmp / ROOT
    if not all(
        (repo / f).is_file()
        for f in (
            "VERSION",
            "scripts/install_workbuddy.py",
            "skills/jingzhi-updater/SKILL.md.in",
        )
    ):
        raise ValueError("更新包缺少版本、安装器或更新技能。")
    return repo


def find_git():
    # Windows executable lookup may search the active project before PATH.
    cwd = Path.cwd().resolve()
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip().strip('"'))
        if not folder.is_absolute():
            continue
        try:
            folder = folder.resolve(strict=True)
            if folder == cwd:
                continue
            git = (folder / "git.exe").resolve(strict=True)
            if git.parent != cwd and git.is_file():
                return git
        except (OSError, RuntimeError, ValueError):
            continue  # Missing, invalid or inaccessible PATH entry.
    return None


def download(tmp):
    git = find_git()
    try:
        if git:
            try:
                return unpack(git_archive(git, tmp), tmp)
            except (subprocess.SubprocessError, OSError):
                # Keep any partial Git download separate from the fallback.
                tmp = tmp / "zip"
        return unpack(https_archive(), tmp)
    except (OSError, BadZipFile, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            "获取精制更新失败，请检查 GitHub 网络与仓库读取权限。"
        ) from exc


def version(path):
    text = path.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", text):
        raise ValueError("版本号应采用主版本.次版本.修订号。")
    return tuple(int(x) for x in text.split("."))


def rollback(home, tmp):
    helper = "scripts/wb_install_state.py"
    installed = home / UPDATER
    state = json.loads(
        (installed / ".jingzhi-manifest.json").read_text(encoding="utf-8")
    )
    payload = (installed / helper).read_bytes()
    if hashlib.sha256(payload).hexdigest() != state["files"][helper]:
        raise ValueError("本机回滚组件与安装记录不一致，未执行。")
    local = tmp / "wb_install_state.py"
    local.write_bytes(payload)
    subprocess.run([*PYTHON, local, "--rollback"], cwd=tmp, check=True)


def perform(action, home, tmp):
    if action == "rollback":
        return rollback(home, tmp)
    repo = download(tmp)
    latest = version(repo / "VERSION")
    local = []
    for name in (SKILL, UPDATER):
        path = home / name / "VERSION"
        current = version(path) if path.is_file() else (0, 0, 0)
        local.append(current)
        label = ".".join(map(str, current)) if path.is_file() else "无版本记录"
        print(f"{name} 本机 {label}")
    print("GitHub main " + ".".join(map(str, latest)), flush=True)
    if max(local) > latest:
        raise ValueError("远端版本较低，已拒绝降级。若需恢复，请使用 rollback。")
    if min(local) == latest and action != "repair":
        print("精制技能已是最新版。")
    elif action == "check":
        print("有更新可用，可执行 update。未修改技能。")
    else:
        subprocess.run(
            [*PYTHON, repo / "scripts/install_workbuddy.py", "--update"],
            check=True,
            cwd=repo,
        )


def main(args):
    parser = argparse.ArgumentParser(description="精制 WorkBuddy 双技能更新")
    parser.add_argument("action", choices=("check", "update", "repair", "rollback"))
    action = parser.parse_args(args).action
    with tempfile.TemporaryDirectory(prefix="jingzhi-update-") as t:
        perform(action, Path.home() / ".workbuddy/skills", Path(t))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        raise SystemExit(f"精制技能操作未完成。{error}") from None
