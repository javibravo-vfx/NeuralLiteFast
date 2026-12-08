"""Relighting workspace — loaded without Torch or model weights."""
from pathlib import Path
import tempfile

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLineEdit, QPushButton, QCheckBox,
    QFileDialog, QMessageBox, QSplitter, QScrollArea, QPlainTextEdit,
)

from . import relight, relight_setup, pipeline, exr_io
from .color import ViewTransform
from .viewer import ABViewer
from .widgets import DD, Section, Combo, INum
from .chrome import ExposureBar, SourceBar, TransportBar


class RelightingTab(QWidget):
    busyChanged = Signal(bool)

    def __init__(self, worker_class):
        super().__init__()
        self.setObjectName("root")
        self.worker_class = worker_class
        self.worker = None
        self.files = []
        self.results = []
        self.result_vt = None
        self.preview_work = None
        self.viewer = ABViewer()
        self.viewer.label_b = "RELIGHTED"
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.src = SourceBar("Install the optional UniRelight runtime and model weights inside WSL")
        self.b_files, self.b_folder, self.b_download = self.src.b_files, self.src.b_folder, self.src.b_download
        self.space, self.title = self.src.cb_space, self.src.lbl_title
        self.exposure = ExposureBar("Exposure before the model — UniRelight sees a tone-mapped LDR image")
        root.addWidget(self.src)
        panel = QWidget()
        panel.setObjectName("sideInner")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        self.controls = QWidget()
        self.controls.setObjectName("sideInner")
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)

        s = Section("Source")
        self.info = s.note("Select 1–57 EXRs from one shot.")
        s.note("Layer, Input and Exposure are in the top bar, like in DLSS 5. "
               "The model sees a tone-mapped LDR image; the source EXR stays unchanged.")
        controls.addWidget(s)

        s = Section("Lighting")
        self.hdr = QLineEdit()
        self.hdr.setPlaceholderText("Radiance HDRI (.hdr)")
        pick = QPushButton("…")
        pick.setObjectName("sm")
        pick.clicked.connect(lambda: self.pick_file(self.hdr, "Environment light", "HDRI (*.hdr)"))
        s.row("HDRI", self.hdr, pick, stretch_label=False).setStretch(1, 1)
        self.seed = INum(0, 2147483647, 10007)
        self.steps = INum(1, 100, 35)
        s.row("Seed", self.seed)
        s.row("Steps", self.steps)
        s.note("480p model · source aspect preserved · 1 frame or 57-frame padded clip. Video VRAM requirements are unverified.")
        controls.addWidget(s)

        s = Section("Output")
        self.out = QLineEdit()
        self.out.setPlaceholderText("Next to source")
        pick = QPushButton("…")
        pick.setObjectName("sm")
        pick.clicked.connect(self.pick_output)
        s.row("Folder", self.out, pick, stretch_label=False).setStretch(1, 1)
        s.note("Writes new _relight EXRs with original channels + relight.RGB and relight_albedo.RGB. Generated layers are approximate linear RGB, not calibrated HDR.")
        controls.addWidget(s)

        s = Section("Runtime · optional WSL")
        self.distro = QLineEdit("Ubuntu")
        self.repo = QLineEdit()
        self.repo.setPlaceholderText("/home/user/UniRelight")
        self.python = QLineEdit()
        self.python.setPlaceholderText("/home/user/miniconda3/envs/cosmos-predict1/bin/python")
        for name, w in (("Distro", self.distro), ("Checkout", self.repo), ("Python", self.python)):
            s.row(name, w, stretch_label=False).setStretch(1, 1)
        self.license = QCheckBox("Research / non-commercial evaluation only")
        s.lay.addWidget(self.license)
        setup = QPushButton("Official setup instructions")
        setup.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(relight.UPSTREAM)))
        self.download = QPushButton("Download weights only")
        self.probe = QPushButton("Test runtime")
        s.flow(setup)
        s.flow(self.download, self.probe)
        s.note("Use Download dependencies to set up a dedicated runtime and fetch weights. WSL2 + Ubuntu and an NVIDIA driver are required. Custom runtimes are supported.")
        controls.addWidget(s)
        layout.addWidget(self.controls)
        s = Section("Log")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(140)
        s.lay.addWidget(self.log)
        layout.addWidget(s)
        layout.addStretch()
        scroll = self.side = QScrollArea()
        scroll.setObjectName("side")
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(320)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        viewcol = QWidget()
        vc = QVBoxLayout(viewcol)
        vc.setContentsMargins(0, 0, 0, 0)
        vc.setSpacing(0)
        vc.addWidget(self.exposure)
        vc.addWidget(self.viewer, 1)
        split = QSplitter()
        split.setHandleWidth(1)
        split.addWidget(viewcol)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        split.setSizes([1200, 340])
        root.addWidget(split, 1)

        tb = self.transport = TransportBar("Run UniRelight on the current frame (real inference, temporary output)")
        self.status, self.bar, self.nav, self.slider = tb.lbl_status, tb.bar, tb.lbl_nav, tb.slider
        self.preview, self.run, self.cancel = tb.b_preview, tb.b_run, tb.b_cancel
        self.pass_combo = Combo()
        self.pass_combo.addItems(["Relighting", "Albedo"])
        tb.add_extra(DD("View:", self.pass_combo))
        tb.b_prev.clicked.connect(lambda: self.step(-1))
        tb.b_next.clicked.connect(lambda: self.step(1))
        root.addWidget(tb)
        self.b_files.clicked.connect(self.open_files)
        self.b_folder.clicked.connect(self.open_folder)
        self.slider.valueChanged.connect(self.show_frame)
        self.pass_combo.currentIndexChanged.connect(self.show_frame)
        self.space.currentIndexChanged.connect(self.show_frame)
        self.src.cb_layer.currentIndexChanged.connect(self.show_frame)
        self.exposure.valueChanged.connect(self.show_frame)
        self.preview.clicked.connect(lambda: self.process(True))
        self.run.clicked.connect(lambda: self.process(False))
        self.download.clicked.connect(lambda: self.runtime_job(relight.download))
        self.b_download.clicked.connect(self.download_dependencies)
        self.probe.clicked.connect(lambda: self.runtime_job(relight.probe))
        self.cancel.clicked.connect(lambda: self.worker.cancel.set() if self.is_busy() else None)
        self.set_files([])

    def pick_file(self, field, title, filt):
        f, _ = QFileDialog.getOpenFileName(self, title, field.text(), filt)
        if f:
            field.setText(f)

    def pick_output(self):
        f = QFileDialog.getExistingDirectory(self, "Output folder", self.out.text())
        if f:
            self.out.setText(f)

    def open_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "EXR files", "", "OpenEXR (*.exr)")
        if fs:
            self.set_files(exr_io.collect_exrs(fs))

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "EXR sequence")
        if folder:
            self.set_files(exr_io.collect_exrs([folder]))

    def set_files(self, files):
        if self.is_busy():
            return
        self.files = files
        self.results = []
        if self.preview_work is not None:
            self.preview_work.cleanup()
            self.preview_work = None
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, len(files)-1))
        self.slider.setEnabled(len(files) > 1)
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.info.setText(f"{len(files)} source frame(s)" if files else "Select 1–57 EXRs from one shot.")
        layers, beauty = [], None
        if files:
            try:
                img = exr_io.read_exr(files[0])
                layers, beauty = list(img.layers), exr_io.guess_beauty(img)
            except Exception as e:  # noqa: BLE001
                self.status.setText(str(e))
        self.src.set_layers(layers, beauty)
        self.preview.setEnabled(bool(files))
        self.run.setEnabled(0 < len(files) <= relight.MAX_FRAMES)
        self.show_frame()

    def step(self, d):
        if self.files:
            self.slider.setValue(max(0, min(len(self.files) - 1, self.slider.value() + d)))

    def vt(self):
        return ViewTransform(self.space.currentText(), self.exposure.value())

    def show_frame(self, *_):
        i = self.slider.value()
        self.nav.setText(f"{i+1 if self.files else 0} / {len(self.files)}")
        self.title.setText(self.files[i].name if self.files else "")
        if not self.files:
            self.viewer.set_images(None, None)
            return
        try:
            vt = self.vt()
            source = pipeline.load_frame(self.files[i], self.src.layer(), vt)
            result = next((p for src, p in self.results if src == self.files[i]), None)
            b = None
            if result:
                from .color import srgb_oetf
                from .color import INPUT_SPACES
                img = exr_io.read_exr(result)
                layer = "relight_albedo" if self.pass_combo.currentIndex() else "relight"
                rgb, _ = exr_io.get_rgb(img, layer)
                b = srgb_oetf(rgb @ INPUT_SPACES[self.result_vt.input_space].T)
            self.viewer.label_b = "ALBEDO" if self.pass_combo.currentIndex() else "RELIGHTED"
            self.viewer.set_images(source.disp, b)
        except Exception as e:
            self.viewer.set_images(None, None)
            self.status.setText(str(e))

    def is_busy(self):
        return self.worker is not None and self.worker.isRunning()

    def runtime(self):
        if not self.license.isChecked():
            raise ValueError("UniRelight is licensed for non-commercial research and evaluation only.")
        return relight.Runtime(self.repo.text().strip(), self.python.text().strip(), self.distro.text().strip())

    def start(self, fn, done):
        if self.is_busy():
            return
        self.log.clear()
        self.worker = self.worker_class(fn)
        self.worker.log.connect(self.log.appendPlainText)
        self.worker.progress.connect(self.progress)
        self.worker.done.connect(done)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.finished)
        self.controls.setEnabled(False)
        for w in (self.b_files, self.b_folder, self.preview, self.run, self.b_download):
            w.setEnabled(False)
        self.bar.show()
        self.cancel.show()
        self.busyChanged.emit(True)
        self.worker.start()

    def progress(self, p, message):
        self.bar.setValue(int(p*1000))
        self.status.setText(message)
        self.viewer.set_busy(message)

    def failed(self, text):
        self.log.appendPlainText("ERROR: " + text)
        self.status.setText("Cancelled" if text == "Cancelled" else "Failed — see log")
        if "401" in self.log.toPlainText() or "403" in self.log.toPlainText() or "gated" in self.log.toPlainText().lower():
            self.log.appendPlainText("Hugging Face access may be required; follow Official setup instructions and log in within your WSL environment, then click Download weights only.")

    def finished(self):
        self.controls.setEnabled(True)
        for w in (self.b_files, self.b_folder, self.b_download):
            w.setEnabled(True)
        self.preview.setEnabled(bool(self.files))
        self.run.setEnabled(0 < len(self.files) <= relight.MAX_FRAMES)
        self.bar.hide()
        self.cancel.hide()
        self.viewer.set_busy("")
        self.busyChanged.emit(False)
        pending = getattr(self, "_pending_weights", None)
        if pending is not None:
            self._pending_weights = None
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.runtime_job(relight.download))

    def download_dependencies(self):
        if self.is_busy():
            return
        if QMessageBox.question(self, "UniRelight — optional dependencies",
            "UniRelight is restricted to non-commercial research and evaluation. "
            "The setup downloads a large dedicated Linux environment and model weights (many GB). "
            "WSL2 + Ubuntu and NVIDIA GPU access must already be configured. "
            "Nothing is added to the portable executable. Continue?") != QMessageBox.StandardButton.Yes:
            return
        self.license.setChecked(True)
        distro = self.distro.text().strip()
        had_custom = bool(self.repo.text().strip() and self.python.text().strip())
        if had_custom:
            # A user-owned environment must not be modified by our installer.
            self.runtime_job(relight.download)
            return
        if self.repo.text().strip() or self.python.text().strip():
            QMessageBox.warning(self, "UniRelight", "Enter both custom runtime paths or clear both to use automatic setup.")
            return
        def fn(log, progress, cancel):
            return relight_setup.setup(distro, log, progress, cancel)
        def installed(runtime):
            self.repo.setText(runtime.repo)
            self.python.setText(runtime.python)
            self.status.setText("Runtime installed · preparing weights")
            # The runtime is retained even if authenticated weight download fails.
            self._pending_weights = runtime
            parent = self.window()
            if hasattr(parent, "_save_settings"):
                parent._save_settings()
        self.start(fn, installed)

    def runtime_job(self, fn):
        try:
            runtime = self.runtime()
            runtime.command([])
        except ValueError as e:
            self.failed(str(e))
            return
        def work(log, progress, cancel):
            result = fn(runtime, log, progress, cancel)
            if fn is relight.download:
                progress(.95, "Checking runtime and downloaded weights…")
                relight.probe(runtime, log, progress, cancel)
                progress(1., "Runtime ready")
            return result
        self.start(work, lambda _: self.status.setText("Dependencies ready — runtime tested" if fn is relight.download else "Completed — see log"))

    def process(self, preview):
        if not self.files:
            return
        try:
            runtime = self.runtime()
            runtime.command([])
        except ValueError as e:
            self.failed(str(e))
            return
        files = [self.files[self.slider.value()]] if preview else self.files[:]
        out = Path(self.out.text().strip() or files[0].parent)
        if preview:
            # Preview is real inference, but temporary and repeatable without overwriting exports.
            if self.preview_work is not None:
                self.results = []
                self.preview_work.cleanup()
            self.preview_work = tempfile.TemporaryDirectory(prefix="nlf_rel_preview_")
            out = Path(self.preview_work.name)
        hdr, vt, layer = Path(self.hdr.text().strip()), self.vt(), self.src.layer()
        seed, steps = self.seed.value(), self.steps.value()
        def done(paths):
            self.results = list(zip(files, paths))
            self.result_vt = vt
            self.status.setText(f"Done · {len(paths)} EXR")
            self.show_frame()
        self.start(lambda log, progress, cancel: relight.process(
            files, hdr, out, vt, runtime, seed, steps, log, progress, cancel, layer=layer), done)

    def settings(self):
        return dict(repo=self.repo.text(), python=self.python.text(), distro=self.distro.text(),
                    space=self.space.currentText(), exposure=self.exposure.value(), hdr=self.hdr.text(),
                    output=self.out.text(), seed=self.seed.value(), steps=self.steps.value())

    def load_settings(self, s):
        self.repo.setText(s.get("repo", ""))
        self.python.setText(s.get("python", ""))
        self.distro.setText(s.get("distro", "Ubuntu"))
        self.space.setCurrentText(s.get("space", "ACEScg (AP1)"))
        self.exposure.setValue(s.get("exposure", 0.))
        self.hdr.setText(s.get("hdr", ""))
        self.out.setText(s.get("output", ""))
        self.seed.setValue(s.get("seed", 10007))
        self.steps.setValue(s.get("steps", 35))
