"""Perceptual OKLAB/OKLCH color space conversions, gamut clamping, and WCAG 2.1 contrast math."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import numpy as np


def srgb_to_linear_np(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB array in [0, 1] to linear RGB."""
    rgb = np.clip(rgb, 0.0, 1.0)
    return np.where(rgb <= 0.04045, rgb / 12.92, np.power((rgb + 0.055) / 1.055, 2.4))


def linear_to_srgb_np(lin: np.ndarray) -> np.ndarray:
    """Convert linear RGB array to sRGB in [0, 1]."""
    lin = np.clip(lin, 0.0, 1.0)
    return np.where(
        lin <= 0.0031308,
        12.92 * lin,
        1.055 * np.power(np.maximum(lin, 0.0), 1.0 / 2.4) - 0.055,
    )


def rgb_to_oklab_np(rgb: np.ndarray) -> np.ndarray:
    """Vectorized sRGB [0, 1] (..., 3) -> OKLAB (..., 3) using Ottosson's exact matrices."""
    lin = srgb_to_linear_np(rgb)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]

    l_cone = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m_cone = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s_cone = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = np.cbrt(np.maximum(l_cone, 0.0))
    m_ = np.cbrt(np.maximum(m_cone, 0.0))
    s_ = np.cbrt(np.maximum(s_cone, 0.0))

    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_val = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_

    return np.stack([L, a, b_val], axis=-1)


def oklab_to_linear_rgb_scalar(L: float, a: float, b: float) -> tuple[float, float, float]:
    """Scalar OKLAB -> unclamped linear RGB (used for gamut checking)."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l_c = l_ * l_ * l_
    m_c = m_ * m_ * m_
    s_c = s_ * s_ * s_

    r = +4.0767416621 * l_c - 3.3077115913 * m_c + 0.2309699292 * s_c
    g = -1.2684380046 * l_c + 2.6097574011 * m_c - 0.3413193965 * s_c
    b_lin = -0.0041960863 * l_c - 0.7034186147 * m_c + 1.7076147010 * s_c
    return (r, g, b_lin)


def _in_srgb_gamut(r: float, g: float, b: float, eps: float = 1e-4) -> bool:
    return (-eps <= r <= 1.0 + eps) and (-eps <= g <= 1.0 + eps) and (-eps <= b <= 1.0 + eps)


def _linear_to_srgb_scalar(c: float) -> float:
    c = max(0.0, min(1.0, c))
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _srgb_to_linear_scalar(c: float) -> float:
    c = max(0.0, min(1.0, c))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
    """Convert #RRGGBB to normalized sRGB tuple in [0, 1]."""
    s = hex_str.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str!r}")
    return (
        int(s[0:2], 16) / 255.0,
        int(s[2:4], 16) / 255.0,
        int(s[4:6], 16) / 255.0,
    )


def rgb_to_hex(rgb: Sequence[float]) -> str:
    """Convert normalized sRGB [0, 1] tuple to uppercase #RRGGBB."""
    r = int(round(max(0.0, min(1.0, float(rgb[0]))) * 255))
    g = int(round(max(0.0, min(1.0, float(rgb[1]))) * 255))
    b = int(round(max(0.0, min(1.0, float(rgb[2]))) * 255))
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_oklab(hex_str: str) -> tuple[float, float, float]:
    rgb = np.array(hex_to_rgb(hex_str), dtype=np.float64)
    lab = rgb_to_oklab_np(rgb)
    return (float(lab[0]), float(lab[1]), float(lab[2]))


def oklab_to_oklch(L: float, a: float, b: float) -> tuple[float, float, float]:
    C = math.hypot(a, b)
    H = math.degrees(math.atan2(b, a)) % 360.0 if C > 1e-6 else 0.0
    return (L, C, H)


def hex_to_oklch(hex_str: str) -> tuple[float, float, float]:
    L, a, b = hex_to_oklab(hex_str)
    return oklab_to_oklch(L, a, b)


def oklch_to_hex(L: float, C: float, H: float) -> str:
    """Convert OKLCH (L in [0,1], C >= 0, H in deg) to #RRGGBB with gamut-preserving chroma clamping."""
    L = max(0.0, min(1.0, float(L)))
    C = max(0.0, float(C))
    rad = math.radians(float(H) % 360.0)
    cos_h = math.cos(rad)
    sin_h = math.sin(rad)

    r, g, b = oklab_to_linear_rgb_scalar(L, C * cos_h, C * sin_h)
    if not _in_srgb_gamut(r, g, b):
        lo, hi = 0.0, C
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            rm, gm, bm = oklab_to_linear_rgb_scalar(L, mid * cos_h, mid * sin_h)
            if _in_srgb_gamut(rm, gm, bm):
                lo = mid
            else:
                hi = mid
        r, g, b = oklab_to_linear_rgb_scalar(L, lo * cos_h, lo * sin_h)

    return rgb_to_hex(
        (
            _linear_to_srgb_scalar(r),
            _linear_to_srgb_scalar(g),
            _linear_to_srgb_scalar(b),
        )
    )


def relative_luminance(rgb_or_hex: Sequence[float] | str) -> float:
    """W3C WCAG 2.1 relative luminance in [0, 1]."""
    if isinstance(rgb_or_hex, str):
        r, g, b = hex_to_rgb(rgb_or_hex)
    else:
        r, g, b = float(rgb_or_hex[0]), float(rgb_or_hex[1]), float(rgb_or_hex[2])
    return (
        0.2126 * _srgb_to_linear_scalar(r)
        + 0.7152 * _srgb_to_linear_scalar(g)
        + 0.0722 * _srgb_to_linear_scalar(b)
    )


def contrast_ratio(color_a: str, color_b: str) -> float:
    """W3C WCAG 2.1 contrast ratio between two hex colors (1.0 to 21.0)."""
    la = relative_luminance(color_a)
    lb = relative_luminance(color_b)
    lighter = max(la, lb)
    darker = min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def delta_e_ok(lab_a: Sequence[float], lab_b: Sequence[float]) -> float:
    """Euclidean perceptual distance in OKLAB space."""
    return math.sqrt(
        (float(lab_a[0]) - float(lab_b[0])) ** 2
        + (float(lab_a[1]) - float(lab_b[1])) ** 2
        + (float(lab_a[2]) - float(lab_b[2])) ** 2
    )


def palette_distance(
    palette_a: Iterable[tuple[str, float]],
    palette_b: Iterable[tuple[str, float]],
) -> float:
    """Symmetric area-weighted nearest-neighbor OKLAB distance between two palettes."""
    pa = [(hex_to_oklab(h), max(0.0, float(w))) for h, w in palette_a]
    pb = [(hex_to_oklab(h), max(0.0, float(w))) for h, w in palette_b]
    if not pa or not pb:
        return 1.0

    def directed(src: list[tuple[tuple[float, float, float], float]], dst: list[tuple[tuple[float, float, float], float]]) -> float:
        total_w = sum(w for _, w in src) or 1.0
        acc = 0.0
        for lab_s, w in src:
            best = min(delta_e_ok(lab_s, lab_d) for lab_d, _ in dst)
            acc += best * (w / total_w)
        return acc

    return 0.5 * (directed(pa, pb) + directed(pb, pa))
