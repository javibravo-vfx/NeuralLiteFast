"""Portable folder layout: one engine sub-folder per tab.

NeuralLiteFast/
├── NeuralLiteFast.exe
├── engine/
│   ├── dlss5/        video2dlssnr.exe, nvngx_dlssnr.dll, …
│   └── relighting/   Relighting notes (the Linux runtime itself lives inside WSL)
└── settings.json
"""
from __future__ import annotations

import shutil
from pathlib import Path

DLSS5 = "dlss5"
RELIGHTING = "relighting"
TAB_DIRS = (DLSS5, RELIGHTING)

RELIGHT_README = """Relighting (UniRelight) — experimental

The UniRelight runtime (Miniforge env, PyTorch, source and model weights) is
installed inside WSL at ~/.local/share/NeuralLiteFast, on the Linux file system.
Running it from this Windows folder through /mnt/c would be many times slower,
so nothing large is stored here.

Use Relighting -> Download dependencies to install or repair it.
Research / non-commercial evaluation only (NVIDIA OneWay Noncommercial License).
"""


def engine_root(app_dir: Path) -> Path:
    return Path(app_dir) / "engine"


def tab_dir(app_dir: Path, tab: str) -> Path:
    return engine_root(app_dir) / tab


def migrate(app_dir: Path) -> list[str]:
    """Create engine/<tab>/ folders and move a pre-0.4 flat engine/ into engine/dlss5/.

    Never overwrites: a file already present in dlss5/ wins and the old copy stays put.
    Returns the names that were moved."""
    root = engine_root(app_dir)
    dlss = root / DLSS5
    rel = root / RELIGHTING
    dlss.mkdir(parents=True, exist_ok=True)
    rel.mkdir(parents=True, exist_ok=True)
    readme = rel / "README.txt"
    if not readme.exists():
        try:
            readme.write_text(RELIGHT_README, encoding="utf-8")
        except OSError:
            pass
    moved = []
    for p in sorted(root.iterdir()):
        if p.name in TAB_DIRS or p.name.lower() == "readme.txt":
            continue
        dst = dlss / p.name
        if dst.exists():
            continue
        try:
            shutil.move(str(p), str(dst))
            moved.append(p.name)
        except OSError:
            pass
    return moved


def remap_exe(path: str, app_dir: Path) -> str:
    """Point a saved exe path at engine/dlss5/ if it used the old flat engine/ folder."""
    if not path:
        return path
    p = Path(path)
    try:
        old_parent = p.parent.resolve() == engine_root(app_dir).resolve()
    except OSError:
        return path
    if old_parent:
        new = tab_dir(app_dir, DLSS5) / p.name
        if new.is_file() or not p.is_file():
            return str(new)
    return path
