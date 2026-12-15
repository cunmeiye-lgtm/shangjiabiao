"""Exercise the updater in isolation; no network or actual installations."""

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1] / "skills/jingzhi-updater/scripts/update.py"
)
spec = importlib.util.spec_from_file_location("jingzhi_update", SCRIPT)
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)


def archive(version="1.1.0", extra=()):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("shangjiabiao-main/", b"")
        z.writestr("shangjiabiao-main/VERSION", version)
        z.writestr("shangjiabiao-main/scripts/install_workbuddy.py", b"")
        z.writestr("shangjiabiao-main/skills/jingzhi-updater/SKILL.md.in", b"")
        for entry in extra:
            z.writestr(entry, "abc")
    buf.seek(0)
    return buf


def test_help_no_install_needed():
    res = subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "--help"], capture_output=True
    )
    assert res.returncode == 0 and b"rollback" in res.stdout


@pytest.mark.parametrize(
    "bad",
    [
        "other/VERSION",
        "../escaped",
        "shangjiabiao-main/../escape",
        "shangjiabiao-main/aux.txt",
        "shangjiabiao-main/foo:bar",
        "shangjiabiao-main/dir\\child",
        "shangjiabiao-main/version",
        "shangjiabiao-main/fake. /foo",
    ],
)
def test_archive_rejects_bad_paths(tmp_path, bad):
    # The Windows zip writer normalizes backslashes even for a hostile test fixture.
    data = archive(extra=[bad.replace("\\", "!")])
    data = io.BytesIO(data.getvalue().replace(b"dir!child", b"dir\\child"))
    with pytest.raises(ValueError):
        up.unpack(data, tmp_path)
    assert not (tmp_path / "escape").exists()


def test_special_and_large_entries(tmp_path, monkeypatch):
    symlink = ZipInfo("shangjiabiao-main/link")
    symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError):
        up.unpack(archive(extra=[symlink]), tmp_path)
    monkeypatch.setattr(up, "EXPANDED_LIMIT", 1)
    with pytest.raises(ValueError):
        up.unpack(archive(), tmp_path)
    monkeypatch.setattr(up, "LIMIT", 10)
    with pytest.raises(ValueError, match="下载文件"):
        up.unpack(archive(), tmp_path)


def test_incomplete_and_malformed_release(tmp_path):
    empty = io.BytesIO()
    with ZipFile(empty, "w"):
        pass
    with pytest.raises(ValueError, match="缺少"):
        up.unpack(empty, tmp_path)
    repo = up.unpack(archive("1.1.0 extra"), tmp_path)
    with pytest.raises(ValueError, match="版本号"):
        up.version(repo / "VERSION")


def test_https_enforces_fixed_origin(monkeypatch):
    class Endpoint:
        url = up.ZIP_URL

        def open(self, url, timeout):
            assert url == up.ZIP_URL and timeout > 0
            response = archive()
            response.geturl = lambda: self.url
            return response

    endpoint = Endpoint()
    monkeypatch.setattr(up.urllib.request, "build_opener", lambda _: endpoint)
    assert ZipFile(up.https_archive()).testzip() is None
    endpoint.url = "https://other.invalid/untrusted"
    with pytest.raises(ValueError):
        up.https_archive()


def test_git_source_is_fixed(monkeypatch, tmp_path):
    seen = []

    def git(args, **kw):
        seen.append(args)
        assert kw["env"]["GIT_TERMINAL_PROMPT"] == "0"
        if "--get-url" in args:
            return subprocess.CompletedProcess(
                args, 0, stdout=(up.REMOTE + "\n").encode()
            )
        if "archive" in args:
            return subprocess.CompletedProcess(args, 0, stdout=archive().getvalue())
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", git)
    data = up.git_archive("git", tmp_path)
    assert up.REMOTE in seen[1] and "main" in seen[1] and "--bare" in seen[1]
    assert ZipFile(data).testzip() is None


def test_git_rewrite_rejected(monkeypatch, tmp_path):
    def git(*a, **kw):
        return subprocess.CompletedProcess(
            [], 0, stdout=b"https://bad.invalid/untrusted"
        )

    monkeypatch.setattr(subprocess, "run", git)
    with pytest.raises(ValueError):
        up.git_archive("git", tmp_path)


def test_git_search_never_uses_current_or_relative_paths(tmp_path, monkeypatch):
    cwd = tmp_path / "workspace"
    trusted = tmp_path / "Git bin"
    for folder in (cwd, cwd / "rel", trusted):
        folder.mkdir()
        (folder / "git.exe").touch()
    monkeypatch.chdir(cwd)
    unsafe = os.pathsep.join(("", ".", "rel", str(cwd), str(cwd / "rel" / "..")))
    monkeypatch.setenv("PATH", unsafe)
    assert up.find_git() is None
    monkeypatch.setattr(up, "https_archive", archive)
    monkeypatch.setattr(up, "git_archive", lambda *_: pytest.fail("unsafe Git"))
    assert (up.download(tmp_path / "zip") / "VERSION").is_file()
    monkeypatch.setenv("PATH", unsafe + os.pathsep + f'"{trusted}"')
    assert up.find_git() == (trusted / "git.exe").resolve()


