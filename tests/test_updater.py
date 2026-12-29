"""Updates from GitHub releases, against a fake GitHub: finding a newer version, downloading and
checking it, refusing anything that doesn't add up. And the tray side in the running app."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import urllib.error
from pathlib import Path

os.environ.setdefault("KEEPENGINE_HOME", os.path.join(tempfile.gettempdir(), "keepengine-test-home"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from keep_engine import updater as U  # noqa: E402

INSTALLER = b"MZ fake installer " * 5000


class _Resp(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


class FakeGitHub:
    def __init__(self, version="9.1.0", installer=INSTALLER, sha=None, status=200, extra_assets=()):
        self.version, self.installer, self.status = version, installer, status
        self.sha = sha if sha is not None else hashlib.sha256(installer).hexdigest()
        self.extra = list(extra_assets)
        self.calls = []

    def release(self):
        base = f"https://github.com/{U.REPO}/releases/download/v{self.version}/"
        name = f"UnderlayNotes-Setup-{self.version}.exe"
        return {"tag_name": f"v{self.version}", "draft": False, "prerelease": False, "body": "Nieuw: alles beter.",
                "html_url": f"https://github.com/{U.REPO}/releases/tag/v{self.version}",
                "assets": [{"name": name, "browser_download_url": base + name},
                           {"name": name + ".sha256", "browser_download_url": base + name + ".sha256"}] + self.extra}

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.calls.append(url)
        if self.status != 200:
            raise urllib.error.HTTPError(url, self.status, "x", {}, None)
        if url == U.API_LATEST:
            return _Resp(json.dumps(self.release()).encode())
        if url.endswith(".sha256"):
            return _Resp(f"{self.sha}  UnderlayNotes-Setup-{self.version}.exe\n".encode())
        if url.endswith(".exe"):
            return _Resp(self.installer)
        raise AssertionError(url)


def test_versions():
    assert U.is_newer("2.1.0", "2.0.0") and U.is_newer("v2.0.1", "2.0") and U.is_newer("10.0", "9.9.9")
    assert not U.is_newer("2.0.0", "2.0.0") and not U.is_newer("1.9", "2.0.0") and not U.is_newer("garbage", "2.0")
    assert U.parse_version("v2.3.4-beta") == (2, 3, 4)


def test_finding_and_downloading_a_release(tmp_path):
    gh = FakeGitHub()
    rel = U.latest(opener=gh)
    assert rel.version == "9.1.0" and rel.notes == "Nieuw: alles beter." and rel.installer_name.endswith("9.1.0.exe")
    seen = []
    path = U.download(rel, progress=lambda d, t: seen.append((d, t)) or True, opener=gh, folder=tmp_path,
                      require_signature=False)
    assert path.read_bytes() == INSTALLER and seen[-1] == (len(INSTALLER), len(INSTALLER))
    assert not list(tmp_path.glob("*.part"))


def test_a_tampered_download_is_thrown_away(tmp_path):
    gh = FakeGitHub(sha="0" * 64)
    rel = U.latest(opener=gh)
    with pytest.raises(U.UpdateError, match="doesn't match"):
        U.download(rel, opener=gh, folder=tmp_path, require_signature=False)
    assert not list(tmp_path.iterdir())
    gh = FakeGitHub(sha="not a hash")
    with pytest.raises(U.UpdateError, match="checksum file"):
        U.download(U.latest(opener=gh), opener=gh, folder=tmp_path, require_signature=False)


def test_unsigned_installer_refused_when_this_copy_is_signed(tmp_path):
    gh = FakeGitHub()
    with pytest.raises(U.UpdateError, match="signed"):
        U.download(U.latest(opener=gh), opener=gh, folder=tmp_path, require_signature=True)
    assert not list(tmp_path.glob("*.exe"))


def test_cancel(tmp_path):
    gh = FakeGitHub()
    with pytest.raises(U.UpdateError, match="cancelled"):
        U.download(U.latest(opener=gh), progress=lambda d, t: False, opener=gh, folder=tmp_path,
                   require_signature=False)
    assert not list(tmp_path.iterdir())


def test_only_github_over_https():
    assert U._allowed("https://github.com/x") and U._allowed("https://objects.githubusercontent.com/x")
    assert not U._allowed("http://github.com/x") and not U._allowed("https://github.com.evil.example/x")
    gh = FakeGitHub(extra_assets=[{"name": "UnderlayNotes-Setup-9.1.0.exe",
                                   "browser_download_url": "https://evil.example/x.exe"}])
    rel = U.latest(opener=gh)
    assert "evil" not in rel.installer_url
    with pytest.raises(U.UpdateError):
        U._open("https://evil.example/x.exe", opener=gh)
    # a redirect away from GitHub is stopped
    h = U._HttpsOnlyRedirects()
    with pytest.raises(U.UpdateError):
        h.redirect_request(None, None, 302, "Found", {}, "https://evil.example/x.exe")


def test_no_release_yet_and_errors():
    assert U.latest(opener=FakeGitHub(status=404)) is None
    with pytest.raises(U.UpdateError, match="error"):
        U.latest(opener=FakeGitHub(status=500))
    assert not U.installed_with_installer()          # a dev run is never "installed"
    assert U.hold_running_mutex() is None or sys.platform == "win32"


SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1]); sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    home = os.environ["KEEPENGINE_HOME"]
    import test_updater as T
    os.environ["KEEPENGINE_HOME"] = home
    from keep_engine import updater as U
    from keep_engine import app as A
    gh = T.FakeGitHub()
    real_latest = U.latest
    U.latest = lambda opener=None: real_latest(opener=gh)
    shown = []
    QMessageBox.information = staticmethod(lambda *a, **k: shown.append(a[2]))
    QMessageBox.exec = lambda box: shown.append(box.text()) or 0
    ctl = A.Controller(app); assert ctl.start()
    ctl._sync_tray_menu()
    assert not ctl.update_action.isVisible() and ctl.update_auto_action.isChecked()
    ctl.check_updates(manual=True)
    import time
    for _ in range(200):
        app.processEvents(); time.sleep(0.02)
        if ctl._update_worker is None:
            break
    assert ctl._update is not None and ctl._update.version == "9.1.0"
    assert ctl.update_action.isVisible() and ctl.update_action.text() == "Update to 9.1.0…"
    assert any("9.1.0 is available" in t for t in shown), shown
    assert ctl.update_settings()["last_check"] > 0
    # an automatic check right after does nothing (once a day)
    ctl.check_updates(); assert ctl._update_worker is None
    # already up to date
    gh.version = A.__version__
    ctl._update = None
    ctl.check_updates(manual=True)
    for _ in range(200):
        app.processEvents(); time.sleep(0.02)
        if ctl._update_worker is None:
            break
    assert any("newest version" in t for t in shown), shown
    ctl.quit_app()
    print("ok", flush=True)
""")


def test_updates_in_the_app(tmp_path):
    script = tmp_path / "run_upd.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"))
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=90)
    out = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    assert r.returncode == 0 and "ok" in r.stdout.decode(), out[-3000:]


def test_restarted_app_does_not_reuse_the_old_temp_folder(monkeypatch, tmp_path):
    """The installer starts the app again, so it must not pass on this copy's PyInstaller folder."""
    seen = {}
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:/Temp/_MEI1")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "UnderlayNotes.exe")
    monkeypatch.setattr(U.sys, "platform", "win32")
    monkeypatch.setattr(U.subprocess, "Popen", lambda cmd, **kw: seen.update(kw, cmd=cmd))
    U.run_installer(tmp_path / "setup.exe")
    assert not [k for k in seen["env"] if k.startswith("_PYI_")]
    assert seen["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and "PATH" in seen["env"]
