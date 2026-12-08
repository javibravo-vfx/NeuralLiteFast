# Neural Lite Fast

Apply **DLSS 5 Neural Rendering** to **EXR** sequences (CG renders or plates) and get linear EXR back.

> Experimental, independent tool. Not an NVIDIA product. It uses a community runtime
> (`nvngx_dlssnr.dll`, not included) through
> [video2dlssnr](https://github.com/DaniilSokolyuk/video2dlssnr).

## How it works

```
EXR (linear / ACEScg / AP0)
  └─ beauty layer → linear Rec.709 → exposure → reversible shoulder → sRGB → 16-bit PNG
        └─ video2dlssnr.exe  (DLSS 5 NR, chained passes)
              └─ 16-bit PNG → exact inverse → original space
                    └─ Delta mode: original + (DLSS − round trip)  → mix → EXR
```

- **Reversible shoulder:** nothing changes below the knee. Above it, highlights are compressed
  with a curve that has an exact inverse and infinite range, so they come back into the EXR.
- **Delta mode** (default): only adds what DLSS 5 changed. Pixels the model didn't touch come
  out identical to the original, out-of-gamut and negative values included.
- **Alpha and AOVs:** the original alpha is kept. Other layers (Z, diffuse, crypto, etc.) are
  copied as-is when *Keep other layers/AOVs* is on.
- **Mix:** applied in linear, live in the viewer, without re-running the engine.

## Install

1. Download the latest `NeuralLiteFast-vX.Y.Z-win64.zip` from
   [Releases](https://github.com/javibravo-vfx/NeuralLiteFast/releases) and extract it. You
   get a ready-made `NeuralLiteFast\` folder.
2. Download **video2dlssnr** and put its `.exe` (with the files it ships with) in `engine\`.
3. Put `nvngx_dlssnr.dll` in `engine\`. **On RTX 20/30/40 use the Ada-patched build**
   (310.8.0). The CLI also reports the GPU as RTX 50 (*Arch spoof*, on by default).
4. NVIDIA driver **616.56** or newer.
5. In the app: **Engine → Test engine**. It should report the NR feature as created.

Running from source: Python 3.10+, double-click `run.bat`. The first run creates `.venv` and
installs the dependencies. `build.bat` builds the portable exe locally (PyInstaller).

## Usage

1. Drop a folder or EXR files on the window (or use *Open folder*).
2. Pick the **Layer** (beauty) and the **Input** space in the top bar (ACEScg for ACES renders).
3. Adjust **exposure** so the image looks right in the viewer: DLSS 5 works on what it sees,
   like a game's final frame.
4. **P** = preview the current frame. A/B wipe: drag the line or right-click.
   Wheel = zoom, drag = pan, double-click or **F** = fit, **1** = 100%, ← → = frames,
   **Tab** = side panel, **F11** = fullscreen. Numbers in the panel are dragged left/right
   (Shift = fine, Ctrl = coarse); click to type.
5. Tweak the DLSS 5 parameters (style, intensity, structure, tone, detail, color, skin,
   auto mask, passes) and press **P** again.
6. **Process sequence**. By default the whole sequence runs in a single engine session. If
   your video2dlssnr version doesn't process folders, turn on *One call per frame*.

## Current limitations

- The current engine estimates motion vectors with optical flow. It doesn't use your
  **Z / motion vector** AOVs yet. v2 plans to call NGX directly and pass them in.
- Only the first *part* of multipart EXRs is processed. The others are ignored.
- No upscaling (1:1).
- For client work, keep in mind the runtime is leaked, modified NVIDIA code.

## Updates

The gear menu (⚙) checks GitHub for a newer release (also on startup, optional) and installs it:
it downloads the zip, verifies size and SHA-256, closes the app, swaps the program files and
opens the new version. Your `engine\` folder and `settings.json` are never touched; if the copy
fails it rolls back. The same menu has **Reset all settings to defaults**.

## Releases

GitHub Actions builds the exe on every push to `main` and publishes the release
`v<version>` taken from `nlf/__init__.py`. To ship a new version, bump `__version__` and push.

## Credits

- Inter font (SIL Open Font License 1.1) — `assets/fonts/`.
- Look shared with Photo Lite Fast and 3D Lite Fast.

## Tests

```
python tests/test_core.py
```

They use `tests/fake_engine.py`, which mimics the same CLI, to check the color round trip,
file naming, layers and mix.

## Relighting · experimental beta

Neural Lite Fast now has separate **DLSS 5** and **Relighting** tabs. The existing
DLSS runtime and updater remain independent. Relighting invokes NVIDIA's
[UniRelight](https://github.com/nv-tlabs/UniRelight) in a separate subprocess;
neither PyTorch nor the model weights are shipped with the Windows ZIP.

**Research / non-commercial evaluation only**: UniRelight's
[NVIDIA OneWay Noncommercial License](https://github.com/nv-tlabs/UniRelight/blob/main/LICENSE)
does not allow commercial use. Do not use this model on client productions.

### One-time setup (Windows)

Install WSL2 with Ubuntu, ensure the NVIDIA Windows driver exposes CUDA to WSL
(check `nvidia-smi` in Ubuntu), and install Conda within WSL. Follow the upstream
[installation instructions](https://github.com/nv-tlabs/UniRelight#installation).
This adapter was written against upstream revision
`27d86df8e45d3ded6a6bab074edc83410cdf50b3` (checkout that revision for reproducibility).
The official setup includes CUDA, PyTorch, Transformer Engine, Apex and nvdiffrast.
This is not a native Windows model installer.

In the app, open **Relighting** and enter the Linux absolute paths to the checkout
and its Conda Python, e.g. `/home/user/UniRelight` and
`/home/user/miniconda3/envs/cosmos-predict1/bin/python` (replace user/path to match your setup).
Confirm the non-commercial research restriction. Authenticate in the WSL Conda
environment using the upstream Hugging Face instructions if needed, then use
**Download weights** and **Test runtime**. The first download is large and separate
from the portable app. A runtime test only checks imports, CUDA and checkpoint presence.

### Workflow

1. Open or drop EXRs from one continuous shot. Select the source color space and exposure.
2. Load an equirectangular Radiance `.hdr` environment map.
3. Use **Preview frame** to run the model on the frame at the slider position.
4. **Process sequence** processes 1 to 57 frames in one inference. The published
   video tokenizer requires a 57-frame clip, padding shorter selections at the tail.
   A single still takes the image tokenizer path. Long shots need to be split;
   coherence between separate clips is not guaranteed.
5. Compare the original and relit image or albedo in the A/B viewer.
   Output EXRs are named `*_relight.####.exr` and never overwrite inputs or existing
   results. They retain original image channels, data/display windows and selected
   safe metadata and add generated `relight.R/G/B` and
   `relight_albedo.R/G/B` float layers.

The model works in LDR at 848×480. The adapter preserves aspect ratio and maps
results back to source dimensions. Generated layers are approximate linear RGB
in the selected input gamut, not recovered physical HDR or full-resolution AI
detail. Original source channels remain untouched. Multipart EXRs are rejected.
GPU inference, memory requirements on a 24 GB RTX 4090, and WSL compatibility
require real-machine validation. The CPU tests use a fake model-output contract
and validate EXR I/O only; they do not demonstrate model image quality.

```
python tests/test_relight.py
```
