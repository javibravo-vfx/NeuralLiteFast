"""Optional, external UniRelight adapter. No neural runtime imported by the GUI."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import OpenEXR

from . import exr_io, pipeline
from .color import ViewTransform, INPUT_SPACES, srgb_eotf

UPSTREAM = "https://github.com/nv-tlabs/UniRelight"
REVISION = "27d86df8e45d3ded6a6bab074edc83410cdf50b3"
WIDTH, HEIGHT = 848, 480
MAX_FRAMES = 57


@dataclass(frozen=True)
class Runtime:
    repo: str
    python: str
    distro: str = "Ubuntu"

    def prefix(self):
        if os.name == "nt":
            return ["wsl.exe", "--distribution", self.distro, "--cd", self.repo, "--exec"]
        return []

    def host_path(self, path: Path) -> str:
        path = path.resolve()
        if os.name != "nt":
            return str(path)
        result = subprocess.run(self.prefix() + ["wslpath", "-a", str(path)],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise RuntimeError("WSL path conversion failed: " + result.stderr.strip())
        return result.stdout.strip()

    def command(self, args):
        if not self.repo.startswith("/") or not self.python.startswith("/"):
            raise ValueError("Enter absolute Linux paths to the UniRelight checkout and its Python.")
        return self.prefix() + [self.python, *args]

    def execute(self, args, work, log, cancel):
        if cancel.is_set():
            raise RuntimeError("Cancelled")
        cmd = self.command(args)
        pidfile = work / "job.pid"
        if os.name == "nt":
            # Launch an isolated Linux process group so cancellation kills loader children too.
            cmd = self.prefix() + ["setsid", "sh", "-c",
                                    'echo $$ > "$1"; shift; export PATH="$(dirname "$1"):$PATH"; '
                                    'export CUDA_HOME="$(dirname "$(dirname "$1")")" PYTHONPATH="$PWD"; exec "$@"', "nlf",
                                    self.host_path(pidfile), self.python, *args]
        env = os.environ.copy()
        if os.name != "nt":
            env["PATH"] = str(Path(self.python).parent) + os.pathsep + env.get("PATH", "")
            env.setdefault("CUDA_HOME", str(Path(self.python).parent.parent))
            env["PYTHONPATH"] = self.repo
        proc = subprocess.Popen(cmd, env=env, cwd=self.repo if os.name != "nt" else None,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", bufsize=1,
                                start_new_session=os.name != "nt",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        def read():
            for line in proc.stdout:
                log(line.rstrip())
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            while proc.poll() is None:
                if cancel.wait(.2):
                    if os.name == "nt":
                        try:
                            pid = int(pidfile.read_text().strip())
                            subprocess.run(self.prefix() + ["kill", "-TERM", "--", f"-{pid}"],
                                           timeout=10, capture_output=True)
                        except (OSError, ValueError, subprocess.TimeoutExpired):
                            pass
                    else:
                        os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        if os.name == "nt":
                            if pidfile.exists():
                                try:
                                    pid = int(pidfile.read_text().strip())
                                    subprocess.run(self.prefix() + ["kill", "-KILL", "--", f"-{pid}"],
                                                   timeout=10, capture_output=True)
                                except (OSError, ValueError, subprocess.TimeoutExpired):
                                    pass
                            proc.kill()
                        else:
                            os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                    raise RuntimeError("Cancelled")
            reader.join(timeout=5)
            if proc.returncode:
                raise RuntimeError(f"UniRelight exited with code {proc.returncode}. See the log (CUDA OOM may require image-only preview or more VRAM).")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def infer(self, input_dir, output_dir, hdr, count, seed, steps, work, log, cancel):
        self.execute(["-m", "cosmos_predict1.diffusion.inference.single_gpu_relight",
                      "--config_file", "cosmos_predict1/diffusion/training/config/config_relight.py",
                      "--config", "unirelight_cosmos_f57_480p",
                      "--ckpt_path", "checkpoints/UniRelight/model.pt",
                      "--dataset_name", self.host_path(input_dir),
                      "--output_path", self.host_path(output_dir),
                      "--env_light_path", self.host_path(hdr),
                      "--sample_n_frames", str(count),
                      "--resolution", str(HEIGHT), str(WIDTH),
                      "--resize_resolution", str(HEIGHT), str(WIDTH),
                      "--seed", str(seed), "--num_steps", str(steps),
                      "--save_condition", "false", "--save_images", "true"],
                     work, log, cancel)


def fit_image(rgb):
    h, w = rgb.shape[:2]
    ratio = min(WIDTH / w, HEIGHT / h)
    rw, rh = max(1, round(w * ratio)), max(1, round(h * ratio))
    x, y = (WIDTH - rw) // 2, (HEIGHT - rh) // 2
    resized = cv2.resize(rgb, (rw, rh), interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_LINEAR)
    canvas = cv2.copyMakeBorder(resized, y, HEIGHT-rh-y, x, WIDTH-rw-x, cv2.BORDER_REPLICATE)
    return canvas, (x, y, rw, rh)


def read_result(path, box, size):
    rgb = pipeline.read_png16(path)
    if rgb.shape != (HEIGHT, WIDTH * 3, 3):
        raise ValueError(f"Unexpected UniRelight output layout: {rgb.shape}; expected three {WIDTH}×{HEIGHT} panels.")
    x, y, w, h = box
    # Official model latent order: source, relit, albedo.
    return tuple(cv2.resize(rgb[y:y+h, i*WIDTH+x:i*WIDTH+x+w],
                            size, interpolation=cv2.INTER_LINEAR) for i in (1, 2))


def write_layers(path, src, relit, albedo, space):
    """Keep source channels untouched and add generated, approximate linear RGB layers."""
    if src.extra_parts:
        raise ValueError("Multipart EXR is not supported by this beta.")
    out = dict(src.channels)
    matrix = np.linalg.inv(INPUT_SPACES[space]).T
    for name, disp in (("relight", relit), ("relight_albedo", albedo)):
        linear = (srgb_eotf(disp) @ matrix).astype(np.float32)
        for i, channel in enumerate("RGB"):
            key = f"{name}.{channel}"
            if key in out:
                raise ValueError(f"Source already contains {key}; choose a clean source.")
            out[key] = np.ascontiguousarray(linear[..., i])
    header = {k: v for k, v in src.header.items()
              if k in exr_io._SAFE_HEADER_KEYS or k in ("dataWindow", "displayWindow")}
    header.update(type=OpenEXR.scanlineimage, compression=OpenEXR.ZIP_COMPRESSION)
    header["nlfRelighting"] = "UniRelight LDR inference; approximate linear RGB, not calibrated HDR"
    with OpenEXR.File(header, out) as f:
        f.write(str(path))


def process(files, hdr, out_dir, vt, runtime, seed, steps, log, progress, cancel, layer=None):
    if not files or len(files) > MAX_FRAMES:
        raise ValueError("Select 1–57 frames from one continuous shot.")
    if not hdr.is_file() or hdr.suffix.lower() != ".hdr":
        raise ValueError("Select a Radiance .hdr environment map.")
    names = [pipeline.output_path(p, out_dir, "_relight") for p in files]
    if len(set(names)) != len(names) or any(p.exists() for p in names):
        raise ValueError("Output names collide or already exist. Choose a new output folder.")
    out_dir.mkdir(parents=True, exist_ok=True)
    # Keeping this folder Windows-accessible also lets WSL access it via wslpath.
    with tempfile.TemporaryDirectory(prefix="nlf_relight_") as tmp:
        work = Path(tmp)
        ins = work / "input"
        clip = ins / "shot"
        clip.mkdir(parents=True)
        outs = work / "output"
        outs.mkdir()
        boxes = []
        size = None
        for i, path in enumerate(files):
            if cancel.is_set():
                raise RuntimeError("Cancelled")
            frame = pipeline.load_frame(path, layer, vt)
            if frame.img.extra_parts:
                raise ValueError("Multipart EXR is not supported by this beta.")
            current_size = frame.rgb.shape[1::-1]
            if size is not None and current_size != size:
                raise ValueError("All frames must have the same data-window dimensions.")
            size = current_size
            canvas, box = fit_image(frame.disp)
            boxes.append(box)
            q = np.round(np.clip(canvas, 0, 1) * 255).astype(np.uint8)
            if not cv2.imwrite(str(clip / f"{i:05d}.rgb.png"), cv2.cvtColor(q, cv2.COLOR_RGB2BGR)):
                raise OSError("Could not prepare model input.")
            progress(.2 * (i + 1) / len(files), f"Preparing {i+1}/{len(files)}")
        # The published config fixes the video tokenizer chunk at 57.
        # Single-frame uses its separate image-tokenizer path.
        count = 1 if len(files) == 1 else MAX_FRAMES
        progress(.2, "UniRelight inference — see log")
        local_hdr = work / "light.hdr"
        shutil.copyfile(hdr, local_hdr)
        runtime.infer(ins, outs, local_hdr, count, seed, steps, work, log, cancel)
        if count == 1:
            frames = list(outs.glob("*_light-0000.png"))
            if len(frames) != 1:
                raise RuntimeError("Expected one UniRelight image output.")
        else:
            folders = sorted(p for p in outs.glob("*_light-0000") if p.is_dir())
            if len(folders) != 1:
                raise RuntimeError("Expected one UniRelight frame output directory.")
            frames = [folders[0] / f"{i:04d}.png" for i in range(len(files))]
        for i, (src, dst, box) in enumerate(zip(files, names, boxes)):
            if cancel.is_set():
                raise RuntimeError("Cancelled")
            img = exr_io.read_exr(src)
            relit, albedo = read_result(frames[i], box, size)
            # Write beside final file then rename; never overwrite an existing result.
            with tempfile.NamedTemporaryFile(dir=out_dir, suffix=".exr", delete=False) as f:
                partial = Path(f.name)
            try:
                write_layers(partial, img, relit, albedo, vt.input_space)
                if dst.exists():
                    raise FileExistsError(dst)
                # Exclusive open supports NAS shares without hard-link support.
                with dst.open("xb") as target:
                    try:
                        with partial.open("rb") as source:
                            shutil.copyfileobj(source, target)
                    except BaseException:
                        target.close()
                        dst.unlink(missing_ok=True)
                        raise
            finally:
                partial.unlink(missing_ok=True)
            progress(.8 + .2*(i+1)/len(files), f"Writing {i+1}/{len(files)}")
        return names


def download(runtime, log, progress, cancel):
    with tempfile.TemporaryDirectory(prefix="nlf_relight_setup_") as tmp:
        progress(0, "Downloading optional model…")
        runtime.execute(["scripts/download_unirelight_checkpoints.py", "--checkpoint_dir", "checkpoints"],
                        Path(tmp), log, cancel)
    return True


def probe(runtime, log, progress, cancel):
    with tempfile.TemporaryDirectory(prefix="nlf_relight_probe_") as tmp:
        runtime.execute(["-c", "import torch, pathlib; import transformer_engine; import apex; "
                         "assert torch.cuda.is_available(), 'CUDA unavailable'; "
                         "print(torch.cuda.get_device_name(0), torch.cuda.get_device_properties(0).total_memory // 2**30, 'GiB'); "
                         "assert pathlib.Path('checkpoints/UniRelight/model.pt').is_file(), 'Model weights missing'; "
                         "import cosmos_predict1.diffusion.training.models.model_relight; print('Runtime imports OK')"],
                        Path(tmp), log, cancel)
    return True
