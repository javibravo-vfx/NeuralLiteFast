# Neural Lite Fast User Guide

## DLSS 5

1. Open the **DLSS 5** tab and click **Download dependencies**. This installs the public [video2dlssnr](https://github.com/DaniilSokolyuk/video2dlssnr) CLI and its shim under `engine\`.
2. Use **Engine → Import NVIDIA DLL** to select a compatible local `nvngx_dlssnr.dll`. The proprietary NVIDIA runtime is supplied separately. The DLSS 5 engine requires an NVIDIA RTX GPU and driver **616.56** or newer.
3. Click **Test engine** to check that Neural Rendering initializes on your card.
4. Drop an EXR sequence, choose the **Layer** and **Input** color space, then adjust the exposure.
5. Press **P** to preview the current frame. Adjust the controls and use the A/B wipe to compare. Set the output folder and suffix, then click **Process sequence**.

DLSS 5 works on a display image. The **Soft** highlight mode uses a reversible shoulder before the sRGB encoding. **Delta** subtracts the round-tripped input from the processed result and adds that difference back to the source in its input color space. **Mix** adjusts the result in linear without rerunning the model. The output retains the selected layer's alpha and can copy other AOVs when **Keep AOVs** is enabled.

DLSS processing is 1:1. Only the first part of a multipart EXR is processed. The engine estimates motion from the images rather than reading depth or motion-vector AOVs. Use **One call per frame** if your CLI version cannot process a folder in a single run.

## Relighting (experimental)

This tab uses [UniRelight](https://github.com/nv-tlabs/UniRelight) under NVIDIA's [non-commercial license](https://github.com/nv-tlabs/UniRelight/blob/main/LICENSE). It is intended for research and non-commercial evaluation.

1. Install WSL2 with Ubuntu (`wsl --install -d Ubuntu` if needed) and verify NVIDIA GPU access with `nvidia-smi` in Ubuntu.
2. Under **Relighting**, click **Download dependencies**. With the runtime fields blank, this sets up a dedicated Python/CUDA environment and downloads the model weights into WSL. Managed files live under `~/.local/share/NeuralLiteFast`. Setup can take time and disk space. See **Log** for progress and errors.
3. If you already have a UniRelight environment, enter the absolute Linux paths to its checkout and Python. Use **Download weights only** to add the models. If prompted, [authenticate with Hugging Face](https://github.com/nv-tlabs/UniRelight#download-model-weights) inside WSL and retry.
4. Load a still or up to 57 consecutive EXR frames from one shot and pick a Radiance equirectangular `.hdr` environment. Choose the input color space and exposure.
5. Use **Preview frame** to run the model on the selected frame, then **Process sequence**. Compare the relit image or albedo in the A/B viewer.

Output files use the `*_relight.####.exr` naming pattern. They preserve source channels and EXR data/display windows and add floating-point `relight.R/G/B` and `relight_albedo.R/G/B` layers. Multipart inputs are rejected. The model processes an LDR proxy at 848×480, and the generated layers are approximate linear RGB mapped back to the source dimensions. The video model uses a 57-frame window and pads shorter clips. Separate clips can differ in appearance at the joins.

The Windows package and automated EXR I/O tests have been validated. Full WSL setup, GPU inference and VRAM requirements still need validation on a real machine.

## Viewer shortcuts

| Action | Shortcut |
| :--- | :--- |
| Preview selected frame in DLSS 5 | **P** |
| Previous / next frame in DLSS 5 | **← / →** |
| Fit to viewport | **F** or double-click |
| 100% zoom | **1** |
| Zoom / pan | Mouse wheel / drag |
| Compare A/B | Drag the wipe or right-click |
| Toggle side panel / fullscreen | **Tab / F11** |

## Updates and source build

Use **Check for updates** in the gear menu. The updater preserves your `engine\` folder and `settings.json`.

On Windows, run `run.bat` for a local virtual environment with Python 3.10+ and the app dependencies. Use `build.bat` to produce the portable executable with PyInstaller.

Run `python tests/test_core.py`, `python tests/test_relight.py` and `python tests/test_dependencies.py` to check EXR processing and dependency setup with simulated engines.

Inter fonts are provided under the SIL Open Font License 1.1.
