"""Neural Lite Fast — apply DLSS 5 Neural Rendering to EXR sequences."""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSlider,
    QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from nlf import APP_NAME, __version__, exr_io, pipeline, theme, updater, dependencies
from nlf.color import TONE_MODES, ViewTransform
from nlf.engine import STYLES, EngineError, NRParams, Video2DlssnrEngine
from nlf.theme import C
from nlf.viewer import ABViewer
from nlf.relight_ui import RelightingTab
from nlf.chrome import ExposureBar, SourceBar, TransportBar
from nlf import layout
from nlf.widgets import INum, Num, Combo, Section, Seg, ib, pill


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


SETTINGS_FILE = app_dir() / "settings.json"
TONE_LABELS = ["Soft (reversible)", "Clip"]
APPLY_LABELS = ["Delta", "Replace"]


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
        except (EngineError, updater.UpdateError, RuntimeError, ValueError, OSError) as e:
            self.failed.emit(str(e))
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


# ------------------------------------------------------------------ main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(theme.app_icon())
        self.resize(1560, 920)
        self.setAcceptDrops(True)

        self.files: list[Path] = []
        self.frame: pipeline.Frame | None = None
        self.frame_key = None
        self.nr_cache: dict = {}
        self.worker: Worker | None = None
        self.upd_worker: Worker | None = None
        self.offer: updater.Offer | None = None
        self.last_dir = ""
        self.check_updates_on_start = True

        self.engine_moved = layout.migrate(app_dir())
        self._build_ui()
        self._load_settings()
        self._wire()
        self._update_engine_status()
        self._update_status_texts()
        if self.check_updates_on_start:
            QTimer.singleShot(2500, lambda: self.check_updates(silent=True))

    # ================================================================== UI
    def _build_ui(self):
        # ---------------------------------------------------------- app bar
        self.src = SourceBar("Download the public video2dlssnr CLI into engine\\dlss5")
        bar = self.src
        self.b_folder, self.b_files = self.src.b_folder, self.src.b_files
        self.cb_layer, self.cb_space = self.src.cb_layer, self.src.cb_space
        self.lbl_title, self.b_download = self.src.lbl_title, self.src.b_download

        # app-wide buttons live in the tab bar corner (same place on every tab)
        self.b_gear = ib(theme.icon("gear"), "Settings")
        self.b_panel = ib(theme.icon("panel"), "Show/hide the side panel  (Tab)", checkable=True)
        self.b_panel.setChecked(True)
        self.b_full = ib(theme.icon("fullscreen"), "Fullscreen  (F11)")
        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 2, 8, 2)
        ch.setSpacing(4)
        for b in (self.b_gear, self.b_panel, self.b_full):
            ch.addWidget(b)
        self.gear_menu = QMenu(self)
        self.b_gear.clicked.connect(self._show_gear_menu)

        # ----------------------------------------------------------- viewer
        self.viewer = ABViewer()
        self.expbar = ExposureBar("Exposure before DLSS 5 — DLSS 5 works on what it sees, like a game's final frame")
        self.sp_exp = self.expbar
        viewcol = QWidget()
        vc = QVBoxLayout(viewcol)
        vc.setContentsMargins(0, 0, 0, 0)
        vc.setSpacing(0)
        vc.addWidget(self.expbar)
        vc.addWidget(self.viewer, 1)

        # ------------------------------------------------------- side panel
        inner = QWidget()
        inner.setObjectName("sideInner")
        sv = QVBoxLayout(inner)
        sv.setContentsMargins(8, 8, 8, 8)
        sv.setSpacing(6)

        s = self.sec_seq = Section("Sequence")
        self.kv_folder = s.kv("Folder")
        self.kv_frames = s.kv("Frames")
        self.kv_res = s.kv("Resolution")
        self.kv_layers = s.kv("Layers")
        self.kv_px = s.kv("Pixel")
        sv.addWidget(s)

        s = self.sec_color = Section("Color")
        self.seg_tone = Seg(TONE_LABELS)
        self.seg_tone.setToolTip("Soft: highlights come back to the EXR exactly.  Clip: hard clip at 1.0")
        self.sp_knee = Num(0.30, 0.95, 0.75, 0.01, 2)
        s.row("Highlights", self.seg_tone)
        s.row("Knee", self.sp_knee)
        s.note("DLSS 5 works on a display image. Set the exposure so the viewer looks right.")
        sv.addWidget(s)

        s = self.sec_nr = Section("DLSS 5")
        self.seg_style = Seg(STYLES)
        self.seg_preset = Seg(["0", "1", "2", "3"])
        self.sp_int = Num(0, 2, 1.0)
        self.sp_struct = Num(0, 2, 1.0)
        self.sp_tone = Num(0, 2, 1.0)
        self.sp_detail = Num(0, 2, 1.0)
        self.sp_color = Num(0, 1, 1.0)
        self.chk_skin = QCheckBox("Model default")
        self.chk_skin.setChecked(True)
        self.sp_skin = Num(0, 2, 1.0)
        self.sp_skin.setEnabled(False)
        self.seg_passes = Seg(["1", "2", "3", "4"])
        self.p_mask = pill("Auto mask", tip="Semantic masking of the scene")
        self.p_ui = pill("UI correction")
        self.p_auto = pill("Auto preview", tip="Re-run the preview when a setting changes")
        s.row("Style", self.seg_style)
        s.row("Preset", self.seg_preset)
        s.row("Intensity", self.sp_int)
        s.row("Local structure", self.sp_struct)
        s.row("Local tone", self.sp_tone)
        s.row("Detail", self.sp_detail)
        s.row("Color", self.sp_color)
        s.row("Skin", self.chk_skin, self.sp_skin)
        s.row("Passes", self.seg_passes)
        s.flow(self.p_mask, self.p_ui, self.p_auto)
        sv.addWidget(s)

        s = self.sec_apply = Section("Apply")
        self.seg_apply = Seg(APPLY_LABELS)
        self.seg_apply.setToolTip("Delta: only adds what DLSS 5 changed (keeps highlights and out-of-gamut values).\n"
                                  "Replace: uses the DLSS 5 image as is.")
        self.sl_mix = QSlider(Qt.Orientation.Horizontal)
        self.sl_mix.setRange(0, 100)
        self.sl_mix.setValue(100)
        self.sp_mix = INum(0, 100, 100, width=58)
        self.sp_mix.setSuffix("%")
        s.row("Mode", self.seg_apply)
        h = s.row("Mix", self.sl_mix, self.sp_mix, stretch_label=False)
        h.setStretch(1, 1)
        sv.addWidget(s)

        s = self.sec_out = Section("Output")
        self.ed_out = QLineEdit()
        self.ed_out.setPlaceholderText("next to the source")
        self.b_out = QPushButton("…")
        self.b_out.setObjectName("sm")
        self.ed_suffix = QLineEdit("_nr")
        self.ed_suffix.setFixedWidth(90)
        self.p_keep = pill("Keep AOVs", True, "Copy the other layers (Z, crypto, …) to the output")
        self.p_orig = pill("Add 'orig' layer")
        self.p_half = pill("Half float", True)
        self.cb_comp = Combo()
        self.cb_comp.addItems(exr_io.COMPRESSIONS)
        self.sp_from = INum(0, 0, 0)
        self.sp_to = INum(0, 0, 0)
        to = QLabel("to")
        to.setObjectName("rowLabel")
        self.p_perframe = pill("One call per frame", tip="Slower. Use it if your video2dlssnr can't process folders")
        h = s.row("Folder", self.ed_out, self.b_out, stretch_label=False)
        h.setStretch(1, 1)
        s.row("Suffix", self.ed_suffix)
        s.row("Compression", self.cb_comp)
        s.row("Range", self.sp_from, to, self.sp_to)
        s.flow(self.p_keep, self.p_orig, self.p_half)
        s.flow(self.p_perframe)
        sv.addWidget(s)

        s = self.sec_engine = Section("Engine")
        self.ed_exe = QLineEdit()
        self.ed_exe.setPlaceholderText("engine\\dlss5\\video2dlssnr.exe")
        self.b_exe = QPushButton("…")
        self.b_exe.setObjectName("sm")
        self.p_spoof = pill("Arch spoof", True, "Report RTX 20/30/40 as RTX 50 to the model")
        self.ed_extra = QLineEdit()
        self.ed_extra.setPlaceholderText("extra arguments")
        self.b_probe = QPushButton("Test engine")
        self.b_probe.setObjectName("sm")
        h = s.row("Executable", self.ed_exe, self.b_exe, stretch_label=False)
        h.setStretch(1, 1)
        h = s.row("Extra", self.ed_extra, stretch_label=False)
        h.setStretch(1, 1)
        s.flow(self.p_spoof, self.b_probe)
        self.b_import_dll = QPushButton("Import NVIDIA DLL")
        self.b_import_dll.clicked.connect(self.import_runtime_dll)
        s.flow(self.b_import_dll)
        self.lbl_engine = s.note("")
        sv.addWidget(s)

        s = self.sec_log = Section("Log", closed=True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(170)
        s.lay.addWidget(self.log)
        sv.addWidget(s)
        sv.addStretch(1)

        self.side = QScrollArea()
        self.side.setObjectName("side")
        self.side.setWidget(inner)
        self.side.setWidgetResizable(True)
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side.setMinimumWidth(320)

        self.split = QSplitter()
        self.split.setHandleWidth(1)
        self.split.addWidget(viewcol)
        self.split.addWidget(self.side)
        self.split.setStretchFactor(0, 1)
        self.split.setSizes([1200, 340])

        # -------------------------------------------------------- status bar
        sb = self.transport = TransportBar("Run DLSS 5 on the current frame")
        self.lbl_info, self.bar, self.lbl_status = sb.lbl_info, sb.bar, sb.lbl_status
        self.b_prev, self.b_next, self.lbl_nav, self.slider = sb.b_prev, sb.b_next, sb.lbl_nav, sb.slider
        self.b_preview, self.b_run, self.b_cancel = sb.b_preview, sb.b_run, sb.b_cancel

        root = QWidget()
        root.setObjectName("root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(bar)
        v.addWidget(self.split, 1)
        v.addWidget(sb)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(root, "DLSS 5")
        self.relight_tab = RelightingTab(Worker)
        self.tabs.addTab(self.relight_tab, "Relighting")
        self.tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.relight_tab.busyChanged.connect(lambda busy: self.tabs.setTabEnabled(0, not busy))
        self.setCentralWidget(self.tabs)

        # Shortcuts act on whichever tab is showing, so they mean the same thing everywhere.
        dlss, rel = (lambda: self.tabs.currentIndex() == 0), self.relight_tab
        for key, fn in (("P", lambda: self.run_preview() if dlss() else rel.process(True)),
                        ("Left", lambda: self.step(-1) if dlss() else rel.step(-1)),
                        ("Right", lambda: self.step(1) if dlss() else rel.step(1)),
                        ("Ctrl+O", lambda: self.open_folder() if dlss() else rel.open_folder()),
                        ("Tab", lambda: self.b_panel.toggle()), ("F11", self.toggle_full)):
            a = QAction(self)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            self.addAction(a)

        self.color_timer = QTimer(self, singleShot=True, interval=250)
        self.auto_timer = QTimer(self, singleShot=True, interval=700)

    def _tab_changed(self, index):
        if index != 0:
            self.auto_timer.stop()

    def _wire(self):
        self.b_folder.clicked.connect(self.open_folder)
        self.b_files.clicked.connect(self.open_files)
        self.b_panel.toggled.connect(self.side.setVisible)
        self.b_panel.toggled.connect(self.relight_tab.side.setVisible)
        self.b_full.clicked.connect(self.toggle_full)
        self.b_prev.clicked.connect(lambda: self.step(-1))
        self.b_next.clicked.connect(lambda: self.step(1))
        self.slider.valueChanged.connect(self.on_frame)
        self.cb_layer.currentIndexChanged.connect(lambda _: self.color_timer.start())
        self.cb_space.currentIndexChanged.connect(lambda _: self.color_timer.start())
        self.seg_tone.changed.connect(lambda _: self.color_timer.start())
        for w in (self.sp_exp, self.sp_knee):
            w.valueChanged.connect(lambda _: self.color_timer.start())
        self.color_timer.timeout.connect(self.reload_frame)
        for w in (self.sp_int, self.sp_struct, self.sp_tone, self.sp_detail, self.sp_color, self.sp_skin):
            w.valueChanged.connect(self.on_nr_changed)
        for w in (self.seg_style, self.seg_preset, self.seg_passes):
            w.changed.connect(self.on_nr_changed)
        for w in (self.p_mask, self.p_ui, self.p_spoof):
            w.toggled.connect(self.on_nr_changed)
        self.ed_extra.editingFinished.connect(self.on_nr_changed)
        self.chk_skin.toggled.connect(lambda c: (self.sp_skin.setEnabled(not c), self.on_nr_changed()))
        self.sl_mix.valueChanged.connect(self.sp_mix.setValue)
        self.sp_mix.valueChanged.connect(self.sl_mix.setValue)
        self.sl_mix.valueChanged.connect(lambda _: (self.refresh_b(), self._update_status_texts()))
        self.seg_apply.changed.connect(lambda _: (self.refresh_b(), self._update_status_texts()))
        self.b_preview.clicked.connect(self.run_preview)
        self.auto_timer.timeout.connect(self.run_preview)
        self.b_out.clicked.connect(self.pick_out)
        self.b_exe.clicked.connect(self.pick_exe)
        self.ed_exe.editingFinished.connect(self._update_engine_status)
        self.b_probe.clicked.connect(self.probe)
        self.b_download.clicked.connect(self.download_dependencies)
        self.b_run.clicked.connect(self.run_batch)
        self.b_cancel.clicked.connect(self.cancel)
        self.viewer.pixelInfo.connect(self.kv_px.setText)

    def showEvent(self, e):
        super().showEvent(e)
        theme.dark_titlebar(self)

    def toggle_full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ============================================================ settings
    def vt(self) -> ViewTransform:
        return ViewTransform(self.cb_space.currentText(), self.sp_exp.value(),
                             TONE_MODES[self.seg_tone.index()], self.sp_knee.value())

    def nr(self) -> NRParams:
        return NRParams(preset=self.seg_preset.index(), style=self.seg_style.index(),
                        intensity=self.sp_int.value(), local_structure=self.sp_struct.value(),
                        local_tone=self.sp_tone.value(),
                        skin=-1.0 if self.chk_skin.isChecked() else self.sp_skin.value(),
                        detail=self.sp_detail.value(), color=self.sp_color.value(),
                        auto_mask=self.p_mask.isChecked(), ui_correction=self.p_ui.isChecked(),
                        arch_spoof=self.p_spoof.isChecked(), passes=self.seg_passes.index() + 1,
                        extra_args=self.ed_extra.text())

    def outs(self) -> pipeline.OutputSettings:
        return pipeline.OutputSettings(
            apply_mode=pipeline.APPLY_MODES[self.seg_apply.index()], mix=self.sl_mix.value() / 100.0,
            keep_other_layers=self.p_keep.isChecked(), add_orig_layer=self.p_orig.isChecked(),
            half=self.p_half.isChecked(), compression=self.cb_comp.currentText(),
            suffix=self.ed_suffix.text().strip())

    def engine(self) -> Video2DlssnrEngine:
        return Video2DlssnrEngine(self.ed_exe.text().strip())

    def _default_exe(self) -> str:
        for c in (layout.tab_dir(app_dir(), layout.DLSS5) / "video2dlssnr.exe",
                  app_dir() / "video2dlssnr.exe"):
            if c.is_file():
                return str(c)
        return ""

    @staticmethod
    def _set_combo(cb, value, default: str):
        i = cb.findText(str(value)) if value is not None else -1
        cb.setCurrentIndex(i if i >= 0 else max(0, cb.findText(default)))

    @staticmethod
    def _idx(options: list[str], value, default: int = 0) -> int:
        return options.index(value) if value in options else default

    def _load_settings(self):
        s = {}
        try:
            s = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self._apply_settings(s)
        self.relight_tab.load_settings(s.get("relighting", {}))
        self.check_updates_on_start = bool(s.get("check_updates", True))
        if "geometry" in s:
            try:
                self.restoreGeometry(bytes.fromhex(s["geometry"]))
            except ValueError:
                pass

    def _apply_settings(self, s: dict):
        self.ed_exe.setText(layout.remap_exe(s.get("exe") or "", app_dir()) or self._default_exe())
        self._set_combo(self.cb_space, s.get("space"), "ACEScg (AP1)")
        self.sp_exp.setValue(s.get("exposure", 0.0))
        self.seg_tone.setIndex(self._idx(TONE_MODES, s.get("tone")))
        self.sp_knee.setValue(s.get("knee", 0.75))
        nr = s.get("nr", {})
        d = NRParams(**{k: v for k, v in nr.items() if k in NRParams.__dataclass_fields__})
        self.seg_preset.setIndex(d.preset)
        self.seg_style.setIndex(d.style)
        self.sp_int.setValue(d.intensity)
        self.sp_struct.setValue(d.local_structure)
        self.sp_tone.setValue(d.local_tone)
        self.sp_detail.setValue(d.detail)
        self.sp_color.setValue(d.color)
        self.chk_skin.setChecked(d.skin <= -1.0)
        self.sp_skin.setValue(d.skin if d.skin > -1.0 else 1.0)
        self.p_mask.setChecked(d.auto_mask)
        self.p_ui.setChecked(d.ui_correction)
        self.p_spoof.setChecked(d.arch_spoof)
        self.seg_passes.setIndex(max(0, min(3, d.passes - 1)))
        self.ed_extra.setText(d.extra_args)
        self.seg_apply.setIndex(self._idx(pipeline.APPLY_MODES, s.get("apply")))
        self.sl_mix.setValue(int(s.get("mix", 100)))
        self.ed_suffix.setText(s.get("suffix", "_nr"))
        self.p_keep.setChecked(s.get("keep", True))
        self.p_orig.setChecked(s.get("orig", False))
        self.p_half.setChecked(s.get("half", True))
        self._set_combo(self.cb_comp, s.get("compression"), "ZIP")
        self.p_perframe.setChecked(s.get("per_frame", False))
        self.p_auto.setChecked(s.get("auto_preview", False))
        self.last_dir = s.get("last_dir", self.last_dir)

    def _save_settings(self):
        s = {
            "exe": self.ed_exe.text().strip(), "space": self.cb_space.currentText(),
            "exposure": self.sp_exp.value(), "tone": TONE_MODES[self.seg_tone.index()],
            "knee": self.sp_knee.value(), "nr": asdict(self.nr()),
            "apply": pipeline.APPLY_MODES[self.seg_apply.index()], "mix": self.sl_mix.value(),
            "suffix": self.ed_suffix.text(), "keep": self.p_keep.isChecked(),
            "orig": self.p_orig.isChecked(), "half": self.p_half.isChecked(),
            "compression": self.cb_comp.currentText(), "per_frame": self.p_perframe.isChecked(),
            "auto_preview": self.p_auto.isChecked(), "check_updates": self.check_updates_on_start,
            "relighting": self.relight_tab.settings(),
            "last_dir": self.last_dir, "geometry": bytes(self.saveGeometry()).hex(),
        }
        try:
            SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def reset_defaults(self):
        r = QMessageBox.question(
            self, APP_NAME,
            "Reset all settings (color, DLSS 5, apply and output options) to their defaults?\n\n"
            "The engine path and the output folder are kept.")
        if r != QMessageBox.StandardButton.Yes:
            return
        self._apply_settings({"exe": self.ed_exe.text().strip(), "last_dir": self.last_dir})
        self.check_updates_on_start = True
        self._save_settings()
        self.set_status("Settings reset to defaults", "ok")

    def closeEvent(self, e):
        if self.relight_tab.is_busy():
            self.relight_tab.worker.cancel.set()
            if not self.relight_tab.worker.wait(2000):
                e.ignore()
                self.relight_tab.status.setText("Cancelling… close again when finished")
                return
        for w in (self.worker, self.upd_worker):
            if w and w.isRunning():
                w.cancel.set()
                if not w.wait(2000):
                    e.ignore()
                    self.set_status("Cancelling… close again when finished")
                    return
        self._save_settings()
        super().closeEvent(e)

    # ========================================================== gear menu
    def _show_gear_menu(self):
        m = self.gear_menu
        m.clear()
        head = QAction(theme.app_icon(), f"{APP_NAME}  v{__version__}", m)
        head.setEnabled(False)
        m.addAction(head)
        m.addSeparator()
        if self.offer:
            a = m.addAction(theme.icon("update", C["accent_hi"], 18), f"Install update v{self.offer.version}…")
            a.triggered.connect(self.install_update)
        a = m.addAction(theme.icon("update", size=18), "Check for updates")
        a.triggered.connect(lambda: self.check_updates(silent=False))
        a = m.addAction("Check for updates on startup")
        a.setCheckable(True)
        a.setChecked(self.check_updates_on_start)
        a.toggled.connect(self._set_check_on_start)
        a = m.addAction(theme.icon("link", size=18), "Open releases page")
        a.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(updater.RELEASES)))
        m.addSeparator()
        a = m.addAction(theme.icon("reset", size=18), "Reset all settings to defaults…")
        a.triggered.connect(self.reset_defaults)
        a = m.addAction(theme.icon("folder", size=18), "Open app folder")
        a.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_dir()))))
        m.addSeparator()
        a = m.addAction(theme.icon("info", size=18), "About")
        a.triggered.connect(self.about)
        pos = self.b_gear.mapToGlobal(self.b_gear.rect().bottomRight())
        pos.setX(pos.x() - m.sizeHint().width())
        pos.setY(pos.y() + 4)
        m.exec(pos)

    def _set_check_on_start(self, on: bool):
        self.check_updates_on_start = on
        self._save_settings()

    def about(self):
        QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME}</b> v{__version__}<br>"
            "DLSS 5 Neural Rendering for EXR sequences.<br><br>"
            "Experimental, independent tool — not an NVIDIA product.<br>"
            "Engine: video2dlssnr + nvngx_dlssnr.dll (not included).<br><br>"
            f"<a href='{updater.RELEASES}'>github.com/javibravo-vfx/NeuralLiteFast</a>")

    # ============================================================ updates
    def check_updates(self, silent: bool):
        if self.upd_worker and self.upd_worker.isRunning():
            return

        def fn(log, progress, cancel):
            return updater.check()

        def done(offer):
            self.offer = offer
            self.b_gear.setIcon(theme.icon("gear", dot=C["accent_hi"] if offer else None))
            if offer:
                self.b_gear.setToolTip(f"Settings — update v{offer.version} available")
                self.set_status(f"Update v{offer.version} available — open ⚙ to install", "ok")
                if not silent:
                    self.install_update()
            elif not silent:
                QMessageBox.information(self, APP_NAME, f"You're up to date (v{__version__}).")

        def failed(msg):
            if not silent:
                QMessageBox.warning(self, APP_NAME, msg)

        w = self.upd_worker = Worker(fn)
        w.done.connect(done)
        w.failed.connect(failed)
        w.start()

    def install_update(self):
        o = self.offer
        if not o:
            return
        notes = (o.notes or "").strip()
        msg = f"Neural Lite Fast v{o.version} is available (you have v{o.current}).\n\n"
        if notes:
            msg += notes[:800] + "\n\n"
        if not updater.is_frozen():
            QMessageBox.information(self, APP_NAME, msg + "Running from source: download it from the "
                                    "releases page or pull the repo.")
            return
        if self.relight_tab.is_busy() or (self.worker and self.worker.isRunning()):
            QMessageBox.information(self, APP_NAME, "Wait for the current job to finish first.")
            return
        msg += ("The app will download the update, close, replace its files and open again.\n"
                "Your engine\\ folder and settings are kept.\n\nInstall now?")
        if QMessageBox.question(self, APP_NAME, msg) != QMessageBox.StandardButton.Yes:
            return

        def fn(log, progress, cancel):
            z = updater.download(o, lambda got, tot: progress(got / max(1, tot),
                                                              f"Downloading update  {got >> 20} / {tot >> 20} MB"),
                                 cancel)
            updater.stage_and_restart(z, o.version)
            return True

        self._start(Worker(fn), self._exit_for_update)

    def _exit_for_update(self, _=None):
        # Exit hard: the swap script waits for this PID, and a lingering thread
        # must never keep the old process (and its files) alive.
        self._save_settings()
        os._exit(0)

    def _selftest_update(self, zip_path: str):
        """CI only (NLF_SELFTEST_UPDATE=<zip>): install a local zip through the same
        staging, exit and swap path as a real update."""
        import shutil
        work = updater.app_dir() / "_update"
        work.mkdir(exist_ok=True)
        z = work / "update.zip"
        shutil.copy(zip_path, z)
        self._start(Worker(lambda log, progress, cancel: updater.stage_and_restart(z, "selftest")),
                    self._exit_for_update)

    # ============================================================== files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = exr_io.collect_exrs([u.toLocalFile() for u in e.mimeData().urls()])
        if self.tabs.currentIndex() == 1:
            self.relight_tab.set_files(files)
        elif not (self.worker and self.worker.isRunning()):
            self.set_files(files)

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with EXRs", self.last_dir)
        if d:
            self.set_files(exr_io.collect_exrs([d]))

    def open_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "EXR files", self.last_dir, "OpenEXR (*.exr)")
        if fs:
            self.set_files(exr_io.collect_exrs(fs))

    def set_files(self, files: list[Path]):
        self.files = files
        self.nr_cache.clear()
        self.frame = None
        self.frame_key = None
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
        for kv in (self.kv_folder, self.kv_frames, self.kv_res, self.kv_layers, self.kv_px):
            kv.setText("—")
        if not files:
            self.viewer.set_images(None, None)
            self.lbl_info.setText("")
            self.lbl_title.setText("")
            self.lbl_nav.setText("0 / 0")
            self.cb_layer.blockSignals(False)
            self._update_status_texts()
            return
        self.last_dir = str(files[0].parent)
        try:
            img = exr_io.read_exr(files[0], header_only=True)
            for layer in exr_io.rgb_layers(img):
                self.cb_layer.addItem(layer or "rgba", layer)
            beauty = exr_io.guess_beauty(img)
            self.cb_layer.setCurrentIndex(max(0, self.cb_layer.findData(beauty)))
            comp = str(img.header.get("compression", "")).split(".")[-1].replace("_COMPRESSION", "")
            self.lbl_info.setText(f"EXR | {img.width} × {img.height} | {comp} | {n} frame{'s' * (n != 1)}")
            self.kv_folder.setText(files[0].parent.name or str(files[0].parent))
            self.kv_folder.setToolTip(str(files[0].parent))
            self.kv_frames.setText(str(n))
            self.kv_frames.setToolTip("\n".join(f.name for f in files[:40]))
            self.kv_res.setText(f"{img.width} × {img.height}" + (f"  (+{img.extra_parts} parts ignored)"
                                                                 if img.extra_parts else ""))
            names = [l or "rgba" for l in img.layers]
            self.kv_layers.setText(", ".join(names))
            self.kv_layers.setToolTip("\n".join(names))
        except Exception as e:  # noqa: BLE001
            self.set_status(f"Error reading EXR: {e}", "bad")
        self.cb_layer.blockSignals(False)
        self._update_status_texts()
        self.on_frame(0)

    def layer(self) -> str | None:
        return self.cb_layer.currentData() if self.cb_layer.count() else None

    # ============================================================= frames
    def step(self, d: int):
        if self.files:
            self.slider.setValue(max(0, min(len(self.files) - 1, self.slider.value() + d)))

    def on_frame(self, i: int):
        if not self.files:
            return
        i = max(0, min(i, len(self.files) - 1))
        self.lbl_nav.setText(f"{i + 1} / {len(self.files)}")
        self.lbl_title.setText(self.files[i].name)
        self.reload_frame()

    def reload_frame(self):
        if not self.files:
            return
        self._update_status_texts()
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
            self.viewer.message = "Can't read this EXR"
            self.viewer.sub = str(e)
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
            if self.nr_cache and not (self.worker and self.worker.isRunning()):
                self.set_status("No preview for these settings — press P")
            if self.p_auto.isChecked():
                self.auto_timer.start()
            return
        vt = self.vt()
        self.viewer.set_b(vt.encode(pipeline.compose(self.frame, nr_disp, vt, self.outs())))

    def on_nr_changed(self, *_):
        self._update_status_texts()
        self.refresh_b()

    def _update_status_texts(self):
        self.sec_seq.setStatus(f"{len(self.files)} frames" if self.files else "empty")
        self.sec_color.setStatus(self.cb_space.currentText().split(" (")[0])
        self.sec_nr.setStatus(f"{self.seg_style.text()} · {self.sp_int.value():.2f}")
        self.sec_apply.setStatus(f"{APPLY_LABELS[self.seg_apply.index()]} · {self.sl_mix.value()}%")
        self.sec_out.setStatus(self.cb_comp.currentText() + (" · half" if self.p_half.isChecked() else ""))

    # ============================================================= engine
    def _update_engine_status(self):
        probs = self.engine().check()
        self.sec_engine.setStatus("ready" if not probs else "not set")
        self.lbl_engine.setText("✔ Engine found" if not probs else "\n".join(probs))
        self.lbl_engine.setProperty("kind", "ok" if not probs else "bad")
        self.lbl_engine.style().unpolish(self.lbl_engine)
        self.lbl_engine.style().polish(self.lbl_engine)

    def pick_exe(self):
        f, _ = QFileDialog.getOpenFileName(self, "video2dlssnr.exe", self.ed_exe.text(),
                                           "Executable (*.exe);;All (*)")
        if f:
            self.ed_exe.setText(f)
            self._update_engine_status()

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.ed_out.text() or self.last_dir)
        if d:
            self.ed_out.setText(d)

    def set_status(self, text: str, kind: str = ""):
        self.lbl_status.setText(text)
        self.lbl_status.setProperty("kind", kind)
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)

    def append_log(self, s: str):
        self.log.appendPlainText(s)

    def _busy(self, busy: bool):
        self.tabs.setTabEnabled(1, not busy)
        for w in (self.b_run, self.b_preview, self.b_probe, self.b_folder, self.b_files, self.b_download, self.b_import_dll):
            w.setEnabled(not busy)
        self.b_run.setVisible(not busy)
        self.b_cancel.setVisible(busy)
        self.bar.setVisible(busy)
        if not busy:
            self.viewer.set_busy("")

    def _on_progress(self, p: float, m: str):
        self.bar.setValue(int(p * 1000))
        self.set_status(m)
        self.viewer.set_busy(m)

    def _start(self, worker: Worker, on_done):
        self.worker = worker
        worker.log.connect(self.append_log)
        worker.progress.connect(self._on_progress)
        worker.done.connect(on_done)
        worker.failed.connect(self.on_failed)
        worker.finished.connect(lambda: self._busy(False))
        self._busy(True)
        worker.start()

    def on_failed(self, msg: str):
        self.append_log("ERROR: " + msg)
        if msg == "Cancelled":
            self.set_status("Cancelled")
            return
        self.set_status("Error — see Log", "bad")
        self.sec_log.setClosed(False)
        QMessageBox.warning(self, APP_NAME, msg[:1500])

    def cancel(self):
        if self.worker:
            self.worker.cancel.set()

    def _engine_ok(self) -> bool:
        probs = self.engine().check()
        if probs:
            self.sec_engine.setClosed(False)
            QMessageBox.warning(self, APP_NAME, "\n".join(probs))
            return False
        return True

    def download_dependencies(self):
        if self.worker and self.worker.isRunning():
            return
        # Keep custom or patched installations intact: the downloader only fills missing files.
        old = self.ed_exe.text().strip()
        custom = Path(old) if old else None
        target = custom.parent if custom and custom.is_file() else layout.tab_dir(app_dir(), layout.DLSS5)
        if QMessageBox.question(self, APP_NAME,
                "Download the public video2dlssnr CLI into:\n" + str(target) +
                "\n\nExisting files are never replaced. NVIDIA's proprietary Neural Rendering DLL is not included; "
                "you can select a compatible, legitimately obtained copy if it is missing. Continue?") != QMessageBox.StandardButton.Yes:
            return
        self.sec_log.setClosed(False)
        def fn(log, progress, cancel):
            return dependencies.download_cli(target, log, progress, cancel)
        def done(exe):
            if not custom or not custom.is_file():
                self.ed_exe.setText(str(exe))
            self._update_engine_status()
            self._save_settings()
            path = Path(self.ed_exe.text())
            dll = path.parent / "nvngx_dlssnr.dll"
            if dll.is_file():
                self.set_status("Dependency files found — Test engine to validate", "ok")
            else:
                self.set_status("CLI ready · NVIDIA runtime missing", "bad")
                QMessageBox.information(self, APP_NAME,
                    "The public CLI has been installed. Use Import NVIDIA DLL in Engine to select your compatible local runtime.")
        self._start(Worker(fn), done)

    def import_runtime_dll(self):
        from shutil import copyfileobj
        exe = Path(self.ed_exe.text().strip())
        if not exe.is_file():
            QMessageBox.warning(self, APP_NAME, "Download or select the engine first.")
            return
        file, _ = QFileDialog.getOpenFileName(self, "Select your NVIDIA Neural Rendering DLL", str(exe.parent),
                                              "NVIDIA Neural Rendering (nvngx_dlssnr.dll)")
        if not file:
            return
        src, dst = Path(file), exe.parent / "nvngx_dlssnr.dll"
        if src.name.lower() != dst.name.lower():
            QMessageBox.warning(self, APP_NAME, "Select nvngx_dlssnr.dll.")
            return
        if dst.exists():
            QMessageBox.information(self, APP_NAME, "The runtime already exists; existing DLLs are not replaced.")
            return
        try:
            with dst.open("xb") as target:
                try:
                    with src.open("rb") as source:
                        copyfileobj(source, target)
                except BaseException:
                    target.close()
                    dst.unlink(missing_ok=True)
                    raise
            self._update_engine_status()
            self.set_status("Runtime imported — Test engine to validate", "ok")
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, str(e))

    def probe(self):
        if not self._engine_ok():
            return
        eng = self.engine()
        self.sec_log.setClosed(False)

        def fn(log, progress, cancel):
            progress(0.0, "Testing engine…")
            eng.probe(log)
        self._start(Worker(fn), lambda _: self.set_status("Engine OK", "ok"))

    def run_preview(self):
        if self.tabs.currentIndex() != 0 or self.relight_tab.is_busy() or self.frame is None or (self.worker and self.worker.isRunning()):
            return
        if not self._engine_ok():
            return
        frame, nr, eng, key = self.frame, self.nr(), self.engine(), self.cache_key()
        self.bar.setRange(0, 0)

        def fn(log, progress, cancel):
            progress(0.0, "DLSS 5 preview…")
            return pipeline.run_preview(frame, nr, eng, log, cancel)

        def done(nr_disp):
            self.nr_cache[key] = nr_disp
            self.set_status("Preview ready", "ok")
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
        per_frame = self.p_perframe.isChecked()
        self._save_settings()
        self.bar.setValue(0)

        def fn(log, progress, cancel):
            return pipeline.run_batch(*args, log, progress, cancel, per_frame=per_frame)

        def done(written):
            self.set_status(f"Done: {len(written)} EXR → {out_dir}", "ok")
            QMessageBox.information(self, APP_NAME, f"Wrote {len(written)} EXR to:\n{out_dir}")
        self._start(Worker(fn), done)


