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
2. Pick the **beauty layer** and the **input space** (ACEScg for ACES renders).
3. Adjust **exposure** so the image looks right in the viewer: DLSS 5 works on what it sees,
   like a game's final frame.
4. **P** = preview the current frame. A/B wipe: drag the line or right-click.
   Wheel = zoom, drag = pan, double-click or **F** = fit, **1** = 100%, ← → = frames.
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

## Releases

GitHub Actions builds the exe on every push to `main` and publishes the release
`v<version>` taken from `nlf/__init__.py`. To ship a new version, bump `__version__` and push.

## Tests

```
python tests/test_core.py
```

They use `tests/fake_engine.py`, which mimics the same CLI, to check the color round trip,
file naming, layers and mix.
