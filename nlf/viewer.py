"""Visor A/B con cortina: izquierda = original, derecha = DLSS 5."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget


def to_qimage(disp: np.ndarray) -> QImage:
    a = np.ascontiguousarray((np.clip(disp, 0, 1) * 255 + 0.5).astype(np.uint8))
    h, w = a.shape[:2]
    img = QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888)
    return img.copy()  # own the buffer


class ABViewer(QWidget):
    pixelInfo = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.a: QImage | None = None
        self.b: QImage | None = None
        self.split = 0.5
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self._fit = True
        self._drag = None
        self._last = QPointF()
        self.message = "Arrastrá una carpeta o EXRs acá"
        self.label_a = "ORIGINAL"
        self.label_b = "DLSS 5"

    # ------------------------------------------------------------- content
    def set_images(self, a: np.ndarray | None, b: np.ndarray | None):
        self.a = to_qimage(a) if a is not None else None
        self.b = to_qimage(b) if b is not None else None
        self.update()

    def set_b(self, b: np.ndarray | None):
        self.b = to_qimage(b) if b is not None else None
        self.update()

    def fit(self):
        self._fit = True
        self.update()

    # ------------------------------------------------------------ geometry
    def _img_rect(self) -> QRectF:
        img = self.a or self.b
        if img is None:
            return QRectF()
        w, h = img.width(), img.height()
        if self._fit:
            z = min(self.width() / w, self.height() / h) * 0.98
            self.zoom = z
            self.offset = QPointF((self.width() - w * z) / 2, (self.height() - h * z) / 2)
        return QRectF(self.offset.x(), self.offset.y(), w * self.zoom, h * self.zoom)

    def _split_x(self, r: QRectF) -> float:
        return r.left() + r.width() * self.split

    # --------------------------------------------------------------- paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(18, 18, 20))
        r = self._img_rect()
        if r.isNull():
            p.setPen(QColor(120, 120, 128))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 1.0)
        sx = self._split_x(r)
        if self.b is not None:
            p.drawImage(r, self.b)
        if self.a is not None:
            if self.b is not None:
                p.save()
                p.setClipRect(QRectF(r.left(), r.top(), sx - r.left(), r.height()))
                p.drawImage(r, self.a)
                p.restore()
            else:
                p.drawImage(r, self.a)
        if self.a is not None and self.b is not None:
            p.setPen(QPen(QColor(255, 196, 0), 1.5))
            p.drawLine(QPointF(sx, r.top()), QPointF(sx, r.bottom()))
            p.setBrush(QColor(255, 196, 0))
            p.drawEllipse(QPointF(sx, r.center().y()), 5, 5)
            f = QFont(self.font())
            f.setPointSize(8)
            f.setBold(True)
            p.setFont(f)
            self._tag(p, QPointF(r.left() + 8, r.top() + 8), self.label_a, left=True)
            self._tag(p, QPointF(r.right() - 8, r.top() + 8), self.label_b, left=False)
        p.setPen(QColor(150, 150, 158))
        p.drawText(8, self.height() - 8, f"{self.zoom * 100:.0f}%")

    def _tag(self, p: QPainter, pt: QPointF, text: str, left: bool):
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 12
        x = pt.x() if left else pt.x() - w
        rr = QRectF(x, pt.y(), w, fm.height() + 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 160))
        p.drawRoundedRect(rr, 4, 4)
        p.setPen(QColor(230, 230, 235))
        p.drawText(rr, Qt.AlignmentFlag.AlignCenter, text)

    # --------------------------------------------------------------- input
    def mousePressEvent(self, e):
        r = self._img_rect()
        self._last = e.position()
        if e.button() == Qt.MouseButton.LeftButton and not r.isNull() and self.b is not None \
                and abs(e.position().x() - self._split_x(r)) < 12:
            self._drag = "split"
        elif e.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._drag = "pan"
        elif e.button() == Qt.MouseButton.RightButton:
            self._drag = "splitjump"
            self._set_split_from(e.position().x())

    def _set_split_from(self, x: float):
        r = self._img_rect()
        if r.width() > 0:
            self.split = float(np.clip((x - r.left()) / r.width(), 0, 1))
            self.update()

    def mouseMoveEvent(self, e):
        r = self._img_rect()
        if self._drag in ("split", "splitjump"):
            self._set_split_from(e.position().x())
        elif self._drag == "pan":
            self._fit = False
            self.offset += e.position() - self._last
            self.update()
        self._last = e.position()
        img = self.a or self.b
        if img is not None and r.width() > 0:
            px = int((e.position().x() - r.left()) / self.zoom)
            py = int((e.position().y() - r.top()) / self.zoom)
            if 0 <= px < img.width() and 0 <= py < img.height():
                self.pixelInfo.emit(f"x {px}  y {py}")
        cur = Qt.CursorShape.SplitHCursor if (not r.isNull() and self.b is not None and
                                               abs(e.position().x() - self._split_x(r)) < 12) \
            else Qt.CursorShape.ArrowCursor
        self.setCursor(cur)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def mouseDoubleClickEvent(self, _):
        self.fit()

    def wheelEvent(self, e):
        r = self._img_rect()
        if r.isNull():
            return
        self._fit = False
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        pos = e.position()
        self.offset = pos - (pos - self.offset) * f
        self.zoom *= f
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_F:
            self.fit()
        elif k == Qt.Key.Key_1:
            img = self.a or self.b
            if img is not None:
                self._fit = False
                self.zoom = 1.0
                self.offset = QPointF((self.width() - img.width()) / 2, (self.height() - img.height()) / 2)
                self.update()
        else:
            super().keyPressEvent(e)
