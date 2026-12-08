"""A/B wipe viewer: left = original, right = DLSS 5. Photo Lite Fast look."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

from .theme import C, MONO


def to_qimage(disp: np.ndarray) -> QImage:
    a = np.ascontiguousarray((np.clip(disp, 0, 1) * 255 + 0.5).astype(np.uint8))
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class ZoomChip(QFrame):
    """− + Fit Fill 1:1 61.0%  (bottom-right of the viewer, like Photo Lite Fast)."""

    def __init__(self, viewer: "ABViewer"):
        super().__init__(viewer)
        self.v = viewer
        self.setStyleSheet(
            f"QFrame {{ background: rgba(28,28,28,230); border: 1px solid {C['plf_line']}; border-radius: 6px; }}"
            f"QToolButton {{ background: transparent; border: 0; color: {C['plf_fg']}; padding: 2px 7px; font-size: 9pt; }}"
            f"QToolButton:hover {{ background: {C['plf_hover']}; border-radius: 4px; }}"
            f"QLabel {{ border: 0; background: transparent; color: {C['plf_fg']}; font-family: {MONO}; padding: 0 6px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 3, 6, 3)
        h.setSpacing(2)
        for text, fn in (("−", lambda: viewer.zoom_by(1 / 1.25)), ("+", lambda: viewer.zoom_by(1.25)),
                         ("Fit", viewer.fit), ("Fill", viewer.fill), ("1:1", viewer.one_to_one)):
            b = QToolButton()
            b.setText(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            h.addWidget(b)
        self.lbl = QLabel("100%")
        self.lbl.setMinimumWidth(64)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.lbl)
        self.adjustSize()


class ABViewer(QWidget):
    pixelInfo = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.a: QImage | None = None
        self.b: QImage | None = None
        self.split = 0.5
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self._mode = "fit"         # fit | fill | free
        self._drag = None
        self._last = QPointF()
        self.message = "Drop a folder or EXR files here"
        self.sub = "or use the folder button above"
        self.label_a = "ORIGINAL"
        self.label_b = "DLSS 5"
        self.busy_text = ""
        self.chip = ZoomChip(self)
        self.chip.hide()

    # ------------------------------------------------------------- content
    def set_images(self, a, b):
        self.a = to_qimage(a) if a is not None else None
        self.b = to_qimage(b) if b is not None else None
        self.chip.setVisible(self.a is not None or self.b is not None)
        self.update()

    def set_b(self, b):
        self.b = to_qimage(b) if b is not None else None
        self.update()

    def set_busy(self, text: str):
        self.busy_text = text
        self.update()

    # --------------------------------------------------------------- zoom
    def fit(self):
        self._mode = "fit"
        self.update()

    def fill(self):
        self._mode = "fill"
        self.update()

    def one_to_one(self):
        img = self.a or self.b
        if img is None:
            return
        self._img_rect()
        c = QPointF(self.width() / 2, self.height() / 2)
        self.offset = c - (c - self.offset) * (1.0 / self.zoom)
        self.zoom = 1.0
        self._mode = "free"
        self.update()

    def zoom_by(self, f: float, at: QPointF | None = None):
        if (self.a or self.b) is None:
            return
        self._img_rect()
        at = at or QPointF(self.width() / 2, self.height() / 2)
        self._mode = "free"
        self.offset = at - (at - self.offset) * f
        self.zoom = float(np.clip(self.zoom * f, 0.02, 64))
        self.update()

    def _img_rect(self) -> QRectF:
        img = self.a or self.b
        if img is None:
            return QRectF()
        w, h = img.width(), img.height()
        if self._mode in ("fit", "fill"):
            zx, zy = self.width() / w, self.height() / h
            z = min(zx, zy) if self._mode == "fit" else max(zx, zy)
            self.zoom = z
            self.offset = QPointF((self.width() - w * z) / 2, (self.height() - h * z) / 2)
        return QRectF(self.offset.x(), self.offset.y(), w * self.zoom, h * self.zoom)

    def _split_x(self, r: QRectF) -> float:
        return r.left() + r.width() * self.split

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.chip.adjustSize()
        self.chip.move(self.width() - self.chip.width() - 12, self.height() - self.chip.height() - 12)

    # --------------------------------------------------------------- paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["viewer"]))
        r = self._img_rect()
        if r.isNull():
            p.setPen(QColor(C["fg"]))
            f = QFont(self.font())
            f.setPointSize(13)
            p.setFont(f)
            p.drawText(self.rect().adjusted(0, -16, 0, -16), Qt.AlignmentFlag.AlignCenter, self.message)
            f.setPointSize(9)
            p.setFont(f)
            p.setPen(QColor(C["muted"]))
            p.drawText(self.rect().adjusted(0, 22, 0, 22), Qt.AlignmentFlag.AlignCenter, self.sub)
            self._busy(p)
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 1.0)
        sx = self._split_x(r)
        if self.b is not None:
            p.drawImage(r, self.b)
        if self.a is not None:
            if self.b is not None:
                p.save()
                p.setClipRect(QRectF(r.left(), r.top(), max(0.0, sx - r.left()), r.height()))
                p.drawImage(r, self.a)
                p.restore()
            else:
                p.drawImage(r, self.a)
        if self.a is not None and self.b is not None:
            top, bot = max(r.top(), 0), min(r.bottom(), self.height())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(C["accent_hi"]), 1.5))
            p.drawLine(QPointF(sx, top), QPointF(sx, bot))
            cy = (top + bot) / 2
            p.setBrush(QColor(C["accent_hi"]))
            p.setPen(QPen(QColor(C["viewer"]), 2))
            p.drawEllipse(QPointF(sx, cy), 7, 7)
            f = QFont(self.font())
            f.setPointSize(8)
            f.setBold(True)
            p.setFont(f)
            y = max(r.top(), 0) + 10
            self._tag(p, QPointF(max(r.left(), 0) + 10, y), self.label_a, left=True)
            self._tag(p, QPointF(min(r.right(), self.width()) - 10, y), self.label_b, left=False)
        self.chip.lbl.setText(f"{self.zoom * 100:.1f}%")
        self._busy(p)

    def _busy(self, p: QPainter):
        if not self.busy_text:
            return
        f = QFont(self.font())
        f.setPointSize(9)
        p.setFont(f)
        fm = p.fontMetrics()
        w = max(260, fm.horizontalAdvance(self.busy_text) + 40)
        rr = QRectF((self.width() - w) / 2, 14, w, 34)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(C["line"]), 1))
        p.setBrush(QColor(29, 29, 29, 238))
        p.drawRoundedRect(rr, 8, 8)
        p.setPen(QColor(C["fg"]))
        p.drawText(rr, Qt.AlignmentFlag.AlignCenter, self.busy_text)

    def _tag(self, p: QPainter, pt: QPointF, text: str, left: bool):
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 14
        x = pt.x() if left else pt.x() - w
        rr = QRectF(x, pt.y(), w, fm.height() + 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 20, 200))
        p.drawRoundedRect(rr, 5, 5)
        p.setPen(QColor(C["accent_text"] if not left else C["plf_fg"]))
        p.drawText(rr, Qt.AlignmentFlag.AlignCenter, text)

    # --------------------------------------------------------------- input
    def _near_split(self, x: float) -> bool:
        r = self._img_rect()
        return not r.isNull() and self.a is not None and self.b is not None and abs(x - self._split_x(r)) < 12

    def mousePressEvent(self, e):
        self._last = e.position()
        if e.button() == Qt.MouseButton.LeftButton and self._near_split(e.position().x()):
            self._drag = "split"
        elif e.button() == Qt.MouseButton.RightButton and self.b is not None:
            self._drag = "split"
            self._set_split_from(e.position().x())
        elif e.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._drag = "pan"

    def _set_split_from(self, x: float):
        r = self._img_rect()
        if r.width() > 0:
            self.split = float(np.clip((x - r.left()) / r.width(), 0, 1))
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag == "split":
            self._set_split_from(e.position().x())
        elif self._drag == "pan":
            self._img_rect()
            self._mode = "free"
            self.offset += e.position() - self._last
            self.update()
        self._last = e.position()
        r = self._img_rect()
        img = self.a or self.b
        if img is not None and r.width() > 0:
            px = int((e.position().x() - r.left()) / self.zoom)
            py = int((e.position().y() - r.top()) / self.zoom)
            if 0 <= px < img.width() and 0 <= py < img.height():
                self.pixelInfo.emit(f"x {px}  y {py}")
        self.setCursor(Qt.CursorShape.SplitHCursor if self._near_split(e.position().x())
                       else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def mouseDoubleClickEvent(self, _):
        self.fit()

    def wheelEvent(self, e):
        self.zoom_by(1.15 if e.angleDelta().y() > 0 else 1 / 1.15, e.position())

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_F:
            self.fit()
        elif k == Qt.Key.Key_1:
            self.one_to_one()
        else:
            super().keyPressEvent(e)
