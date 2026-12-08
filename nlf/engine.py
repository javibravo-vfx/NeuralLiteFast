"""Engine: video2dlssnr.exe (C++/D3D12 CLI that loads nvngx_dlssnr.dll).

The DLL must sit next to the .exe. RTX 20/30/40 need the community-patched
build; the CLI also reports the GPU as RTX 50 (--nr-arch-spoof 1).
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
    skin: float = -1.0           # -1 = model default, up to 2
    detail: float = 1.0          # 0..2
    color: float = 1.0           # 0..1 (0 keeps original hue)
    auto_mask: bool = False
    ui_correction: bool = False
    arch_spoof: bool = True
    passes: int = 1              # chained passes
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
            probs.append("video2dlssnr.exe not found (set the path under Engine).")
            return probs
        if self.exe.suffix.lower() == ".exe" and not (self.exe.parent / "nvngx_dlssnr.dll").is_file():
            probs.append("nvngx_dlssnr.dll is missing next to video2dlssnr.exe "
                         "(on RTX 40 use the patched build).")
        return probs

    def _base_cmd(self) -> list[str]:
        if self.exe.suffix.lower() == ".py":     # fake engine for tests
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
            raise EngineError(f"Could not run the engine: {e}") from e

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
                raise EngineError("Cancelled")
            if poll:
                poll()
            time.sleep(0.25)
        t.join(timeout=2)
        if poll:
            poll()
        if proc.returncode != 0:
            raise EngineError(f"Engine exited with code {proc.returncode} (see log)")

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
            log(f"— Pass {pi + 1}/{passes} —")

            def poll(pi=pi, out_dir=out_dir):
                if progress and total:
                    done = len(list(out_dir.glob("*_nr.png")))
                    progress(min(1.0, (pi * len(stems) + done) / total))

            if per_frame or len(stems) == 1:
                for s in stems:
                    if cancel.is_set():
                        raise EngineError("Cancelled")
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
                raise EngineError(f"Engine produced no output for {len(missing)} frame(s): "
                                  f"{', '.join(missing[:5])}…")
            cur_in = next_in
        return result

    def probe(self, log: LogFn) -> None:
        self._run(self._base_cmd() + ["--probe-nr", "-v"], log, threading.Event())
