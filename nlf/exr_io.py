"""Lectura/escritura de EXR multicapa y detección de capas."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import OpenEXR

# Header attributes we carry over to the output (safe, non-structural).
_SAFE_HEADER_KEYS = {
    "chromaticities", "owner", "comments", "capDate", "utcOffset",
    "framesPerSecond", "timeCode", "keyCode", "cameraTransform",
    "worldToCamera", "worldToNDC", "pixelAspectRatio",
}

_COMP = {
    "ZIP": OpenEXR.ZIP_COMPRESSION,
    "ZIPS": OpenEXR.ZIPS_COMPRESSION,
    "PIZ": OpenEXR.PIZ_COMPRESSION,
    "DWAA": OpenEXR.DWAA_COMPRESSION,
    "DWAB": OpenEXR.DWAB_COMPRESSION,
    "NONE": OpenEXR.NO_COMPRESSION,
}
COMPRESSIONS = list(_COMP.keys())


@dataclass
class ExrImage:
    path: Path
    header: dict
    channels: dict[str, np.ndarray]          # name -> 2D array
    extra_parts: int = 0                      # other parts ignored
    width: int = 0
    height: int = 0
    layers: dict[str, list[str]] = field(default_factory=dict)


def read_exr(path: str | Path, header_only: bool = False) -> ExrImage:
    path = Path(path)
    with OpenEXR.File(str(path), separate_channels=True, header_only=header_only) as f:
        parts = f.parts
        part = parts[0]
        header = dict(part.header)
        chans: dict[str, np.ndarray] = {}
        if not header_only:
            for name, ch in part.channels.items():
                chans[name] = np.array(ch.pixels)
        else:
            names = list(part.channels.keys())
            if not names:
                for c in header.get("channels", []) or []:
                    names.append(c.name if hasattr(c, "name") else str(c))
            for name in names:
                chans[name] = None  # type: ignore
        img = ExrImage(path=path, header=header, channels=chans, extra_parts=len(parts) - 1)
    if not header_only and chans:
        first = next(iter(chans.values()))
        img.height, img.width = first.shape[:2]
    else:
        dw = header.get("dataWindow")
        if dw is not None:
            (x0, y0), (x1, y1) = dw
            img.width, img.height = int(x1 - x0 + 1), int(y1 - y0 + 1)
    img.layers = group_layers(list(chans.keys()))
    return img


def group_layers(names: list[str]) -> dict[str, list[str]]:
    """Group channel names by layer prefix (text before the last '.')."""
    layers: dict[str, list[str]] = {}
    for n in names:
        layer = n.rsplit(".", 1)[0] if "." in n else ""
        layers.setdefault(layer, []).append(n)
    return dict(sorted(layers.items(), key=lambda kv: (kv[0] != "", kv[0].lower())))


_SUFFIX = {
    "R": ("R", "r", "red", "X", "x"),
    "G": ("G", "g", "green", "Y", "y"),
    "B": ("B", "b", "blue", "Z", "z"),
    "A": ("A", "a", "alpha"),
}


def layer_rgba(img: ExrImage, layer: str) -> dict[str, str]:
    """Map R/G/B/A -> channel name for a layer. Raises if no RGB."""
    names = img.layers.get(layer, [])
    short = {(n.rsplit(".", 1)[1] if "." in n else n): n for n in names}
    out: dict[str, str] = {}
    for key, cands in _SUFFIX.items():
        for c in cands:
            if c in short:
                # Don't treat a bare depth 'Z' as blue in the main layer.
                if layer == "" and key == "B" and c in ("Z", "z"):
                    continue
                out[key] = short[c]
                break
    if not all(k in out for k in "RGB"):
        raise ValueError(f"La capa '{layer or 'rgba'}' no tiene canales R/G/B")
    return out


def rgb_layers(img: ExrImage) -> list[str]:
    res = []
    for layer in img.layers:
        try:
            layer_rgba(img, layer)
            res.append(layer)
        except ValueError:
            pass
    return res


def guess_beauty(img: ExrImage) -> str:
    cands = rgb_layers(img)
    if not cands:
        raise ValueError("El EXR no tiene ninguna capa RGB")
    prefer = ["", "rgba", "RGBA", "beauty", "Beauty", "rgb", "C", "combined", "Combined",
              "ViewLayer.Combined", "FinalImage"]
    for p in prefer:
        if p in cands:
            return p
    for c in cands:
        if "beauty" in c.lower() or "combined" in c.lower():
            return c
    return cands[0]


def get_rgb(img: ExrImage, layer: str) -> tuple[np.ndarray, np.ndarray | None]:
    m = layer_rgba(img, layer)
    rgb = np.stack([img.channels[m[k]].astype(np.float32) for k in "RGB"], axis=-1)
    a = img.channels[m["A"]].astype(np.float32) if "A" in m else None
    return rgb, a


def write_exr(path: str | Path, src: ExrImage, layer: str, rgb: np.ndarray,
              keep_other_layers: bool = True, add_orig_layer: bool = False,
              half: bool = True, compression: str = "ZIP") -> None:
    """Write output EXR: replaces the beauty layer RGB; keeps alpha and (optionally) other layers."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    m = layer_rgba(src, layer)
    dt = np.float16 if half else np.float32
    out: dict[str, np.ndarray] = {}
    beauty_names = set(m.values())
    if keep_other_layers:
        for n, arr in src.channels.items():
            if n not in beauty_names:
                out[n] = arr
    for i, k in enumerate("RGB"):
        out[m[k]] = np.ascontiguousarray(rgb[..., i]).astype(dt)
    if "A" in m:
        out[m["A"]] = src.channels[m["A"]]
    if add_orig_layer:
        for k in "RGB":
            out[f"orig.{k}"] = src.channels[m[k]].astype(dt)
    header = {k: v for k, v in src.header.items() if k in _SAFE_HEADER_KEYS}
    header["compression"] = _COMP.get(compression, OpenEXR.ZIP_COMPRESSION)
    header["type"] = OpenEXR.scanlineimage
    with OpenEXR.File(header, out) as f:
        f.write(str(path))


_NUM_RE = re.compile(r"(\d+)")


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in _NUM_RE.split(p.name)]


def collect_exrs(paths: list[str | Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files += [f for f in p.iterdir() if f.suffix.lower() == ".exr"]
        elif p.suffix.lower() == ".exr":
            files.append(p)
    seen, uniq = set(), []
    for f in sorted(files, key=natural_key):
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return uniq
