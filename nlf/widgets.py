"""Small widgets: draggable numbers, collapsible cards, segmented control, pills."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)


# ----------------------------------------------------------- draggable numbers
class _Scrubber(QObject):
    """Drag left/right on the number to change it (Shift = fine, Ctrl = coarse).
    A click without dragging edits the value as text."""

    def __init__(self, spin: QAbstractSpinBox):
        super().__init__(spin)
        self.spin = spin
        self.press: QPoint | None = None
        self.start = 0.0
        self.dragging = False
        le = spin.lineEdit()
        le.installEventFilter(self)
        le.setCursor(Qt.CursorShape.SizeHorCursor)

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
            if self.spin.lineEdit().hasFocus():
                return False
            self.press = e.globalPosition().toPoint()
            self.start = float(self.spin.value())
            self.dragging = False
            return True
        if t == QEvent.Type.MouseMove and self.press is not None:
            dx = e.globalPosition().toPoint().x() - self.press.x()
            if not self.dragging and abs(dx) > 3:
                self.dragging = True
            if self.dragging:
                step = self.spin.singleStep()
                mods = e.modifiers()
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    step *= 0.1
                elif mods & Qt.KeyboardModifier.ControlModifier:
                    step *= 10
                self.spin.setValue(self.start + round(dx / 4) * step)
            return True
        if t == QEvent.Type.MouseButtonRelease and self.press is not None:
            if not self.dragging:
                le = self.spin.lineEdit()
                le.setFocus()
                le.selectAll()
                le.setCursor(Qt.CursorShape.IBeamCursor)
            self.press = None
            self.dragging = False
            return True
        if t == QEvent.Type.FocusOut:
            self.spin.lineEdit().setCursor(Qt.CursorShape.SizeHorCursor)
        return False


def _num_common(s: QAbstractSpinBox, width: int):
    s.setObjectName("num")
    s.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    s.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    s.setKeyboardTracking(False)
    s.setFixedWidth(width)
    s.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    _Scrubber(s)


class Num(QDoubleSpinBox):
    def __init__(self, lo: float, hi: float, val: float, step: float = 0.01, dec: int = 2,
                 width: int = 76, suffix: str = ""):
        super().__init__()
        self.setRange(lo, hi)
        self.setDecimals(dec)
        self.setSingleStep(step)
        self.setValue(val)
        if suffix:
            self.setSuffix(suffix)
        _num_common(self, width)

    def wheelEvent(self, e):  # don't steal the panel scroll unless focused
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class INum(QSpinBox):
    def __init__(self, lo: int, hi: int, val: int, width: int = 64):
        super().__init__()
        self.setRange(lo, hi)
        self.setValue(val)
        _num_common(self, width)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class Combo(QComboBox):
    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


# -------------------------------------------------------------- segmented
class Seg(QFrame):
    changed = Signal(int)

    def __init__(self, items: list[str], index: int = 0):
        super().__init__()
        self.setObjectName("seg")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.items = items
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.setIndex(index)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return max(0, self.group.checkedId())

    def setIndex(self, i: int):
        b = self.group.button(int(i))
        if b:
            b.setChecked(True)

    def text(self) -> str:
        return self.items[self.index()]

    def setText(self, t: str):
        if t in self.items:
            self.setIndex(self.items.index(t))


def pill(text: str, checked: bool = False, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("pill")
    b.setCheckable(True)
    b.setChecked(checked)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


# ------------------------------------------------------------- panel cards
class Section(QFrame):
    """Collapsible card like 3D Lite Fast's right panel: ▾ TITLE ........ status"""

    def __init__(self, title: str, closed: bool = False):
        super().__init__()
        self.setObjectName("sec")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.btn = QPushButton()
        self.btn.setObjectName("secHead")
        self.btn.setFlat(True)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.title = title.upper()
        self.st = QLabel("")
        self.st.setObjectName("secSt")
        head.addWidget(self.btn, 1)
        head.addWidget(self.st)
        v.addLayout(head)
        self.body = QWidget()
        self.body.setObjectName("secBody")
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(10, 0, 10, 10)
        self.lay.setSpacing(6)
        v.addWidget(self.body)
        self.btn.clicked.connect(lambda: self.setClosed(self.body.isVisible()))
        self.setClosed(closed)

    def setClosed(self, closed: bool):
        self.body.setVisible(not closed)
        self.btn.setText(("▸  " if closed else "▾  ") + self.title)

    def setStatus(self, s: str):
        self.st.setText(s)

    def row(self, label: str, *widgets, stretch_label: bool = True) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        if label:
            lb = QLabel(label)
            lb.setObjectName("rowLabel")
            h.addWidget(lb)
        if stretch_label:
            h.addStretch(1)
        for w in widgets:
            if isinstance(w, QWidget):
                h.addWidget(w)
            else:
                h.addLayout(w)
        self.lay.addLayout(h)
        return h

    def kv(self, label: str) -> QLabel:
        val = QLabel("—")
        val.setObjectName("kvVal")
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val.setMinimumWidth(40)
        val.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        h = self.row(label, val, stretch_label=False)
        h.setStretch(1, 1)
        return val

    def flow(self, *widgets) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        for w in widgets:
            h.addWidget(w)
        h.addStretch(1)
        self.lay.addLayout(h)
        return h

    def note(self, text: str = "") -> QLabel:
        lb = QLabel(text)
        lb.setObjectName("note")
        lb.setWordWrap(True)
        self.lay.addWidget(lb)
        return lb


# ----------------------------------------------------- top-bar dropdowns
class DD(QFrame):
    """Photo Lite Fast style "Label: value" dropdown box."""

    def __init__(self, label: str, widget: QWidget):
        super().__init__()
        self.setObjectName("dd")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 6, 0)
        h.setSpacing(4)
        self.label = QLabel(label)
        h.addWidget(self.label)
        h.addWidget(widget)
        self.setFixedHeight(30)


def ib(icon, tip: str, checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setObjectName("ib")
    b.setIcon(icon)
    b.setIconSize(QSize(22, 22))
    b.setFixedSize(34, 34)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    b.setAutoRaise(True)
    return b
