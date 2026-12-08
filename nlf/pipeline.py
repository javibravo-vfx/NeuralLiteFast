"""EXR -> PNG16 display -> (motor) -> PNG16 -> EXR lineal."""
from __future__ import annotations

import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import exr_io
from .color import ViewTransform, quantize16, dequantize16
from .engine import NRParams, Video2DlssnrEngine

APPLY_MODES = ["Delta (preserva altas luces)", "Reemplazar"]


@dataclass
class OutputSettings:
    apply_mode: str = APPLY_MODES[0]
    mix: float = 1.0                 # 0 = original, 1 = DLSS 5 completo
    keep_other_layers: bool = True
    add_orig_layer: bool = False
    half: bool = True
    compression: str = "ZIP"
    suffix: str = ""                 # agregado al nombre de archivo


def write_png16(path: Path, disp: np.ndarray) -> None:
    q = quantize16(disp)
    if not cv2.imwrite(str(path), cv2.cvtColor(q, cv2.COLOR_RGB2BGR)):
        raise IOError(f"No se pudo escribir {path}")


def read_png16(path: Path) -> np.ndarray:
    a = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if a is None:
        raise IOError(f"No se pudo leer {path}")
    if a.ndim == 2:
        a = np.stack([a] * 3, -1)
    a = a[..., :3]
    a = cv2.cvtColor(np.ascontiguousarray(a), cv2.COLOR_BGR2RGB)
    if a.dtype == np.uint8:
        return a.astype(np.float32) / 255.0
    return dequantize16(a)


@dataclass
class Frame:
    img: exr_io.ExrImage
    layer: str
    rgb: np.ndarray            # scene-linear, input space
    disp: np.ndarray           # quantized-then-float display encoding (what the engine sees)


def load_frame(path: Path, layer: str | None, vt: ViewTransform) -> Frame:
    img = exr_io.read_exr(path)
    if layer is None or layer not in img.layers:
        layer = exr_io.guess_beauty(img)
    rgb, _ = exr_io.get_rgb(img, layer)
    rgb = np.nan_to_num(rgb, nan=0.0, posinf=65504.0, neginf=0.0)
    disp = dequantize16(quantize16(vt.encode(rgb)))
    return Frame(img=img, layer=layer, rgb=rgb, disp=disp)


def compose(frame: Frame, nr_disp: np.ndarray, vt: ViewTransform, out: OutputSettings) -> np.ndarray:
    """Return final scene-linear RGB (input space)."""
    h, w = frame.rgb.shape[:2]
    if nr_disp.shape[:2] != (h, w):
        nr_disp = cv2.resize(nr_disp, (w, h), interpolation=cv2.INTER_AREA)
    nr_lin = vt.decode(nr_disp)
    if out.apply_mode == APPLY_MODES[0]:
        base = vt.decode(frame.disp)          # same round trip the engine saw
        enhanced = frame.rgb + (nr_lin - base)
    else:
        enhanced = nr_lin
    m = float(np.clip(out.mix, 0.0, 1.0))
    return (frame.rgb * (1.0 - m) + enhanced * m).astype(np.float32)


def output_path(src: Path, out_dir: Path, suffix: str) -> Path:
    if suffix:
        stem = src.stem
        # keep frame number at the end: name.1001 -> name_nr.1001
        if "." in stem and stem.rsplit(".", 1)[1].isdigit():
            base, num = stem.rsplit(".", 1)
            return out_dir / f"{base}{suffix}.{num}{src.suffix}"
        return out_dir / f"{stem}{suffix}{src.suffix}"
    return out_dir / src.name


LogFn = Callable[[str], None]
ProgFn = Callable[[float, str], None]


def run_batch(files: list[Path], layer: str | None, vt: ViewTransform, nr: NRParams,
              out: OutputSettings, out_dir: Path, engine: Video2DlssnrEngine,
              log: LogFn, progress: ProgFn, cancel: threading.Event,
              per_frame: bool = False) -> list[Path]:
    if out_dir.resolve() in {f.parent.resolve() for f in files} and not out.suffix:
        raise ValueError("La carpeta de salida es la misma que la de entrada: "
                         "elegí otra carpeta o poné un sufijo para no pisar los originales.")
    work = Path(tempfile.mkdtemp(prefix="nlf_"))
    try:
        in_dir = work / "in"
        in_dir.mkdir()
        stems = [f"{i:06d}" for i in range(len(files))]
        log(f"Preparando {len(files)} frame(s)…")
        for i, (f, s) in enumerate(zip(files, stems)):
            if cancel.is_set():
                raise RuntimeError("Cancelado")
            fr = load_frame(f, layer, vt)
            write_png16(in_dir / f"{s}.png", fr.disp)
            progress(0.25 * (i + 1) / len(files), f"Preparando {i + 1}/{len(files)}")

        log("Corriendo DLSS 5…")
        outs = engine.process(in_dir, stems, work, nr, log, cancel,
                              progress=lambda x: progress(0.25 + 0.5 * x, "DLSS 5"),
                              per_frame=per_frame)

        written = []
        out_dir.mkdir(parents=True, exist_ok=True)
        for i, (f, s) in enumerate(zip(files, stems)):
            if cancel.is_set():
                raise RuntimeError("Cancelado")
            fr = load_frame(f, layer, vt)
            final = compose(fr, read_png16(outs[s]), vt, out)
            dst = output_path(f, out_dir, out.suffix)
            exr_io.write_exr(dst, fr.img, fr.layer, final, keep_other_layers=out.keep_other_layers,
                             add_orig_layer=out.add_orig_layer, half=out.half,
                             compression=out.compression)
            written.append(dst)
            progress(0.75 + 0.25 * (i + 1) / len(files), f"Escribiendo {i + 1}/{len(files)}")
        log(f"Listo: {len(written)} EXR en {out_dir}")
        return written
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_preview(frame: Frame, nr: NRParams, engine: Video2DlssnrEngine, log: LogFn,
                cancel: threading.Event) -> np.ndarray:
    work = Path(tempfile.mkdtemp(prefix="nlf_prev_"))
    try:
        in_dir = work / "in"
        in_dir.mkdir()
        write_png16(in_dir / "000000.png", frame.disp)
        outs = engine.process(in_dir, ["000000"], work, nr, log, cancel)
        return read_png16(outs["000000"])
    finally:
        shutil.rmtree(work, ignore_errors=True)
