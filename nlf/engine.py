"""Motor: video2dlssnr.exe (CLI C++/D3D12 que carga nvngx_dlssnr.dll).

La DLL tiene que estar al lado del .exe. Para RTX 20/30/40 hace falta la build
parcheada de la comunidad; el CLI además reporta la GPU como RTX 50
(--nr-arch-spoof 1).
"""
from __future__ import annotations

import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable

STYLES = ["Default", "Natural", "Cinematic"]

LogFn = Callable[[str], None]


@dataclass
class NRParams:
    preset: int = 0              # 0..3
    style: int = 0               # 0 Default, 1 Natural, 2 Cinematic
    intensity: float = 1.0       # 0..2
    local_structure: float = 1.0 # 0..2
    local_tone: float = 1.0      # 0..2
    skin: float = -1.0           # -1 = valor del modelo, hasta 2
    detail: float = 1.0          # 0..2
    color: float = 1.0           # 0..1 (0 conserva el tono original)
    auto_mask: bool = False
    ui_correction: bool = False
    arch_spoof: bool = True
    passes: int = 1              # pasadas encadenadas
    extra_args: str = ""

    def key(self) -> tuple:
        d = asdict(self)
        return tuple(sorted((k, round(v, 4) if isinstance(v, float) else v) for k, v in d.items()))


class EngineError(RuntimeError):
    pass


class Video2DlssnrEngine:
    def __init__(self, exe: str | Path):
        self.exe = Path(exe) if exe else Path()

    # ---------------------------------------------------------------- utils
    def check(self) -> list[str]:
        """Return a list of problems (empty = looks OK)."""
        probs = []
        if not self.exe or not self.exe.is_file():
            probs.append("No se encontró video2dlssnr.exe (configurá la ruta en Motor).")
            return probs
        if self.exe.suffix.lower() == ".exe" and not (self.exe.parent / "nvngx_dlssnr.dll").is_file():
            probs.append("Falta nvngx_dlssnr.dll al lado de video2dlssnr.exe "
                         "(en RTX 40 usá la build parcheada).")
        return probs

    def _base_cmd(self) -> list[str]:
        if self.exe.suffix.lower() == ".py":     # motor simulado para tests
            return [sys.executable, str(self.exe)]
        return [str(self.exe)]

    def build_args(self, in_path: Path, out_dir: Path, p: NRParams) -> list[str]:
        a = self._base_cmd() + [
            "--nr-run", "--in", str(in_path), "--out", str(out_dir), "--png16",
            "--nr-scale", "1",
            "--nr-preset", str(int(p.preset)),
            "--nr-style", str(int(p.style)),
            "--nr-intensity", f"{p.intensity:.3f}",
            "--nr-local-structure", f"{p.local_structure:.3f}",
            "--nr-local-tone", f"{p.local_tone:.3f}",
            "--nr-detail", f"{p.detail:.3f}",
            "--nr-color", f"{p.color:.3f}",
            "--nr-ui-correction", "1" if p.ui_correction else "0",
            "--nr-arch-spoof", "1" if p.arch_spoof else "0",
        ]
        if p.skin > -1.0:
            a += ["--nr-skin", f"{p.skin:.3f}"]
        if p.auto_mask:
            a += ["--nr-auto-mask"]
        if p.extra_args.strip():
            a += shlex.split(p.extra_args, posix=False)
        return a

    @staticmethod
    def find_output(out_dir: Path, stem: str) -> Path | None:
        exact = out_dir / f"{stem}_nr.png"
        if exact.is_file():
            return exact
        for c in sorted(out_dir.glob(f"{stem}*.png")):
            if "_orig" in c.stem or "_diff" in c.stem:
                continue
            return c
        return None

    # ------------------------------------------------------------------ run
    def _run(self, args: list[str], log: LogFn, cancel: threading.Event,
             poll: Callable[[], None] | None = None) -> None:
        log("> " + " ".join(f'"{x}"' if " " in x else x for x in args))
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
        try:
            proc = subprocess.Popen(args, cwd=str(self.exe.parent), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, errors="replace",
                                    creationflags=flags)
        except OSError as e:
            raise EngineError(f"No se pudo ejecutar el motor: {e}") from e

        def reader():
            assert proc.stdout
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    log(line)
        t = threading.Thread(target=reader, daemon=True)
        t.start()
        while proc.poll() is None:
            if cancel.is_set():
                proc.kill()
                proc.wait()
                raise EngineError("Cancelado")
            if poll:
                poll()
            time.sleep(0.25)
        t.join(timeout=2)
        if poll:
            poll()
        if proc.returncode != 0:
            raise EngineError(f"El motor terminó con código {proc.returncode} (mirá el log)")

    def process(self, in_dir: Path, stems: list[str], work: Path, p: NRParams, log: LogFn,
                cancel: threading.Event, progress: Callable[[float], None] | None = None,
                per_frame: bool = False) -> dict[str, Path]:
        """Run NR over in_dir/<stem>.png for every stem, chaining `passes`.
        Returns stem -> output png."""
        passes = max(1, int(p.passes))
        cur_in = in_dir
        result: dict[str, Path] = {}
        total = len(stems) * passes
        for pi in range(passes):
            out_dir = work / f"pass{pi + 1}"
            out_dir.mkdir(parents=True, exist_ok=True)
            log(f"— Pasada {pi + 1}/{passes} —")

            def poll(pi=pi, out_dir=out_dir):
                if progress and total:
                    done = len(list(out_dir.glob("*_nr.png")))
                    progress(min(1.0, (pi * len(stems) + done) / total))

            if per_frame or len(stems) == 1:
                for s in stems:
                    if cancel.is_set():
                        raise EngineError("Cancelado")
                    self._run(self.build_args(cur_in / f"{s}.png", out_dir, p), log, cancel, poll)
            else:
                self._run(self.build_args(cur_in, out_dir, p), log, cancel, poll)

            missing = []
            next_in = work / f"pass{pi + 1}_in"
            for s in stems:
                o = self.find_output(out_dir, s)
                if o is None:
                    missing.append(s)
                    continue
                result[s] = o
                if pi < passes - 1:
                    next_in.mkdir(exist_ok=True)
                    (next_in / f"{s}.png").write_bytes(o.read_bytes())
            if missing:
                raise EngineError(f"El motor no generó salida para {len(missing)} frame(s): "
                                  f"{', '.join(missing[:5])}…")
            cur_in = next_in
        return result

    def probe(self, log: LogFn) -> None:
        self._run(self._base_cmd() + ["--probe-nr", "-v"], log, threading.Event())
