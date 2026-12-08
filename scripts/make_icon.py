"""Render assets/icon.svg to PNGs and a multi-size Windows .ico (PNG-compressed entries).
Uses Qt's SVG renderer, so no Inkscape needed:  python scripts/make_icon.py"""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(r: QSvgRenderer, size: int) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p)
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def main():
    _app = QGuiApplication(sys.argv)
    r = QSvgRenderer(str(ASSETS / "icon.svg"))
    (ASSETS / "icon.png").write_bytes(render(r, 1024))
    blobs = []
    for s in SIZES:
        data = render(r, s)
        (ASSETS / f"icon{s}.png").write_bytes(data)
        blobs.append(data)
    ico = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    offset = 6 + 16 * len(SIZES)
    for s, data in zip(SIZES, blobs):
        ico += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    (ASSETS / "NeuralLiteFast.ico").write_bytes(ico + b"".join(blobs))
    print("ok")


if __name__ == "__main__":
    main()
