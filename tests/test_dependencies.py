"""Dependency ZIP selection, verification, cancellation, bootstrap contract."""
import hashlib
import io
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nlf import dependencies, relight_setup
from nlf import relight


def main():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        z = d / "sample.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("LICENSE", b"license")
            f.writestr("out/video2dlssnr.exe", b"engine")
            f.writestr("out/nvngx.dll_dlssnr.dll", b"shim")
            f.writestr("../extra.exe", b"no")
            f.writestr("out/nvngx_dlssnr.dll", b"not redistributed")
        target = d / "engine"
        target.mkdir()
        (target / "video2dlssnr.exe").write_bytes(b"existing")
        cancel = threading.Event()
        result = dependencies.extract_cli(z, target, cancel)
        assert result.read_bytes() == b"existing"
        assert (target / "nvngx.dll_dlssnr.dll").read_bytes() == b"shim"
        assert (target / "video2dlssnr.LICENSE.txt").read_bytes() == b"license"
        assert not (target / "nvngx_dlssnr.dll").exists()
        assert not (d / "extra.exe").exists()
        data = z.read_bytes()
        def download(folder, event):
            return dependencies.download_cli(folder, lambda *_: None, lambda *_: None, event)
        with patch.object(dependencies, "SIZE", len(data)), patch.object(dependencies, "SHA256", hashlib.sha256(data).hexdigest()), patch("urllib.request.urlopen", return_value=io.BytesIO(data)):
            assert download(d / "ok", cancel).read_bytes() == b"engine"
        with patch.object(dependencies, "SIZE", len(data)), patch("urllib.request.urlopen", return_value=io.BytesIO(data)):
            try:
                download(d / "bad", cancel)
            except ValueError:
                assert not (d / "bad").exists()
            else:
                raise AssertionError("bad hash was accepted")
        cancel.set()
        try:
            dependencies.extract_cli(z, d / "cancel", cancel)
        except RuntimeError:
            assert not (d / "cancel").exists()
        else:
            raise AssertionError("cancel failed")
    cancel.clear()
    # No actual download or WSL startup during CI; exercise the bootstrap result parsing.
    def fake_execute(self, args, work, log, stop):
        assert args[0] == "-c"
        assert relight.REVISION in args[1]
        log("NLF_STEP 1 Downloading Miniforge")
        log("NLF_RUNTIME\t/home/user/.local/share/NeuralLiteFast/UniRelight\t/home/user/.local/share/NeuralLiteFast/unirelight-env/bin/python")
    class Ready:
        returncode = 0
    with patch.object(relight.Runtime, "execute", fake_execute), patch("subprocess.run", return_value=Ready()):
        rt = relight_setup.setup("Ubuntu", lambda *_: None, lambda *_: None, cancel)
        assert rt.repo.endswith("/UniRelight") and rt.python.endswith("/bin/python")
    print("Dependencies: verified archive, no overwrite, cancellation, and setup contract OK")


if __name__ == "__main__":
    main()
