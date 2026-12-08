# Neural Lite Fast — User guide

## Layout

Every tab has the same controls in the same place:

| Where | What |
| :--- | :--- |
| Top bar, left | Open folder · Open EXR files · **Layer** · **Input** (color space) |
| Top bar, right | **Download dependencies** for that tab |
| Above the viewport | **Exposure** slider (±6 EV; type up to ±10 EV), `0` resets |
| Tab bar, right | Settings ⚙ · side panel · fullscreen |
| Bottom bar | Status · frame navigation · **Preview  P** · **Process sequence** |

Engine files live in one folder per tab: `engine\dlss5\` and `engine\relighting\`.

## Shortcuts

| Key | Action |
| :--- | :--- |
| `Ctrl+O` | Open folder |
| `P` | Preview the current frame |
| `←` `→` | Previous / next frame |
| `Tab` | Show / hide the side panel |
| `F11` | Fullscreen |
| Wheel · drag | Zoom · pan |
| Double-click · `F` | Fit |
| `1` | 100% |
| Drag the wipe line / right-click | A/B wipe |

Numbers in the side panel are dragged left/right (Shift = fine, Ctrl = coarse); click to type.
Double-click the exposure slider to reset it.

## DLSS 5

### Setup

1. **Download dependencies** downloads the verified public video2dlssnr CLI (pinned version,
   SHA-256 checked) into `engine\dlss5\`. Existing files are never replaced.
2. **Engine → Import NVIDIA DLL** copies your local `nvngx_dlssnr.dll` next to it.
   On RTX 20/30/40 use the Ada-patched build (310.8.0); *Arch spoof* (on by default) reports the GPU as RTX 50.
3. **Engine → Test engine** should report the NR feature as created.

### Workflow

1. Drop a folder or EXR files on the window.
2. Pick the **Layer** (beauty) and the **Input** space (ACEScg for ACES renders).
3. Set **Exposure** so the viewer looks right: DLSS 5 works on what it sees, like a game's final frame.
4. **P** previews the current frame. Tweak style, intensity, structure, tone, detail, color, skin,
   auto mask and passes, then press **P** again.
5. **Process sequence**. By default the whole sequence runs in one engine session, which keeps
   temporal coherence. *One call per frame* is only a fallback for CLI versions that can't process
   folders — expect flicker, since the engine has no history between frames.

### How it works

```
EXR (linear / ACEScg / AP0)
  └─ layer → linear Rec.709 → exposure → reversible shoulder → sRGB → 16-bit PNG
        └─ video2dlssnr.exe  (DLSS 5 NR, chained passes)
              └─ 16-bit PNG → exact inverse → original space
                    └─ Delta: original + (DLSS − round trip) → mix → EXR
```

- **Reversible shoulder:** nothing changes below the knee. Above it, highlights are compressed
  with a curve that has an exact inverse and infinite range, so they come back into the EXR.
- **Delta** (default): only adds what DLSS 5 changed. Untouched pixels come out identical,
  out-of-gamut and negative values included. **Replace** uses the DLSS 5 image as is.
- **Mix:** applied in linear, live in the viewer, without re-running the engine.
- **Alpha and AOVs:** the original alpha is kept; other layers are copied when *Keep AOVs* is on.

### Limitations

- Motion vectors come from optical flow. Your Z / motion-vector AOVs aren't used yet.
- Only the first part of multipart EXRs is processed.
- No upscaling (1:1).
- The NVIDIA runtime is a leaked, modified build: keep that in mind for client work.

## Relighting (experimental)

Relights a shot from an equirectangular `.hdr` with NVIDIA
[UniRelight](https://github.com/nv-tlabs/UniRelight). **Research / non-commercial use only**
([license](https://github.com/nv-tlabs/UniRelight/blob/main/LICENSE)) — not for client productions.

### Setup

Needs WSL2 with Ubuntu and CUDA visible inside it (`nvidia-smi` works in Ubuntu).
If needed, run `wsl --install -d Ubuntu` in an administrator terminal once.

**Download dependencies** installs a dedicated Miniforge env, the pinned UniRelight source
(`27d86df8`), its Python/CUDA dependencies and the model weights, then tests CUDA and the imports.
It takes a while and many GB. Everything goes to `~/.local/share/NeuralLiteFast` **inside WSL**:
the Linux file system is many times faster than running from `engine\relighting\` through `/mnt/c`.

To use your own runtime, fill *Checkout* and *Python* (Linux paths) and press the same button: it
only downloads the weights and tests that environment. If Hugging Face asks for access, follow the
[upstream instructions](https://github.com/nv-tlabs/UniRelight#download-model-weights) inside WSL
and use **Download weights only**. The app never asks for tokens.

### Workflow

1. Open 1–57 EXRs from one continuous shot; pick Layer, Input and Exposure.
2. Load the HDRI under **Lighting**.
3. **P** runs the model on the current frame (temporary output).
4. **Process sequence** runs up to 57 frames in one inference (shorter clips are padded; a single
   still uses the image path). Split longer shots; coherence between clips isn't guaranteed.
5. Switch **View** between Relighting and Albedo in the bottom bar and compare with the A/B wipe.

Outputs are new `*_relight.####.exr` files (never overwrite) with the original channels plus
`relight.R/G/B` and `relight_albedo.R/G/B`. The model works in LDR at 848×480: results are scaled
back to the source size and are approximate linear RGB, not recovered HDR.
Multipart EXRs are rejected. GPU memory on a 24 GB card is still unverified.

## Updates and settings

The ⚙ menu checks GitHub for a newer release (optionally on startup) and installs it: it downloads
the zip, verifies size and SHA-256, swaps the program files, keeps `engine\` and `settings.json`,
rolls back if the copy fails and reopens the app. The same menu has **Reset all settings to defaults**.
