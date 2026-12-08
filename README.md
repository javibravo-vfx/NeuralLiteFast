<div align="center">
  <img src="assets/icon256.png" width="96" alt="Neural Lite Fast logo">
  <h1>Neural Lite Fast</h1>
  <h3>DLSS 5 + Relighting for EXR</h3>
  <p><strong>A portable Windows tool for neural rendering and experimental relighting of VFX shots.</strong></p>
</div>

## Download

| Platform | Direct download |
| :--- | :--- |
| Windows x64 | **[Download Neural Lite Fast — Portable ZIP](https://github.com/javibravo-vfx/NeuralLiteFast/releases/download/v0.3.0/NeuralLiteFast-v0.3.0-win64.zip)** |

Extract the ZIP and run `NeuralLiteFast.exe`. Use **Download dependencies** in the tab you want to set up. DLSS 5 requires a compatible NVIDIA RTX runtime, and Relighting requires WSL2 with Ubuntu. See the [setup guide](docs/USER-GUIDE.md) for both.

## Features

- **DLSS 5 Neural Rendering** — preview a frame or process an EXR sequence at its original resolution. Adjust intensity, structure, tone and detail.
- **Linear EXR workflow** — select a beauty layer and input space (linear Rec.709, ACEScg or ACES2065-1). Delta mode blends the model's changes back into the source and can preserve alpha and other AOVs.
- **A/B viewer** — compare the input and output with a wipe, inspect pixels and step through frames.
- **Experimental Relighting** — use an HDRI to guide UniRelight and export relit RGB and albedo as separate EXR layers. Research and non-commercial evaluation only.
- **Portable** — install dependencies on demand and check for app updates in the gear menu.

## Screenshots

**DLSS 5 · EXR sequence viewer**

![Neural Lite Fast — DLSS 5 controls and an open studio render](docs/screenshots/dlss-5.jpg)

**Relighting · source and HDRI controls**

![Neural Lite Fast — experimental UniRelight workspace](docs/screenshots/relighting.jpg)

*Screenshots show a Blender studio EXR loaded in the app.*

---

[Setup, workflow & shortcuts](docs/USER-GUIDE.md) · [Release notes](https://github.com/javibravo-vfx/NeuralLiteFast/releases)

Created by **Javi Bravo**.
