"""Portable auto update from GitHub releases (like 3D Lite Fast / VFX Explorer).

1. check(): GitHub "releases/latest" (no token) -> an Offer if there's a newer stable
   version with the NeuralLiteFast-v*-win64.zip asset.
2. download(): zip next to the app (`_update/`), checks size and SHA-256 (assets[].digest).
3. stage_and_restart(): extracts the zip, writes a small .cmd that waits for the app to close,
   swaps the program files (never touches engine\\ or settings.json), relaunches, and rolls
   back if the copy fails.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "javibravo-vfx/NeuralLiteFast"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
ALLOWED = (f"https://github.com/{REPO}/releases/download/",
           f"https://github.com/{REPO.lower()}/releases/download/")
ASSET_RE = re.compile(r"^NeuralLiteFast-v[\d.]+-win64\.zip$", re.I)
APP_FOLDER = "NeuralLiteFast"
EXE = "NeuralLiteFast.exe"
MAX_ZIP = 600 << 20


class UpdateError(RuntimeError):
    pass


@dataclass
class Offer:
    version: str
    current: str
    notes: str
    url: str
    size: int
    digest: str | None
    published: str


def parse_ver(s: str):
    """(major, minor, patch, pre) — a final release sorts after its betas:
    0.3.0-beta.2 < 0.3.0 < 0.3.1."""
    s = s.strip().lstrip("vV")
    core, _, pre = re.split(r"\+", s)[0].partition("-")
    try:
        p = [int(x) for x in core.split(".")]
    except ValueError:
        return None
    if len(p) == 2:
        p.append(0)
    if len(p) != 3:
        return None
    if not pre:
        return (*p, 1, 0)
    m = re.search(r"(\d+)$", pre)
    return (*p, 0, int(m.group(1)) if m else 0)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent if is_frozen() else Path(__file__).resolve().parent.parent


def _req(url: str, accept: str = "application/vnd.github+json"):
    r = urllib.request.Request(url, headers={"Accept": accept,
                                             "User-Agent": f"NeuralLiteFast/{__version__}"})
    return urllib.request.urlopen(r, timeout=15)


def check(current: str = __version__) -> Offer | None:
    try:
        with _req(API) as r:
            v = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise UpdateError(f"Cannot reach GitHub: {e}") from e
    if v.get("draft") or v.get("prerelease"):
        return None
    tag = v.get("tag_name", "")
    new, cur = parse_ver(tag), parse_ver(current)
    if not new or not cur or new <= cur:
        return None
    asset = next((a for a in v.get("assets", []) if ASSET_RE.match(a.get("name", ""))), None)
    if not asset:
        return None
    url = asset.get("browser_download_url", "")
    if not url.startswith(ALLOWED):
        raise UpdateError("The release asset is not on this repository")
    d = asset.get("digest") or ""
    return Offer(version=tag.lstrip("vV"), current=current, notes=v.get("body") or "", url=url,
                 size=int(asset.get("size") or 0),
                 digest=d.split(":", 1)[1].lower() if d.startswith("sha256:") else None,
                 published=v.get("published_at", ""))


def download(offer: Offer, progress: Callable[[int, int], None] | None = None,
             cancel: threading.Event | None = None) -> Path:
    if not offer.url.startswith(ALLOWED):
        raise UpdateError("Refusing to download from another place")
    if offer.size <= 0 or offer.size > MAX_ZIP:
        raise UpdateError("Unexpected size for the new version")
    work = app_dir() / "_update"
    shutil.rmtree(work, ignore_errors=True)
    try:
        work.mkdir(parents=True)
    except OSError as e:
        raise UpdateError(f"Cannot write next to the app ({e}). Is the folder read-only?") from e
    dst = work / "update.zip"
    h = hashlib.sha256()
    got = 0
    try:
        with _req(offer.url, "application/octet-stream") as r, open(dst, "wb") as f:
            while True:
                if cancel and cancel.is_set():
                    raise UpdateError("Cancelled")
                buf = r.read(1 << 16)
                if not buf:
                    break
                got += len(buf)
                if got > MAX_ZIP:
                    raise UpdateError("Download too large")
                h.update(buf)
                f.write(buf)
                if progress:
                    progress(got, offer.size)
    except UpdateError:
        shutil.rmtree(work, ignore_errors=True)
        raise
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError(f"Download failed: {e}") from e
    if got != offer.size:
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError(f"Download incomplete ({got} of {offer.size} bytes)")
    if offer.digest and h.hexdigest() != offer.digest:
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError("The download does not match the release (SHA-256)")
    return dst


def _extract(zip_path: Path, into: Path) -> Path:
    with zipfile.ZipFile(zip_path) as z:
        root = into.resolve()
        for m in z.infolist():
            target = (into / m.filename).resolve()
            if root not in target.parents and target != root:
                raise UpdateError("Unsafe path inside the update")
        z.extractall(into)
    new = into / APP_FOLDER
    if not (new / EXE).is_file():
        raise UpdateError(f"The update doesn't contain {APP_FOLDER}\\{EXE}")
    return new


_SCRIPT = r"""@echo off
setlocal
set "APP={app}"
set "NEW={new}"
set "LOG=%APP%\update.log"
echo [%date% %time%] Update to v{ver}: waiting for the app to close - PID {pid} > "%LOG%"
if exist "%APP%\_internal.old" rmdir /s /q "%APP%\_internal.old"
rem Wait by trying to move _internal: Windows refuses while the old app still has
rem files open there. tasklist piped to find hangs forever in a detached script.
ping -n 3 127.0.0.1 >nul
set /a n=0
:wait
if not exist "%APP%\_internal" goto closed
move "%APP%\_internal" "%APP%\_internal.old" >nul 2>&1
if not errorlevel 1 goto closed
set /a n+=1
if %n% equ 45 echo [%time%] Still running after 45 s - closing it>> "%LOG%"
if %n% equ 45 taskkill /F /PID {pid} >nul 2>&1
if %n% geq 75 goto stuck
ping -n 2 127.0.0.1 >nul
goto wait
:stuck
echo RESULT rollback - the old version could not be closed>> "%LOG%"
goto done
:closed
echo [%time%] App closed, swapping files>> "%LOG%"
if exist "%APP%\{exe}" move /y "%APP%\{exe}" "%APP%\{exe}.old" >nul 2>> "%LOG%"
robocopy "%NEW%" "%APP%" /E /MOVE /R:10 /W:1 /XD engine /XF settings.json /NFL /NDL /NJH /NP /LOG+:"%LOG%"
set "RC=%errorlevel%"
echo [%time%] robocopy exit code %RC% >> "%LOG%"
if %RC% geq 8 goto rollback
if not exist "%APP%\{exe}" goto rollback
if not exist "%APP%\_internal" goto rollback
rmdir /s /q "%APP%\_internal.old" 2>nul
del /q "%APP%\{exe}.old" 2>nul
echo RESULT ok>> "%LOG%"
goto done
:rollback
echo RESULT rollback>> "%LOG%"
if exist "%APP%\_internal.old" if exist "%APP%\_internal" rmdir /s /q "%APP%\_internal"
if exist "%APP%\_internal.old" move "%APP%\_internal.old" "%APP%\_internal" >nul
if exist "%APP%\{exe}.old" move /y "%APP%\{exe}.old" "%APP%\{exe}" >nul
:done
rmdir /s /q "%APP%\_update" 2>nul
start "" /D "%APP%" "%APP%\{exe}"
echo [%time%] Started {exe}>> "%LOG%"
(goto) 2>nul & del "%~f0"
"""


def stage_and_restart(zip_path: Path, version: str = "") -> None:
    """Extract, then launch the swap script. The caller must quit the app right after."""
    if not is_frozen() or sys.platform != "win32":
        raise UpdateError("Updates can only be installed from the packaged Windows app")
    app = app_dir()
    new = _extract(zip_path, zip_path.parent)
    script = Path(tempfile.gettempdir()) / f"nlf_update_{os.getpid()}.cmd"
    script.write_text(_SCRIPT.format(app=str(app), new=str(new), pid=os.getpid(), exe=EXE, ver=version),
                      encoding="mbcs" if sys.platform == "win32" else "utf-8")
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_GROUP | NO_WINDOW
    subprocess.Popen(["cmd.exe", "/c", str(script)], creationflags=flags, close_fds=True,
                     cwd=tempfile.gettempdir(), env=clean_env())


def clean_env() -> dict:
    """Environment for relaunching the app from inside itself.

    PyInstaller's bootloader leaves _PYI_* / _MEIPASS2 variables pointing at this
    process's _internal folder. A relaunched exe that inherits them looks for its
    runtime there — but the swap just moved that folder away, so the new version
    closed right after opening. Reset them so the new exe starts clean."""
    env = {k: v for k, v in os.environ.items()
           if not (k.upper().startswith("_PYI_") or k.upper().startswith("_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def last_result() -> tuple[str, str] | None:
    """('ok' | 'rollback' | 'unfinished', log text) of the last in-app update, once.
    The log is kept as update.last.log for reference."""
    log = app_dir() / "update.log"
    if not log.is_file():
        return None
    try:
        text = log.read_text(encoding="mbcs" if sys.platform == "win32" else "utf-8", errors="replace")
        log.replace(app_dir() / "update.last.log")
    except OSError:
        return None
    result = "ok" if "RESULT ok" in text else "rollback" if "RESULT rollback" in text else "unfinished"
    return result, text


def cleanup() -> None:
    """Leftovers from a previous update."""
    app = app_dir()
    for p in (app / "_update", app / "_internal.old"):
        shutil.rmtree(p, ignore_errors=True)
    try:
        (app / f"{EXE}.old").unlink(missing_ok=True)
    except OSError:
        pass