def _log_crash(kind, value, tb):
    """Windowed builds have no console: keep a crash.log next to the exe."""
    text = "".join(traceback.format_exception(kind, value, tb))
    try:
        (app_dir() / "crash.log").write_text(f"{APP_NAME} v{__version__}\n{text}", encoding="utf-8")
    except OSError:
        pass
    sys.__excepthook__(kind, value, tb)


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("monstervfx.neurallitefast")
        except Exception:  # noqa: BLE001
            pass
    upd = None
    if updater.is_frozen():
        sys.excepthook = _log_crash
        updater.cleanup()
        upd = updater.last_result()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(theme.app_icon())
    font = theme.load_fonts()
    app.setStyleSheet(theme.stylesheet(font))
    w = MainWindow()
    w.show()
    if upd and upd[0] != "ok":
        QTimer.singleShot(500, lambda: QMessageBox.warning(
            w, APP_NAME, "The last update could not be installed"
            + (" and the previous version was restored." if upd[0] == "rollback" else ".")
            + "\n\nDetails are in update.last.log in the app folder:\n\n" + upd[1][-1500:]))
    if updater.is_frozen() and os.environ.get("NLF_SELFTEST_UPDATE"):
        QTimer.singleShot(1500, lambda: w._selftest_update(os.environ.pop("NLF_SELFTEST_UPDATE")))
    if len(sys.argv) > 1:
        w.set_files(exr_io.collect_exrs(sys.argv[1:]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
