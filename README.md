<div align="center">
  <img src="assets/icon256.png" width="96" alt="Neural Lite Fast logo">
  <h1>Neural Lite Fast</h1>
  <h3>DLSS 5 + Relighting for EXR</h3>
  <p><strong>Neural rendering on EXR sequences for Windows and VFX artists, with linear EXR back.</strong></p>
</div>

## Download

| Platform | Direct download |
| :--- | :--- |
| Windows 10 / 11 (64-bit) | **[Download Neural Lite Fast — Portable ZIP](https://github.com/javibravo-vfx/NeuralLiteFast/releases/download/v0.4.0/NeuralLiteFast-v0.4.0-win64.zip)** |

Extract the ZIP and run `NeuralLiteFast.exe`. No installation required. Then press **Download dependencies** in the tab you want to use.

Requires an NVIDIA RTX GPU and driver 616.56 or newer.

**Best paired with [Photo Lite Fast](https://github.com/javibravo-vfx/PhotoLiteFast), [3D Lite Fast](https://github.com/javibravo-vfx/3DLiteFast) and [VFX Explorer](https://github.com/javibravo-vfx/VFX-Explorer).**

## Features

- **DLSS 5 on EXR** — run DLSS 5 Neural Rendering on CG renders or plates and get scene-linear EXR back.
- **Lossless round trip** — reversible highlight shoulder and **Delta** mode: pixels the model didn't touch come out identical, out-of-gamut values included.
- **ACES color management** — Rec.709, ACEScg and ACES2065-1 input, exposure slider above the viewport.
- **A/B viewer** — wipe between original and result, live mix, frame-by-frame preview before processing.
- **Keeps your EXR intact** — original alpha and AOVs carried over, never overwrites your sources.
- **Relighting (experimental)** — relight a shot from an HDRI with NVIDIA UniRelight and get relight + albedo layers.
- **Portable** — one folder, engine files per tab, automatic updates.

Works on single- and multi-layer EXR (first part of multipart files).

## Screenshots

**DLSS 5 · ACEScg input**

![Neural Lite Fast — DLSS 5 tab with exposure slider and A/B viewer](docs/screenshots/dlss-5.jpg)

**Relighting · UniRelight (experimental)**

![Neural Lite Fast — Relighting tab](docs/screenshots/relighting.jpg)

*Screenshots show a Blender studio EXR loaded in the app.*

## Folder layout

```
NeuralLiteFast/
├── NeuralLiteFast.exe
├── engine/
│   ├── dlss5/          video2dlssnr + NVIDIA runtime
│   └── relighting/     notes (the UniRelight runtime lives inside WSL)
└── settings.json
```

Updates never touch `engine\` or `settings.json`. Installs from v0.3 or older are moved into `engine\dlss5\` automatically.

> Independent tool, not an NVIDIA product. DLSS 5 runs through the community
> [video2dlssnr](https://github.com/DaniilSokolyuk/video2dlssnr) CLI; the NVIDIA runtime is not included.
> Relighting uses [UniRelight](https://github.com/nv-tlabs/UniRelight), licensed for **research / non-commercial use only** — don't use it on client work.

---

[User guide & shortcuts](docs/USER-GUIDE.md) · [Release notes](https://github.com/javibravo-vfx/NeuralLiteFast/releases) · [Build from source](docs/BUILD.md)

Created by **Javi Bravo**.

---

<p align="center">If this gave your renders a boost and you'd like to support the project, buy me a coffee! ☕</p>

<p align="center">
  <a href="https://ko-fi.com/R6R51FQ52H"><img src="assets/kofi-support.svg" width="212" alt="Support me on Ko-fi"></a>
</p>
