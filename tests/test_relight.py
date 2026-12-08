"""Integration contract tests. The model is deliberately not downloaded in CI."""
import sys
import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np
import OpenEXR

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nlf import exr_io, relight
from nlf.color import ViewTransform, srgb_eotf


class FakeRuntime:
    def infer(self, input_dir, output_dir, hdr, count, seed, steps, work, log, cancel):
        assert hdr.is_file() and count in (1, 57)
        files = sorted(input_dir.rglob("*.rgb.png"))
        assert len(files) == (1 if count == 1 else 2)
        out = output_dir / "shot_light-0000"
        if count != 1:
            out.mkdir()
        for i, path in enumerate(files):
            a = cv2.imread(str(path))
            assert a.shape == (480, 848, 3)
            b = np.full_like(a, 128)
            c = np.full_like(a, 64)
            dst = out.with_suffix(".png") if count == 1 else out / f"{i:04d}.png"
            assert cv2.imwrite(str(dst), np.concatenate([a, b, c], axis=1))


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        h, w = 28, 40
        channels = {"R": np.full((h,w), 2., np.float16),
                    "G": np.full((h,w), .5, np.float16),
                    "B": np.full((h,w), .3, np.float16),
                    "A": np.ones((h,w),np.float16),
                    "Z": np.arange(h*w,dtype=np.float32).reshape(h,w)}
        header = dict(type=OpenEXR.scanlineimage,
                      compression=OpenEXR.ZIP_COMPRESSION,
                      dataWindow=(np.array([-4,-3],np.int32),np.array([35,24],np.int32)),
                      displayWindow=(np.array([0,0],np.int32),np.array([31,23],np.int32)))
        files = [d / f"shot.{i:04d}.exr" for i in (1001, 1002)]
        for p in files:
            with OpenEXR.File(header, channels) as f:
                f.write(str(p))
        hdr = d / "light.hdr"
        hdr.write_bytes(b"test")
        vt = ViewTransform("Linear Rec.709 / sRGB")
        args = (files, hdr, d/"out", vt, FakeRuntime(), 1, 4, print, lambda *_: None, threading.Event())
        outputs = relight.process(*args)
        assert [p.name for p in outputs] == ["shot_relight.1001.exr", "shot_relight.1002.exr"]
        img = exr_io.read_exr(outputs[0])
        source = exr_io.read_exr(files[0])
        for key in source.channels:
            assert np.array_equal(img.channels[key], source.channels[key]), key
        for key in ("displayWindow", "dataWindow"):
            assert np.array_equal(img.header[key],header[key]), key
        assert np.allclose(img.channels["relight.R"],srgb_eotf(np.array(128/255)))
        assert np.allclose(img.channels["relight_albedo.R"],srgb_eotf(np.array(64/255)))
        try:
            relight.process(*args)
        except ValueError:
            pass
        else:
            raise AssertionError("Existing output was not protected")
        single = relight.process(files[:1], hdr, d/"single", vt, FakeRuntime(), 1, 4,
                                 print, lambda *_: None, threading.Event())
        assert len(single) == 1
        assert exr_io.read_exr(single[0]).channels["relight.R"].shape == (h,w)
        print("Relight adapter: still/sequence, sizing, panel extraction, AOVs, overscan and overwrite protection OK")


if __name__ == "__main__":
    main()
