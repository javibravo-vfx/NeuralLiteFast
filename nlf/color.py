"""Transformada de vista reversible: escena lineal  <->  display sRGB [0,1].

DLSS 5 espera una imagen display-referred (como el frame final de un juego).
Para volver a EXR lineal sin perder rango usamos:
  espacio de entrada -> lineal Rec.709 -> exposición -> hombro suave reversible
  (o clip) -> OETF sRGB.
El hombro deja los medios tonos intactos por debajo de la rodilla y comprime
las altas luces de forma exactamente invertible.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

AP1_TO_709 = np.array([
    [1.70505099, -0.62179212, -0.08325887],
    [-0.13025642, 1.14080474, -0.01054832],
    [-0.02400336, -0.12896898, 1.15297234],
], dtype=np.float64)

AP0_TO_709 = np.array([
    [2.52168619, -1.13413099, -0.38755521],
    [-0.27647991, 1.37271909, -0.09623918],
    [-0.01537800, -0.15297534, 1.16835334],
], dtype=np.float64)

INPUT_SPACES = {
    "Lineal Rec.709 / sRGB": np.eye(3),
    "ACEScg (AP1)": AP1_TO_709,
    "ACES2065-1 (AP0)": AP0_TO_709,
}

TONE_MODES = ["Hombro suave (reversible)", "Clip"]


def srgb_oetf(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_eotf(y: np.ndarray) -> np.ndarray:
    y = np.clip(y, 0.0, 1.0)
    return np.where(y <= 0.04045, y / 12.92, np.power((y + 0.055) / 1.055, 2.4))


def shoulder(x: np.ndarray, knee: float) -> np.ndarray:
    k = knee
    s = 1.0 - k
    d = np.maximum(x - k, 0.0)
    hi = k + s * d / (d + s)          # C1 at the knee, asymptote 1.0, infinite range
    return np.where(x <= k, x, hi)


def shoulder_inv(y: np.ndarray, knee: float) -> np.ndarray:
    k = knee
    s = 1.0 - k
    t = np.clip((y - k) / s, 0.0, 1.0 - 1e-6)
    hi = k + s * t / (1.0 - t)
    return np.where(y <= k, y, hi)


@dataclass
class ViewTransform:
    input_space: str = "ACEScg (AP1)"
    exposure: float = 0.0          # stops
    tone_mode: str = TONE_MODES[0]
    knee: float = 0.75

    @property
    def _m(self) -> np.ndarray:
        return INPUT_SPACES.get(self.input_space, np.eye(3))

    @property
    def _soft(self) -> bool:
        return self.tone_mode == TONE_MODES[0]

    def encode(self, rgb: np.ndarray) -> np.ndarray:
        """scene-linear (input space) -> display sRGB [0,1] float32."""
        x = rgb.astype(np.float64) @ self._m.T
        x = np.maximum(x * (2.0 ** self.exposure), 0.0)
        x = shoulder(x, self.knee) if self._soft else np.clip(x, 0.0, 1.0)
        return srgb_oetf(x).astype(np.float32)

    def decode(self, disp: np.ndarray) -> np.ndarray:
        """display sRGB [0,1] -> scene-linear (input space) float32."""
        x = srgb_eotf(disp.astype(np.float64))
        if self._soft:
            x = shoulder_inv(x, self.knee)
        x = x / (2.0 ** self.exposure)
        return (x @ np.linalg.inv(self._m).T).astype(np.float32)

    def key(self) -> tuple:
        return (self.input_space, round(self.exposure, 4), self.tone_mode, round(self.knee, 4))


def quantize16(disp: np.ndarray) -> np.ndarray:
    return np.round(np.clip(disp, 0, 1) * 65535.0).astype(np.uint16)


def dequantize16(q: np.ndarray) -> np.ndarray:
    return q.astype(np.float32) / 65535.0
