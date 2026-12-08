"""Motor simulado con la misma CLI que video2dlssnr (solo para tests).
Aplica un contraste en S para simular un cambio visible."""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--nr-run", action="store_true")
ap.add_argument("--probe-nr", action="store_true")
ap.add_argument("-v", action="store_true")
ap.add_argument("--in", dest="inp")
ap.add_argument("--out", default="nr_out")
ap.add_argument("--png16", action="store_true")
ap.add_argument("--nr-intensity", type=float, default=1.0)
args, _ = ap.parse_known_args()

if args.probe_nr:
    print("fake engine: NR feature OK")
    sys.exit(0)

src = Path(args.inp)
files = sorted(src.glob("*.png")) if src.is_dir() else [src]
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
for f in files:
    a = cv2.imread(str(f), cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535.0
    s = a + args.nr_intensity * 0.15 * np.sin(2 * np.pi * a) * -1
    cv2.imwrite(str(out / f"{f.stem}_nr.png"), np.round(np.clip(s, 0, 1) * 65535).astype(np.uint16))
    print(f"processed {f.name}")
