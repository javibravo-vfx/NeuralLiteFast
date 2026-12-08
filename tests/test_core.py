import sys
import threading
from pathlib import Path

import numpy as np
import OpenEXR

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nlf import exr_io, pipeline  # noqa: E402
from nlf.color import ViewTransform, TONE_MODES  # noqa: E402
from nlf.engine import NRParams, Video2DlssnrEngine  # noqa: E402


def make_seq(d: Path, n=3, h=64, w=96):
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    for i in range(n):
        rgb = (rng.random((h, w, 3)) ** 2 * 4).astype(np.float32)  # values up to 4 (HDR)
        chans = {"R": rgb[..., 0].astype(np.float16), "G": rgb[..., 1].astype(np.float16),
                 "B": rgb[..., 2].astype(np.float16), "A": np.ones((h, w), np.float16),
                 "Z": rng.random((h, w)).astype(np.float32),
                 "diffuse.R": rgb[..., 0], "diffuse.G": rgb[..., 1], "diffuse.B": rgb[..., 2]}
        with OpenEXR.File({"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage},
                          chans) as f:
            f.write(str(d / f"shot_beauty.{1001 + i}.exr"))


def test_roundtrip_soft():
    vt = ViewTransform("Linear Rec.709 / sRGB", 0.5, TONE_MODES[0], 0.75)
    x = (np.random.default_rng(1).random((32, 32, 3)) * 8).astype(np.float32)
    y = vt.decode(vt.encode(x))
    err = np.abs(y - x) / (1 + x)
    print("roundtrip max rel err (float):", err.max())
    assert err.max() < 1e-3


def test_batch(tmp: Path):
    src = tmp / "src"
    make_seq(src)
    files = exr_io.collect_exrs([src])
    img = exr_io.read_exr(files[0])
    print("layers:", img.layers, "beauty:", repr(exr_io.guess_beauty(img)))
    assert exr_io.guess_beauty(img) == ""
    assert exr_io.layer_rgba(img, "") == {"R": "R", "G": "G", "B": "B", "A": "A"}

    eng = Video2DlssnrEngine(ROOT / "tests" / "fake_engine.py")
    vt = ViewTransform("Linear Rec.709 / sRGB", 0.0, TONE_MODES[0], 0.75)
    logs = []
    out_dir = tmp / "out"
    # mix 0 must reproduce the original exactly (within half precision)
    written = pipeline.run_batch(files, None, vt, NRParams(passes=2),
                                 pipeline.OutputSettings(mix=0.0, suffix="_nr"), out_dir, eng,
                                 logs.append, lambda p, m: None, threading.Event())
    assert [w.name for w in written] == ["shot_beauty_nr.1001.exr", "shot_beauty_nr.1002.exr",
                                         "shot_beauty_nr.1003.exr"], written
    o = exr_io.read_exr(written[0])
    assert set(o.channels) >= {"R", "G", "B", "A", "Z", "diffuse.R"}
    a, _ = exr_io.get_rgb(img, "")
    b, _ = exr_io.get_rgb(o, "")
    assert np.allclose(a, b, rtol=2e-3, atol=1e-3)

    # full effect: changed, finite, alpha kept
    written = pipeline.run_batch(files, None, vt, NRParams(), pipeline.OutputSettings(mix=1.0),
                                 tmp / "out2", eng, logs.append, lambda p, m: None, threading.Event())
    o = exr_io.read_exr(written[0])
    b, al = exr_io.get_rgb(o, "")
    assert np.isfinite(b).all()
    assert np.abs(b - a).mean() > 0.01
    assert np.all(al == 1)
    print("\n".join(logs[:6]))


if __name__ == "__main__":
    import tempfile
    test_roundtrip_soft()
    with tempfile.TemporaryDirectory() as t:
        test_batch(Path(t))
    print("OK")