def test_archive_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(up, "find_git", lambda: tmp_path / "git.exe")

    def fail(*a, **kw):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(up, "git_archive", fail)
    monkeypatch.setattr(up, "https_archive", archive)
    repo = up.download(tmp_path)
    assert (repo / "VERSION").read_text() == "1.1.0"
    monkeypatch.setattr(up, "find_git", lambda: None)
    monkeypatch.setattr(up, "https_archive", fail)
    with pytest.raises(RuntimeError):
        up.download(tmp_path / "offline")


@pytest.fixture
def installed(tmp_path, monkeypatch):
    home = tmp_path / "客户 目录"
    monkeypatch.setattr(Path, "home", lambda: home)
    skills = home / ".workbuddy/skills"
    for name in ("jingzhi-updater", "jingzhi-listing-workbuddy"):
        root = skills / name
        (root / "scripts").mkdir(parents=True)
        (root / "VERSION").write_text("1.1.0")
    root = skills / "jingzhi-updater"
    helper = root / "scripts/wb_install_state.py"
    helper.write_bytes(b"")
    manifest = {
        "files": {"scripts/wb_install_state.py": hashlib.sha256(b"").hexdigest()}
    }
    (root / ".jingzhi-manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(up, "download", lambda tmp: up.unpack(archive(), tmp))
    return root


@pytest.mark.parametrize("cmd", ["update", "check"])
def test_already_current_does_not_reinstall(installed, monkeypatch, cmd):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("should not install")
    )
    up.main([cmd])


def test_update_comparison_install_and_no_downgrade(installed, monkeypatch):
    calls = []

    def launch(args, **kwargs):
        assert Path(args[-2]).is_file() and kwargs["check"]
        calls.append(args)

    monkeypatch.setattr(subprocess, "run", launch)
    monkeypatch.setattr(up, "download", lambda tmp: up.unpack(archive("1.10.0"), tmp))
    up.main(["check"])
    assert not calls
    up.main(["update"])
    assert calls[-1][-1] == "--update"
    monkeypatch.setattr(up, "download", lambda tmp: up.unpack(archive("1.0.9"), tmp))
    with pytest.raises(ValueError):
        up.main(["update"])
    assert len(calls) == 1


def test_repair_and_rollback_offline(installed, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: calls.append(args))
    up.main(["repair"])
    assert calls[-1][-1] == "--update"
    monkeypatch.setattr(
        up, "download", lambda tmp: pytest.fail("rollback needs no network")
    )
    up.main(["rollback"])
    assert calls[-1][-1] == "--rollback"
    (installed / "scripts/wb_install_state.py").write_text("modified")
    with pytest.raises(ValueError):
        up.main(["rollback"])
    assert len(calls) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows WorkBuddy installer")
def test_pair_upgrade_end_to_end(tmp_path, monkeypatch):
    repo = SCRIPT.parents[3]
    home = tmp_path / "临时 用户"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PRICING_CERT",str(tmp_path/"missing.crt"))
    monkeypatch.setenv("PRICING_TOKEN","invalid-offline-fixture")
    if Path.home() != home:
        pytest.fail("Isolated user profile not active")
    preflight = [*up.PYTHON, repo / "scripts/install_workbuddy.py", "--probe"]
    if subprocess.run(preflight).returncode:
        pytest.skip("Requires standalone Python with all WorkBuddy dependencies")
    skills = home / ".workbuddy/skills"
    older = tmp_path / "v1"
    for area in ("scripts", "skills", "references"):
        shutil.copytree(
            repo / area, older / area, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copyfile(repo / "SKILL.md", older / "SKILL.md")
    (older / "VERSION").write_text("1.0.0")
    monkeypatch.setattr(up, "download", lambda _: older)
    up.main(["update"])
    live = skills / up.UPDATER / "scripts/update.py"
    assert live.read_bytes() == SCRIPT.read_bytes()
    monkeypatch.setattr(up, "download", lambda _: repo)
    up.main(["check"])
    personal = skills / up.SKILL / "personal.txt"
    personal.write_bytes(b"keep")
    up.main(["update"])
    assert up.version(skills / up.SKILL / "VERSION") == up.version(repo / "VERSION")
    subprocess.run([*up.PYTHON, live, "rollback"], check=True, cwd=home)
    assert personal.read_bytes() == b"keep"
    for name in (up.UPDATER, up.SKILL):
        assert up.version(skills / name / "VERSION") == (1, 0, 0)
