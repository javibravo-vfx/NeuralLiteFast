"""Opt-in, pinned download of the public video2dlssnr CLI (not NVIDIA model DLLs)."""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.4.1"
URL = "https://github.com/DaniilSokolyuk/video2dlssnr/releases/download/v1.4.1/video2dlssnr_release_light.zip"
SHA256 = "ee4f7c71190f3d9c9d4cd13a75252aa58e06a2c82f3ed504471603fa1fbbd668"
SIZE = 249719
# Only the open-source CLI and its own shim. NVIDIA's runtime is supplied locally.
FILES = {"video2dlssnr.exe", "nvngx.dll_dlssnr.dll", "license"}
MAX_UNPACKED = 16 * 1024 * 1024


def extract_cli(archive: Path, target: Path, cancel) -> Path:
    """Select only expected flat files; never overwrite an installed engine."""
    with zipfile.ZipFile(archive) as z:
        members = {}
        for info in z.infolist():
            name = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if name not in FILES or info.is_dir():
                continue
            if name in members or info.file_size <= 0 or info.file_size > MAX_UNPACKED:
                raise ValueError(f"Unexpected ZIP member: {name}")
            members[name] = info
        if "video2dlssnr.exe" not in members:
            raise ValueError("CLI not found in the upstream ZIP.")
        # Stage first so a truncated archive never changes the installation.
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            for name, info in members.items():
                if cancel.is_set():
                    raise RuntimeError("Cancelled")
                filename = "video2dlssnr.LICENSE.txt" if name == "license" else name
                with z.open(info) as src, (stage / filename).open("wb") as dest:
                    shutil.copyfileobj(src, dest)
            if cancel.is_set():
                raise RuntimeError("Cancelled")
            target.mkdir(parents=True, exist_ok=True)
            for p in stage.iterdir():
                try:
                    dst = target / p.name
                    with dst.open("xb") as dest:
                        try:
                            with p.open("rb") as src:
                                shutil.copyfileobj(src, dest)
                        except BaseException:
                            dest.close()
                            dst.unlink(missing_ok=True)
                            raise
                except FileExistsError:
                    pass
    return target / "video2dlssnr.exe"


def download_cli(target, log, progress, cancel):
    target = Path(target)
    log(f"Downloading video2dlssnr {VERSION} (public upstream CLI only)…")
    with tempfile.TemporaryDirectory(prefix="nlf_dlss_setup_") as tmp:
        archive = Path(tmp) / "engine.zip"
        sha = hashlib.sha256()
        received = 0
        req = urllib.request.Request(URL, headers={"User-Agent": "NeuralLiteFast"})
        with urllib.request.urlopen(req, timeout=30) as response, archive.open("wb") as f:
            while True:
                if cancel.is_set():
                    raise RuntimeError("Cancelled")
                block = response.read(65536)
                if not block:
                    break
                received += len(block)
                if received > SIZE:
                    raise ValueError("Upstream file size differs from the verified release.")
                sha.update(block)
                f.write(block)
                progress(.9 * received / SIZE, f"Downloading engine · {received // 1024} / {SIZE // 1024} KB")
        if received != SIZE or sha.hexdigest() != SHA256:
            raise ValueError("Download failed SHA-256 verification.")
        log("SHA-256 verified. Installing missing CLI files only.")
        exe = extract_cli(archive, target, cancel)
        progress(1, "Engine download complete")
        return exe
