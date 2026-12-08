"""Neural Lite Fast — apply DLSS 5 Neural Rendering to EXR sequences."""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSlider, QSpinBox, QSplitter, QToolButton,
    QVBoxLayout, QWidget,
)

from nlf import APP_NAME, __version__, exr_io, pipeline
from nlf.color import INPUT_SPACES, TONE_MODES, ViewTransform
from nlf.engine import STYLES, EngineError, NRParams, Video2DlssnrEngine
from nlf.viewer import ABViewer


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


SETTINGS_FILE = app_dir() / "settings.json"


def _arrow_dir() -> str:
    """Write small SVG arrows used by the stylesheet (spin boxes / combos)."""
    import tempfile
    d = Path(tempfile.gettempdir()) / "neurallitefast_ui"
    d.mkdir(exist_ok=True)
    arrows = {
        "up": "M1 6 L5 2 L9 6", "down": "M1 2 L5 6 L9 2",
    }
    for name, path in arrows.items():
        for state, color in (("", "#b8b8c2"), ("_hover", "#ffc400"), ("_off", "#55555e")):
            (d / f"{name}{state}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="8" viewBox="0 0 10 8">'
                f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.6" '
                f'stroke-linecap="round" stroke-linejoin="round"/></svg>', encoding="utf-8")
    return d.as_posix()

STYLE_SHEET = """
* { font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 9pt; color: #d8d8de; }
QMainWindow, QWidget { background: #1c1c20; }
QGroupBox { border: 1px solid #2e2e35; border-radius: 6px; margin-top: 14px; padding: 8px 6px 6px 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #ffc400; font-weight: 600; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QListWidget {
  background: #26262c; border: 1px solid #34343c; border-radius: 4px; padding: 3px; selection-background-color: #5a4a00; }
QListWidget::item:selected { background: #4a3d00; color: #fff; }
QPushButton, QToolButton { background: #2c2c33; border: 1px solid #3a3a43; border-radius: 4px; padding: 5px 10px; }
QPushButton:hover, QToolButton:hover { background: #36363e; }
QPushButton:disabled { color: #66666e; }
QPushButton#primary { background: #ffc400; color: #111; font-weight: 700; border: none; }
QPushButton#primary:hover { background: #ffd23f; }
QPushButton#primary:disabled { background: #5a4a10; color: #222; }
QProgressBar { background: #26262c; border: 1px solid #34343c; border-radius: 4px; text-align: center; height: 16px; }
QProgressBar::chunk { background: #ffc400; border-radius: 3px; }
QSlider::groove:horizontal { height: 4px; background: #34343c; border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; margin: -5px 0; background: #ffc400; border-radius: 6px; }
QScrollArea { border: none; }
QAbstractSpinBox { padding-right: 20px; min-height: 20px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
  subcontrol-origin: border; width: 18px; border: none; border-left: 1px solid #34343c; background: #2c2c33; }
QAbstractSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 4px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 4px;
  border-top: 1px solid #34343c; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: #3a3a43; }
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed { background: #4a3d00; }
QAbstractSpinBox::up-arrow { image: url(@ARROWS@/up.svg); width: 10px; height: 8px; }
QAbstractSpinBox::up-arrow:hover { image: url(@ARROWS@/up_hover.svg); }
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off { image: url(@ARROWS@/up_off.svg); }
QAbstractSpinBox::down-arrow { image: url(@ARROWS@/down.svg); width: 10px; height: 8px; }
QAbstractSpinBox::down-arrow:hover { image: url(@ARROWS@/down_hover.svg); }
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off { image: url(@ARROWS@/down_off.svg); }
QAbstractSpinBox:disabled { color: #66666e; }
QComboBox { padding-right: 20px; min-height: 20px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 18px;
  border: none; border-left: 1px solid #34343c; }
QComboBox::down-arrow { image: url(@ARROWS@/down.svg); width: 10px; height: 8px; }
QComboBox::down-arrow:hover { image: url(@ARROWS@/down_hover.svg); }
QComboBox QAbstractItemView { background: #26262c; border: 1px solid #3a3a43; selection-background-color: #4a3d00; }
QPushButton#reset { color: #ff9f43; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3a3a43; border-radius: 4px; min-height: 30px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #4a4a54; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #3a3a43; border-radius: 4px; min-width: 30px; margin: 2px; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #4a4a54; border-radius: 3px; background: #26262c; }
QCheckBox::indicator:checked { background: #ffc400; border-color: #ffc400; }
QLabel#hint { color: #8a8a94; }
QLabel#stale { color: #ff9f43; }
"""


