"""Bars shared by every tab, so the same control is always in the same place.

Top bar     [open folder] [open files] | Layer: | Input: ......... title ......... [Download dependencies]
Exposure    Exposure  ────────●────────  +0.0 EV  ↺        (directly above the viewport)
Bottom bar  info · status ......... ‹ 1/3 › ──●── [extra] [Preview  P] [Process sequence]
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSlider

from . import theme
from .color import INPUT_SPACES
from .widgets import DD, Combo, Num, ib


def vline() -> QFrame:
    f = QFrame()
    f.setObjectName("vline")
    f.setFixedSize(1, 20)
    return f


class SourceBar(QFrame):
    def __init__(self, download_tip: str):
        super().__init__()
        self.setObjectName("appbar")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)
        self.b_folder = ib(theme.icon("folder"), "Open folder with EXRs  (Ctrl+O)")
        self.b_files = ib(theme.icon("files"), "Open EXR files")
        self.cb_layer = Combo()
        self.cb_layer.setMinimumWidth(110)
        self.cb_space = Combo()
        self.cb_space.addItems(list(INPUT_SPACES))
        self.cb_space.setCurrentText("ACEScg (AP1)")
        self.lbl_title = QLabel("")
        self.lbl_title.setObjectName("title")
        self.b_download = QPushButton("Download dependencies")
        self.b_download.setIcon(theme.icon("update", size=16))
        self.b_download.setToolTip(download_tip)
        for w in (self.b_folder, self.b_files, vline(), DD("Layer:", self.cb_layer),
                  DD("Input:", self.cb_space)):
            h.addWidget(w)
        h.addStretch(1)
        h.addWidget(self.lbl_title)
        h.addStretch(1)
        h.addWidget(self.b_download)

    def set_layers(self, layers: list[str], current: str | None) -> None:
        self.cb_layer.blockSignals(True)
        self.cb_layer.clear()
        for name in layers:
            self.cb_layer.addItem(name or "rgba", name)
        if layers:
            self.cb_layer.setCurrentIndex(max(0, self.cb_layer.findData(current)))
        self.cb_layer.blockSignals(False)

    def layer(self) -> str | None:
        return self.cb_layer.currentData() if self.cb_layer.count() else None


class ExposureBar(QFrame):
    """Exposure slider above the viewport. Slider covers ±6 EV; the number accepts ±10."""
    valueChanged = Signal(float)
    SLIDER_EV = 6.0

    def __init__(self, tip: str):
        super().__init__()
        self.setObjectName("expbar")
        self.setToolTip(tip)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 4, 10, 4)
        h.setSpacing(10)
        lbl = QLabel("Exposure")
        lbl.setObjectName("expLabel")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("exp")
        n = int(self.SLIDER_EV * 10)
        self.slider.setRange(-n, n)
        self.slider.setPageStep(10)
        self.slider.setFixedWidth(320)
        self.num = Num(-10, 10, 0.0, 0.1, 1, width=74, suffix=" EV")
        self.b_reset = QPushButton("0")
        self.b_reset.setObjectName("sm")
        self.b_reset.setToolTip("Reset exposure to 0 EV  (or double-click the slider)")
        self.b_reset.setFixedWidth(28)
        h.addWidget(lbl)
        h.addWidget(self.slider)
        h.addWidget(self.num)
        h.addWidget(self.b_reset)
        h.addStretch(1)
        self.slider.valueChanged.connect(lambda v: self.num.setValue(v / 10.0))
        self.num.valueChanged.connect(self._from_num)
        self.b_reset.clicked.connect(lambda: self.setValue(0.0))
        self.slider.mouseDoubleClickEvent = lambda e: self.setValue(0.0)

    def _from_num(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(max(-self.SLIDER_EV, min(self.SLIDER_EV, v)) * 10)))
        self.slider.blockSignals(False)
        self.valueChanged.emit(float(v))

    def value(self) -> float:
        return float(self.num.value())

    def setValue(self, v: float) -> None:
        self.num.setValue(float(v))


class TransportBar(QFrame):
    """Bottom bar: info · status … frame nav, optional extra widget, Preview, Process, Cancel."""

    def __init__(self, preview_tip: str):
        super().__init__()
        self.setObjectName("statusbar")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 5, 10, 5)
        h.setSpacing(8)
        self.lay = h
        self.lbl_info = QLabel("")
        self.lbl_info.setObjectName("info")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(160)
        self.bar.hide()
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("status")
        self.b_prev = ib(theme.icon("prev"), "Previous frame  (←)")
        self.b_next = ib(theme.icon("next"), "Next frame  (→)")
        for b in (self.b_prev, self.b_next):
            b.setFixedSize(28, 28)
        self.lbl_nav = QLabel("0 / 0")
        self.lbl_nav.setObjectName("nav")
        self.lbl_nav.setMinimumWidth(64)
        self.lbl_nav.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setFixedWidth(240)
        self.slider.setEnabled(False)
        self.b_preview = QPushButton("Preview  P")
        self.b_preview.setToolTip(preview_tip)
        self.b_run = QPushButton("Process sequence")
        self.b_run.setObjectName("primary")
        self.b_cancel = QPushButton("Cancel")
        self.b_cancel.setObjectName("danger")
        self.b_cancel.hide()
        h.addWidget(self.lbl_info)
        h.addWidget(self.bar)
        h.addWidget(self.lbl_status, 1)
        for w in (self.b_prev, self.lbl_nav, self.b_next, self.slider):
            h.addWidget(w)
        h.addSpacing(6)
        self._extra_at = h.count()
        h.addWidget(self.b_preview)
        h.addWidget(self.b_run)
        h.addWidget(self.b_cancel)

    def add_extra(self, w) -> None:
        self.lay.insertWidget(self._extra_at, w)
        self._extra_at += 1

    def set_status(self, text: str, kind: str = "") -> None:
        self.lbl_status.setText(text)
        self.lbl_status.setProperty("kind", kind)
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)
