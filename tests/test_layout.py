"""engine/<tab>/ layout and migration from the pre-0.4 flat engine/ folder."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nlf import layout  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp)
    eng = app / "engine"
    eng.mkdir()
    (eng / "README.txt").write_text("old readme")
    (eng / "video2dlssnr.exe").write_bytes(b"exe")
    (eng / "nvngx_dlssnr.dll").write_bytes(b"dll")
    (eng / "shaders").mkdir()
    (eng / "shaders" / "a.bin").write_bytes(b"x")
    # a file already in dlss5 wins and the flat copy is left alone
    (eng / "dlss5").mkdir()
    (eng / "dlss5" / "nvngx_dlssnr.dll").write_bytes(b"patched")

    moved = layout.migrate(app)
    d = eng / "dlss5"
    assert sorted(moved) == ["shaders", "video2dlssnr.exe"], moved
    assert (d / "video2dlssnr.exe").read_bytes() == b"exe"
    assert (d / "shaders" / "a.bin").is_file()
    assert (d / "nvngx_dlssnr.dll").read_bytes() == b"patched"
    assert (eng / "nvngx_dlssnr.dll").is_file()          # not overwritten, not deleted
    assert (eng / "README.txt").read_text() == "old readme"
    assert (eng / "relighting" / "README.txt").is_file()
    assert layout.migrate(app) == []                       # idempotent

    old = str(eng / "video2dlssnr.exe")
    assert Path(layout.remap_exe(old, app)) == d / "video2dlssnr.exe"
    custom = str(app / "elsewhere" / "video2dlssnr.exe")
    assert layout.remap_exe(custom, app) == custom
    assert layout.remap_exe("", app) == ""

print("Layout: engine/dlss5 + engine/relighting, migration and saved-path remap OK")
