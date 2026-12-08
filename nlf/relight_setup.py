"""Opt-in bootstrap for a dedicated Linux / WSL UniRelight environment.

WSL itself and the NVIDIA Windows driver must already be installed. No administrator
commands, system package changes, or credential collection are performed here.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from . import relight

MINIFORGE_URL = "https://github.com/conda-forge/miniforge/releases/download/26.9.4-2/Miniforge3-26.9.4-2-Linux-x86_64.sh"
MINIFORGE_SHA = "bbaf16b3897da24c4be50315934ba74848f617b4495982841d6a0a60e0edbbdf"

# Only fixed, reviewed commands are interpolated. No UI field is passed to the shell.
BOOTSTRAP = r'''
set -euo pipefail
root="$HOME/.local/share/NeuralLiteFast"
repo="$root/UniRelight"
env="$root/unirelight-env"
conda="$root/miniforge/bin/conda"
for cmd in git curl sha256sum bash; do
    command -v "$cmd" >/dev/null || { echo "Missing Linux prerequisite: $cmd"; exit 2; }
done
if ! command -v nvidia-smi >/dev/null && [ ! -x /usr/lib/wsl/lib/nvidia-smi ]; then
    echo "NVIDIA GPU is not available in WSL. Check the NVIDIA Windows driver and WSL2."
    exit 2
fi
mkdir -p "$root"
# A managed installation never changes another user's Conda environment.
if [ ! -x "$conda" ]; then
    echo "NLF_STEP 1 Downloading Miniforge"
    installer="$root/miniforge-installer.sh"
    curl --fail --location --retry 3 -o "$installer" '@MINIFORGE_URL@'
    printf '%s  %s\n' '@MINIFORGE_SHA@' "$installer" | sha256sum -c -
    if [ -e "$root/miniforge" ]; then
        # Resume an incomplete installation owned by this setup script.
        bash "$installer" -b -u -p "$root/miniforge"
    else
        bash "$installer" -b -p "$root/miniforge"
    fi
    rm -f "$installer"
fi
echo "NLF_STEP 2 Downloading UniRelight source"
if [ ! -e "$repo" ]; then
    git clone --no-checkout https://github.com/nv-tlabs/UniRelight.git "$repo"
fi
if [ "$(git -C "$repo" remote get-url origin)" != "https://github.com/nv-tlabs/UniRelight.git" ]; then
    echo "Unexpected repository in managed directory; no files changed."
    exit 2
fi
if [ "$(git -C "$repo" rev-parse HEAD 2>/dev/null || true)" != '@REVISION@' ] || [ ! -f "$repo/cosmos-predict1.yaml" ]; then
    git -C "$repo" fetch origin '@REVISION@'
    git -C "$repo" checkout --detach '@REVISION@'
fi
cd "$repo"
echo "NLF_STEP 3 Preparing Python and CUDA environment"
if [ ! -f "$env/.nlf-conda-ready" ]; then
    if [ -x "$env/bin/python" ]; then
        "$conda" env update --prefix "$env" --file cosmos-predict1.yaml
    else
        "$conda" env create --prefix "$env" --file cosmos-predict1.yaml
    fi
    "$conda" install --yes --prefix "$env" -c conda-forge ffmpeg libgl libglib
    touch "$env/.nlf-conda-ready"
fi
export PATH="$env/bin:$PATH"
export CUDA_HOME="$env"
export CONDA_PREFIX="$env"
export PYTHONPATH="$repo"
# follow upstream dependency setup (the pinned repo supplies requirements.txt).
if [ ! -f "$env/.nlf-pip-ready" ]; then
    echo "NLF_STEP 4 Installing PyTorch and UniRelight dependencies"
    python -m pip install -r requirements.txt
    mkdir -p "$env/include/python3.10"
    shopt -s nullglob
    for inc in "$env"/lib/python3.10/site-packages/nvidia/*/include/*; do
        ln -sf "$inc" "$env/include/"
        ln -sf "$inc" "$env/include/python3.10/"
    done
    python -m pip install 'transformer-engine[pytorch]==1.12.0'
    echo "NLF_STEP 5 Building Apex and nvdiffrast"
    apex="$root/apex"
    if [ ! -e "$apex" ]; then
        git clone --branch 25.04 --depth 1 https://github.com/NVIDIA/apex.git "$apex"
    fi
    if [ "$(git -C "$apex" rev-parse HEAD)" != 'e13873debc4699d39c6861074b9a3b2a02327f92' ]; then
        echo "Unexpected Apex checkout; setup stopped."
        exit 2
    fi
    python -m pip install -v --disable-pip-version-check --no-cache-dir --no-build-isolation        --config-settings "--build-option=--cpp_ext" --config-settings "--build-option=--cuda_ext" "$apex"
    crt="$env/lib/python3.10/site-packages/triton/backends/nvidia/include/crt"
    if [ -d "$crt" ] && [ ! -e "$env/include/crt" ]; then ln -s "$crt" "$env/include/"; fi
    python -m pip install 'git+https://github.com/NVlabs/nvdiffrast.git@729261dc64c4241ea36efda84fbf532cc8b425b8'
    python -m pip install ffmpegcv
    touch "$env/.nlf-pip-ready"
fi
echo "NLF_STEP 6 Checking GPU access"
python -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; print(torch.cuda.get_device_name(0))"
printf 'NLF_RUNTIME\t%s\t%s\n' "$repo" "$env/bin/python"
'''.replace("@MINIFORGE_URL@", MINIFORGE_URL).replace("@MINIFORGE_SHA@", MINIFORGE_SHA).replace("@REVISION@", relight.REVISION)


def setup(distro, log, progress, cancel):
    """Download the external environment and return its paths, not credentials."""
    if not distro.strip() and os.name == "nt":
        raise ValueError("Enter the installed WSL distribution name (usually Ubuntu).")
    # Discover the selected WSL environment before downloading anything.
    if os.name == "nt":
        import subprocess
        try:
            r = subprocess.run(["wsl.exe", "--distribution", distro, "--exec", "true"],
                               capture_output=True, timeout=30,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError("WSL2 is required. Install Ubuntu with wsl --install -d Ubuntu, then reopen the app.") from e
        if r.returncode != 0:
            raise RuntimeError("Ubuntu/WSL is not ready. Install and initialize it with wsl --install -d Ubuntu, then retry.")
    paths = []
    def output(line):
        if line.startswith("NLF_RUNTIME\t"):
            parts = line.split("\t", 2)
            if len(parts) == 3:
                paths.extend(parts[1:])
        elif line.startswith("NLF_STEP "):
            _, stage, message = line.split(" ", 2)
            progress(min(.8, int(stage) * .12), message + "…")
            log(message)
        else:
            log(line)
    with tempfile.TemporaryDirectory(prefix="nlf_setup_") as tmp:
        shell = relight.Runtime("/", "/bin/bash", distro)
        shell.execute(["-c", BOOTSTRAP], Path(tmp), output, cancel)
    if len(paths) != 2:
        raise RuntimeError("Setup did not report runtime paths. See log.")
    return relight.Runtime(paths[0], paths[1], distro)