# --------------------------------------------------------------------- workers
class Worker(QThread):
    log = Signal(str)
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.cancel = threading.Event()

    def run(self):
        try:
            self.done.emit(self.fn(*self.args, self.log.emit, self.progress.emit, self.cancel))
        except (EngineError, RuntimeError, ValueError, OSError) as e:
            self.failed.emit(str(e))
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


def dspin(lo, hi, val, step=0.05, dec=2) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(dec)
    s.setValue(val)
    s.setKeyboardTracking(False)
    return s


# ------------------------------------------------------------------ main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__} — DLSS 5 for EXR")
        self.resize(1500, 900)
        self.setAcceptDrops(True)

        self.files: list[Path] = []
        self.frame: pipeline.Frame | None = None
        self.frame_key = None
        self.nr_cache: dict = {}
        self.worker: Worker | None = None

        self._build_ui()
        self._load_settings()
        self._wire()
        self._update_engine_status()

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        # left: sequence
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6)
        row = QHBoxLayout()
        self.btn_folder = QPushButton("Open folder")
        self.btn_files = QPushButton("EXRs…")
        self.btn_clear = QToolButton(text="✕")
        row.addWidget(self.btn_folder)
        row.addWidget(self.btn_files)
        row.addWidget(self.btn_clear)
        lv.addLayout(row)
        self.list = QListWidget()
        lv.addWidget(self.list, 1)
        form = QFormLayout()
        self.cb_layer = QComboBox()
        form.addRow("Beauty layer", self.cb_layer)
        lv.addLayout(form)
        self.lbl_info = QLabel("—")
        self.lbl_info.setObjectName("hint")
        self.lbl_info.setWordWrap(True)
        lv.addWidget(self.lbl_info)

        # center: viewer
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 6, 0, 6)
        self.viewer = ABViewer()
        cv.addWidget(self.viewer, 1)
        frow = QHBoxLayout()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.lbl_frame = QLabel("0 / 0")
        self.lbl_frame.setMinimumWidth(90)
        self.lbl_px = QLabel("")
        self.lbl_px.setObjectName("hint")
        frow.addWidget(self.slider, 1)
        frow.addWidget(self.lbl_frame)
        frow.addWidget(self.lbl_px)
        cv.addLayout(frow)
        prow = QHBoxLayout()
        self.btn_preview = QPushButton("Preview frame  (P)")
        self.chk_auto = QCheckBox("Auto preview")
        self.lbl_stale = QLabel("")
        self.lbl_stale.setObjectName("stale")
        prow.addWidget(self.btn_preview)
        prow.addWidget(self.chk_auto)
        prow.addWidget(self.lbl_stale, 1)
        prow.addWidget(QLabel("Mix"))
        self.sl_mix = QSlider(Qt.Orientation.Horizontal)
        self.sl_mix.setRange(0, 100)
        self.sl_mix.setValue(100)
        self.sl_mix.setFixedWidth(180)
        self.lbl_mix = QLabel("100%")
        self.lbl_mix.setMinimumWidth(36)
        prow.addWidget(self.sl_mix)
        prow.addWidget(self.lbl_mix)
        cv.addLayout(prow)

        # right: settings
        right_inner = QWidget()
        rv = QVBoxLayout(right_inner)
        rv.setContentsMargins(6, 0, 6, 6)

        g = QGroupBox("Color (EXR → display)")
        f = QFormLayout(g)
        self.cb_space = QComboBox()
        self.cb_space.addItems(list(INPUT_SPACES))
        self.sp_exp = dspin(-8, 8, 0.0, 0.25)
        self.cb_tone = QComboBox()
        self.cb_tone.addItems(TONE_MODES)
        self.sp_knee = dspin(0.3, 0.95, 0.75, 0.05)
        f.addRow("Input space", self.cb_space)
        f.addRow("Exposure (stops)", self.sp_exp)
        f.addRow("Highlights", self.cb_tone)
        f.addRow("Knee", self.sp_knee)
        rv.addWidget(g)

        g = QGroupBox("DLSS 5 Neural Rendering")
        f = QFormLayout(g)
        self.cb_style = QComboBox()
        self.cb_style.addItems(STYLES)
        self.sp_preset = QSpinBox()
        self.sp_preset.setRange(0, 3)
        self.sp_int = dspin(0, 2, 1.0)
        self.sp_struct = dspin(0, 2, 1.0)
        self.sp_tone = dspin(0, 2, 1.0)
        self.sp_detail = dspin(0, 2, 1.0)
        self.sp_color = dspin(0, 1, 1.0)
        skin_row = QHBoxLayout()
        self.chk_skin = QCheckBox("model")
        self.chk_skin.setChecked(True)
        self.sp_skin = dspin(0, 2, 1.0)
        self.sp_skin.setEnabled(False)
        skin_row.addWidget(self.sp_skin, 1)
        skin_row.addWidget(self.chk_skin)
        self.chk_mask = QCheckBox("Auto mask (semantic)")
        self.chk_ui = QCheckBox("UI correction")
        self.sp_passes = QSpinBox()
        self.sp_passes.setRange(1, 4)
        f.addRow("Style", self.cb_style)
        f.addRow("Preset", self.sp_preset)
        f.addRow("Intensity", self.sp_int)
        f.addRow("Local structure", self.sp_struct)
        f.addRow("Local tone", self.sp_tone)
        f.addRow("Detail", self.sp_detail)
        f.addRow("Color", self.sp_color)
        f.addRow("Skin", skin_row)
        f.addRow("", self.chk_mask)
        f.addRow("", self.chk_ui)
        f.addRow("Passes", self.sp_passes)
        rv.addWidget(g)

        g = QGroupBox("Apply")
        f = QFormLayout(g)
        self.cb_apply = QComboBox()
        self.cb_apply.addItems(pipeline.APPLY_MODES)
        f.addRow("Mode", self.cb_apply)
        rv.addWidget(g)

        g = QGroupBox("Output")
        f = QFormLayout(g)
        orow = QHBoxLayout()
        self.ed_out = QLineEdit()
        self.btn_out = QToolButton(text="…")
        orow.addWidget(self.ed_out, 1)
        orow.addWidget(self.btn_out)
        self.ed_suffix = QLineEdit("_nr")
        self.chk_keep = QCheckBox("Keep other layers/AOVs")
        self.chk_keep.setChecked(True)
        self.chk_orig = QCheckBox("Add 'orig' layer")
        self.chk_half = QCheckBox("Half float (16 bit)")
        self.chk_half.setChecked(True)
        self.cb_comp = QComboBox()
        self.cb_comp.addItems(exr_io.COMPRESSIONS)
        rrow = QHBoxLayout()
        self.sp_from = QSpinBox()
        self.sp_to = QSpinBox()
        rrow.addWidget(self.sp_from)
        rrow.addWidget(QLabel("to"))
        rrow.addWidget(self.sp_to)
        self.chk_perframe = QCheckBox("One call per frame (slower)")
        f.addRow("Folder", orow)
        f.addRow("Suffix", self.ed_suffix)
        f.addRow("", self.chk_keep)
        f.addRow("", self.chk_orig)
        f.addRow("", self.chk_half)
        f.addRow("Compression", self.cb_comp)
        f.addRow("Range (index)", rrow)
        f.addRow("", self.chk_perframe)
        rv.addWidget(g)

        g = QGroupBox("Engine")
        f = QFormLayout(g)
        erow = QHBoxLayout()
        self.ed_exe = QLineEdit()
        self.ed_exe.setPlaceholderText("video2dlssnr.exe")
        self.btn_exe = QToolButton(text="…")
        erow.addWidget(self.ed_exe, 1)
        erow.addWidget(self.btn_exe)
        self.chk_spoof = QCheckBox("Arch spoof (RTX 20/30/40 → 50)")
        self.chk_spoof.setChecked(True)
        self.ed_extra = QLineEdit()
        self.ed_extra.setPlaceholderText("extra arguments")
        self.btn_probe = QPushButton("Test engine")
        self.lbl_engine = QLabel("")
        self.lbl_engine.setWordWrap(True)
        self.lbl_engine.setObjectName("hint")
        f.addRow("Executable", erow)
        f.addRow("", self.chk_spoof)
        f.addRow("Extra", self.ed_extra)
        f.addRow("", self.btn_probe)
        f.addRow(self.lbl_engine)
        rv.addWidget(g)
        self.btn_reset = QPushButton("Reset all settings to defaults")
        self.btn_reset.setObjectName("reset")
        rv.addWidget(self.btn_reset)
        rv.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(right_inner)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(right_inner.sizeHint().width() + 24)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(center)
        split.addWidget(scroll)
        split.setSizes([260, 900, 340])
        split.setStretchFactor(1, 1)

        # bottom
        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(6, 0, 6, 6)
        brow = QHBoxLayout()
        self.btn_run = QPushButton("Process sequence")
        self.btn_run.setObjectName("primary")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("hint")
        self.btn_log = QToolButton(text="Log ▾")
        self.btn_log.setCheckable(True)
        brow.addWidget(self.btn_run)
        brow.addWidget(self.btn_cancel)
        brow.addWidget(self.bar, 1)
        brow.addWidget(self.lbl_status)
        brow.addWidget(self.btn_log)
        bv.addLayout(brow)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setFixedHeight(150)
        self.log.setVisible(False)
        bv.addWidget(self.log)

        root = QWidget()
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(split, 1)
        v.addWidget(bottom)
        self.setCentralWidget(root)

        act = QAction(self)
        act.setShortcut(QKeySequence("P"))
        act.triggered.connect(self.run_preview)
        self.addAction(act)
        for key, d in (("Left", -1), ("Right", 1)):
            a = QAction(self)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, d=d: self.slider.setValue(self.slider.value() + d))
            self.addAction(a)

        self.color_timer = QTimer(self, singleShot=True, interval=250)
        self.auto_timer = QTimer(self, singleShot=True, interval=700)

    def _wire(self):
        self.btn_folder.clicked.connect(self.open_folder)
        self.btn_files.clicked.connect(self.open_files)
        self.btn_clear.clicked.connect(lambda: self.set_files([]))
        self.list.currentRowChanged.connect(lambda r: r >= 0 and self.slider.setValue(r))
        self.slider.valueChanged.connect(self.on_frame)
        self.cb_layer.currentIndexChanged.connect(lambda _: self.color_timer.start())
        for w in (self.cb_space, self.cb_tone):
            w.currentIndexChanged.connect(lambda _: self.color_timer.start())
        for w in (self.sp_exp, self.sp_knee):
            w.valueChanged.connect(lambda _: self.color_timer.start())
        self.color_timer.timeout.connect(self.reload_frame)
        nr_widgets_d = (self.sp_int, self.sp_struct, self.sp_tone, self.sp_detail, self.sp_color,
                        self.sp_skin)
        for w in nr_widgets_d:
            w.valueChanged.connect(self.on_nr_changed)
        for w in (self.sp_preset, self.sp_passes):
            w.valueChanged.connect(self.on_nr_changed)
        self.cb_style.currentIndexChanged.connect(self.on_nr_changed)
        for w in (self.chk_mask, self.chk_ui, self.chk_spoof):
            w.toggled.connect(self.on_nr_changed)
        self.ed_extra.editingFinished.connect(self.on_nr_changed)
        self.chk_skin.toggled.connect(lambda c: (self.sp_skin.setEnabled(not c), self.on_nr_changed()))
        self.sl_mix.valueChanged.connect(self.on_mix)
        self.cb_apply.currentIndexChanged.connect(lambda _: self.refresh_b())
        self.btn_preview.clicked.connect(self.run_preview)
        self.auto_timer.timeout.connect(self.run_preview)
        self.btn_out.clicked.connect(self.pick_out)
        self.btn_exe.clicked.connect(self.pick_exe)
        self.ed_exe.editingFinished.connect(self._update_engine_status)
        self.btn_probe.clicked.connect(self.probe)
        self.btn_reset.clicked.connect(self.reset_defaults)
        self.btn_run.clicked.connect(self.run_batch)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_log.toggled.connect(self.log.setVisible)
        self.viewer.pixelInfo.connect(self.lbl_px.setText)

    # ----------------------------------------------------------- settings
    def vt(self) -> ViewTransform:
        return ViewTransform(self.cb_space.currentText(), self.sp_exp.value(),
                             self.cb_tone.currentText(), self.sp_knee.value())

    def nr(self) -> NRParams:
        return NRParams(preset=self.sp_preset.value(), style=self.cb_style.currentIndex(),
                        intensity=self.sp_int.value(), local_structure=self.sp_struct.value(),
                        local_tone=self.sp_tone.value(),
                        skin=-1.0 if self.chk_skin.isChecked() else self.sp_skin.value(),
                        detail=self.sp_detail.value(), color=self.sp_color.value(),
                        auto_mask=self.chk_mask.isChecked(), ui_correction=self.chk_ui.isChecked(),
                        arch_spoof=self.chk_spoof.isChecked(), passes=self.sp_passes.value(),
                        extra_args=self.ed_extra.text())

    def outs(self) -> pipeline.OutputSettings:
        return pipeline.OutputSettings(
            apply_mode=self.cb_apply.currentText(), mix=self.sl_mix.value() / 100.0,
            keep_other_layers=self.chk_keep.isChecked(), add_orig_layer=self.chk_orig.isChecked(),
            half=self.chk_half.isChecked(), compression=self.cb_comp.currentText(),
            suffix=self.ed_suffix.text().strip())

    def engine(self) -> Video2DlssnrEngine:
        return Video2DlssnrEngine(self.ed_exe.text().strip())

    def _default_exe(self) -> str:
        for c in (app_dir() / "engine" / "video2dlssnr.exe", app_dir() / "video2dlssnr.exe"):
            if c.is_file():
                return str(c)
        return ""

    @staticmethod
    def _set_combo(cb: QComboBox, value, default: str):
        i = cb.findText(str(value)) if value is not None else -1
        cb.setCurrentIndex(i if i >= 0 else max(0, cb.findText(default)))

    def _load_settings(self):
        s = {}
        try:
            s = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self._apply_settings(s)
        if "geometry" in s:
            try:
                self.restoreGeometry(bytes.fromhex(s["geometry"]))
            except ValueError:
                pass

    def reset_defaults(self):
        r = QMessageBox.question(
            self, APP_NAME,
            "Reset all settings (color, DLSS 5, apply and output options) to their defaults?\n\n"
            "The engine path and the output folder are kept.")
        if r != QMessageBox.StandardButton.Yes:
            return
        self._apply_settings({"exe": self.ed_exe.text().strip(), "last_dir": self.last_dir})
        self._save_settings()
        self.lbl_status.setText("Settings reset to defaults")

    def _apply_settings(self, s: dict):
        self.ed_exe.setText(s.get("exe") or self._default_exe())
        self._set_combo(self.cb_space, s.get("space"), "ACEScg (AP1)")
        self.sp_exp.setValue(s.get("exposure", 0.0))
        self._set_combo(self.cb_tone, s.get("tone"), TONE_MODES[0])
        self.sp_knee.setValue(s.get("knee", 0.75))
        nr = s.get("nr", {})
        d = NRParams(**{k: v for k, v in nr.items() if k in NRParams.__dataclass_fields__})
        self.sp_preset.setValue(d.preset)
        self.cb_style.setCurrentIndex(d.style)
        self.sp_int.setValue(d.intensity)
        self.sp_struct.setValue(d.local_structure)
        self.sp_tone.setValue(d.local_tone)
        self.sp_detail.setValue(d.detail)
        self.sp_color.setValue(d.color)
        self.chk_skin.setChecked(d.skin <= -1.0)
        if d.skin > -1.0:
            self.sp_skin.setValue(d.skin)
        self.chk_mask.setChecked(d.auto_mask)
        self.chk_ui.setChecked(d.ui_correction)
        self.chk_spoof.setChecked(d.arch_spoof)
        self.sp_passes.setValue(d.passes)
        self.ed_extra.setText(d.extra_args)
        self._set_combo(self.cb_apply, s.get("apply"), pipeline.APPLY_MODES[0])
        self.ed_suffix.setText(s.get("suffix", "_nr"))
        self.chk_keep.setChecked(s.get("keep", True))
        self.chk_orig.setChecked(s.get("orig", False))
        self.chk_half.setChecked(s.get("half", True))
        self._set_combo(self.cb_comp, s.get("compression"), "ZIP")
        self.chk_perframe.setChecked(s.get("per_frame", False))
        self.chk_auto.setChecked(s.get("auto_preview", False))
        self.sl_mix.setValue(int(s.get("mix", 100)))
        self.last_dir = s.get("last_dir", "")

    def _save_settings(self):
        s = {
            "exe": self.ed_exe.text().strip(), "space": self.cb_space.currentText(),
            "exposure": self.sp_exp.value(), "tone": self.cb_tone.currentText(),
            "knee": self.sp_knee.value(), "nr": asdict(self.nr()),
            "apply": self.cb_apply.currentText(), "suffix": self.ed_suffix.text(),
            "keep": self.chk_keep.isChecked(), "orig": self.chk_orig.isChecked(),
            "half": self.chk_half.isChecked(), "compression": self.cb_comp.currentText(),
            "per_frame": self.chk_perframe.isChecked(), "auto_preview": self.chk_auto.isChecked(),
            "mix": self.sl_mix.value(),
            "last_dir": self.last_dir, "geometry": bytes(self.saveGeometry()).hex(),
        }
        try:
            SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.cancel.set()
            self.worker.wait(5000)
        self._save_settings()
        super().closeEvent(e)

    # -------------------------------------------------------------- files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls()]
        self.set_files(exr_io.collect_exrs(paths))

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with EXRs", self.last_dir)
        if d:
            self.set_files(exr_io.collect_exrs([d]))

    def open_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "EXRs", self.last_dir, "OpenEXR (*.exr)")
        if fs:
            self.set_files(exr_io.collect_exrs(fs))

    def set_files(self, files: list[Path]):
        self.files = files
        self.nr_cache.clear()
        self.frame = None
        self.frame_key = None
        self.list.clear()
        self.list.addItems([f.name for f in files])
        n = len(files)
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, n - 1))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.slider.setEnabled(n > 1)
        for sp in (self.sp_from, self.sp_to):
            sp.setRange(0, max(0, n - 1))
        self.sp_from.setValue(0)
        self.sp_to.setValue(max(0, n - 1))
        self.cb_layer.blockSignals(True)
        self.cb_layer.clear()
        if not files:
            self.viewer.set_images(None, None)
            self.lbl_info.setText("—")
            self.lbl_frame.setText("0 / 0")
            self.cb_layer.blockSignals(False)
            return
        self.last_dir = str(files[0].parent)
        if not self.ed_out.text():
            self.ed_out.setText(str(files[0].parent))
        try:
            img = exr_io.read_exr(files[0], header_only=True)
            for layer in exr_io.rgb_layers(img):
                self.cb_layer.addItem(layer or "rgba (main)", layer)
            beauty = exr_io.guess_beauty(img)
            self.cb_layer.setCurrentIndex(max(0, self.cb_layer.findData(beauty)))
            names = [l or "rgba" for l in img.layers]
            more = f" (+{img.extra_parts} parts ignored)" if img.extra_parts else ""
            self.lbl_info.setText(f"{n} frame(s) · {img.width}×{img.height}{more}\n"
                                  f"Layers: {', '.join(names)}")
        except Exception as e:  # noqa: BLE001
            self.lbl_info.setText(f"Error reading EXR: {e}")
        self.cb_layer.blockSignals(False)
        self.on_frame(0)

    def layer(self) -> str | None:
        return self.cb_layer.currentData() if self.cb_layer.count() else None

    # -------------------------------------------------------------- frames
    def on_frame(self, i: int):
        if not self.files:
            return
        i = max(0, min(i, len(self.files) - 1))
        self.lbl_frame.setText(f"{i + 1} / {len(self.files)}")
        if self.list.currentRow() != i:
            self.list.blockSignals(True)
            self.list.setCurrentRow(i)
            self.list.blockSignals(False)
        self.reload_frame()

    def reload_frame(self):
        if not self.files:
            return
        path = self.files[self.slider.value()]
        vt = self.vt()
        key = (str(path), self.layer(), vt.key())
        if key == self.frame_key and self.frame is not None:
            self.refresh_b()
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.frame = pipeline.load_frame(path, self.layer(), vt)
            self.frame_key = key
        except Exception as e:  # noqa: BLE001
            self.frame = None
            self.viewer.message = f"Error: {e}"
            self.viewer.set_images(None, None)
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.viewer.set_images(self.frame.disp, None)
        self.refresh_b()

    def cache_key(self):
        return (self.frame_key, self.nr().key())

    def refresh_b(self):
        if self.frame is None:
            return
        nr_disp = self.nr_cache.get(self.cache_key())
        if nr_disp is None:
            self.viewer.set_b(None)
            self.lbl_stale.setText("No preview for these settings — press P"
                                   if self.nr_cache else "")
            if self.chk_auto.isChecked():
                self.auto_timer.start()
            return
        self.lbl_stale.setText("")
        vt = self.vt()
        final = pipeline.compose(self.frame, nr_disp, vt, self.outs())
        self.viewer.set_b(vt.encode(final))

    def on_nr_changed(self, *_):
        self.refresh_b()

    def on_mix(self, v):
        self.lbl_mix.setText(f"{v}%")
        self.refresh_b()

    # ------------------------------------------------------------- engine
    def _update_engine_status(self):
        probs = self.engine().check()
        self.lbl_engine.setText("✔ Engine found" if not probs else "⚠ " + "\n⚠ ".join(probs))

    def pick_exe(self):
        f, _ = QFileDialog.getOpenFileName(self, "video2dlssnr.exe", self.ed_exe.text(),
                                           "Executable (*.exe);;All (*)")
        if f:
            self.ed_exe.setText(f)
            self._update_engine_status()

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.ed_out.text())
        if d:
            self.ed_out.setText(d)

    def append_log(self, s: str):
        self.log.appendPlainText(s)

    def _busy(self, busy: bool):
        for w in (self.btn_run, self.btn_preview, self.btn_probe, self.btn_folder, self.btn_files):
            w.setEnabled(not busy)
        self.btn_cancel.setEnabled(busy)

    def _start(self, worker: Worker, on_done):
        self.worker = worker
        worker.log.connect(self.append_log)
        worker.progress.connect(lambda p, m: (self.bar.setValue(int(p * 1000)), self.lbl_status.setText(m)))
        worker.done.connect(on_done)
        worker.failed.connect(self.on_failed)
        worker.finished.connect(lambda: self._busy(False))
        self._busy(True)
        worker.start()

    def on_failed(self, msg: str):
        self.append_log("ERROR: " + msg)
        self.lbl_status.setText("Error" if msg != "Cancelled" else "Cancelled")
        if msg != "Cancelled":
            self.btn_log.setChecked(True)
            QMessageBox.warning(self, APP_NAME, msg[:1500])

    def cancel(self):
        if self.worker:
            self.worker.cancel.set()

    def _engine_ok(self) -> bool:
        probs = self.engine().check()
        if probs:
            QMessageBox.warning(self, APP_NAME, "\n".join(probs))
            return False
        return True

    def probe(self):
        if not self._engine_ok():
            return
        eng = self.engine()
        self.btn_log.setChecked(True)

        def fn(log, progress, cancel):
            eng.probe(log)
        self._start(Worker(fn), lambda _: self.lbl_status.setText("Engine OK"))

    def run_preview(self):
        if self.frame is None or (self.worker and self.worker.isRunning()):
            return
        if not self._engine_ok():
            return
        frame, nr, eng, key = self.frame, self.nr(), self.engine(), self.cache_key()
        self.lbl_status.setText("Preview…")
        self.bar.setRange(0, 0)

        def fn(log, progress, cancel):
            return pipeline.run_preview(frame, nr, eng, log, cancel)

        def done(nr_disp):
            self.bar.setRange(0, 1000)
            self.nr_cache[key] = nr_disp
            self.lbl_status.setText("Preview ready")
            self.refresh_b()
        w = Worker(fn)
        w.finished.connect(lambda: self.bar.setRange(0, 1000))
        self._start(w, done)

    def run_batch(self):
        if not self.files or not self._engine_ok():
            return
        out_dir = Path(self.ed_out.text().strip() or self.files[0].parent)
        a, b = sorted((self.sp_from.value(), self.sp_to.value()))
        files = self.files[a:b + 1]
        args = (files, self.layer(), self.vt(), self.nr(), self.outs(), out_dir, self.engine())
        per_frame = self.chk_perframe.isChecked()
        self._save_settings()
        self.bar.setValue(0)

        def fn(log, progress, cancel):
            return pipeline.run_batch(*args, log, progress, cancel, per_frame=per_frame)

        def done(written):
            self.lbl_status.setText(f"Done: {len(written)} EXR")
            QMessageBox.information(self, APP_NAME, f"Wrote {len(written)} EXR to:\n{out_dir}")
        self._start(Worker(fn), done)


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("monstervfx.neurallitefast")
        except Exception:  # noqa: BLE001
            pass
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLE_SHEET.replace("@ARROWS@", _arrow_dir()))
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.set_files(exr_io.collect_exrs(sys.argv[1:]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
