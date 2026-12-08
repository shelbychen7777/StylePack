"""Deterministic Pillow + NumPy CV telemetry extractor (single-image and multi-image consensus)."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image

from stylepack.cv.color_math import (
    delta_e_ok,
    oklab_to_oklch,
    oklch_to_hex,
    relative_luminance,
    rgb_to_oklab_np,
    srgb_to_linear_np,
)
from stylepack.schema.ir import (
    CraftMetrics,
    CVTelemetry,
    MultiImageConsistency,
    PaletteSwatch,
    SaturationStats,
    SourceImageInfo,
    TextureMetrics,
    ToneProfile,
)

STANDARD_ASPECTS: list[tuple[str, float]] = [
    ("1:1", 1.0),
    ("4:3", 4 / 3),
    ("3:4", 3 / 4),
    ("3:2", 3 / 2),
    ("2:3", 2 / 3),
    ("16:9", 16 / 9),
    ("9:16", 9 / 16),
    ("16:10", 16 / 10),
    ("21:9", 21 / 9),
    ("5:4", 5 / 4),
    ("4:5", 4 / 5),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_aspect_ratio(width: int, height: int) -> str:
    ratio = width / max(1, height)
    best_label, best_diff = min(
        ((label, abs(ratio - val) / val) for label, val in STANDARD_ASPECTS),
        key=lambda item: item[1],
    )
    if best_diff <= 0.045:
        return best_label
    g = math.gcd(width, height)
    rw, rh = width // g, height // g
    if rw > 25 or rh > 25:
        return f"{ratio:.2f}:1" if ratio >= 1.0 else f"1:{1.0 / ratio:.2f}"
    return f"{rw}:{rh}"


def _load_resized_rgb(path: Path, max_side: int = 384) -> tuple[np.ndarray, int, int]:
    with Image.open(path) as img:
        orig_w, orig_h = img.size
        rgb_img = img.convert("RGB")
        scale = min(1.0, max_side / max(orig_w, orig_h))
        if scale < 1.0:
            new_size = (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale))))
            rgb_img = rgb_img.resize(new_size, Image.Resampling.LANCZOS)
        arr = np.asarray(rgb_img, dtype=np.float64) / 255.0
    return arr, orig_w, orig_h


def _kmeans_oklab(
    pixels_lab: np.ndarray,
    k: int = 7,
    max_samples: int = 12000,
    seed: int = 42,
) -> list[tuple[np.ndarray, float]]:
    """Chroma-weighted deterministic k-means++ in OKLAB space returning (centroid_lab, true_area_ratio)."""
    n = pixels_lab.shape[0]
    rng = np.random.default_rng(seed)

    if n > max_samples:
        idx = rng.choice(n, size=max_samples, replace=False)
        sample = pixels_lab[idx]
    else:
        sample = pixels_lab

    m = sample.shape[0]
    k = max(1, min(k, m))

    # Chroma weights prevent small vivid accents from being swallowed by large dark/white areas
    chroma = np.hypot(sample[:, 1], sample[:, 2])
    weights = 1.0 + 4.5 * chroma

    # k-means++ initialization
    centroids = np.empty((k, 3), dtype=np.float64)
    probs = weights / np.sum(weights)
    first = int(rng.choice(m, p=probs))
    centroids[0] = sample[first]

    min_sq_dist = np.sum((sample - centroids[0]) ** 2, axis=1)
    for c_idx in range(1, k):
        weighted_d = min_sq_dist * weights
        total = float(np.sum(weighted_d))
        if total <= 1e-12:
            centroids[c_idx] = sample[int(rng.integers(0, m))]
        else:
            p = weighted_d / total
            centroids[c_idx] = sample[int(rng.choice(m, p=p))]
        new_sq = np.sum((sample - centroids[c_idx]) ** 2, axis=1)
        min_sq_dist = np.minimum(min_sq_dist, new_sq)

    # Lloyd iterations with mild chroma weighting during centroid update
    for _ in range(18):
        dists = np.sum((sample[:, None, :] - centroids[None, :, :]) ** 2, axis=2)
        labels = np.argmin(dists, axis=1)
        moved = False
        for c_idx in range(k):
            mask = labels == c_idx
            if not np.any(mask):
                continue
            w_cluster = weights[mask][:, None]
            new_c = np.sum(sample[mask] * w_cluster, axis=0) / np.sum(w_cluster)
            if np.linalg.norm(new_c - centroids[c_idx]) > 1e-4:
                moved = True
            centroids[c_idx] = new_c
        if not moved:
            break

    # Compute true unweighted pixel area ratios on the sample
    final_dists = np.sum((sample[:, None, :] - centroids[None, :, :]) ** 2, axis=2)
    final_labels = np.argmin(final_dists, axis=1)
    clusters: list[tuple[np.ndarray, float]] = []
    for c_idx in range(k):
        count = int(np.sum(final_labels == c_idx))
        if count == 0:
            continue
        clusters.append((centroids[c_idx], count / m))

    # Merge perceptually near-duplicate clusters (DeltaE_OK < 0.055)
    clusters.sort(key=lambda item: item[1], reverse=True)
    merged: list[tuple[np.ndarray, float]] = []
    for cent, ratio in clusters:
        placed = False
        for idx_m, (m_cent, m_ratio) in enumerate(merged):
            if delta_e_ok(cent, m_cent) < 0.055:
                total_r = m_ratio + ratio
                blended = (m_cent * m_ratio + cent * ratio) / total_r
                merged[idx_m] = (blended, total_r)
                placed = True
                break
        if not placed:
            merged.append((cent, ratio))

    merged.sort(key=lambda item: item[1], reverse=True)
    return merged[:7]


def _clusters_to_swatches(clusters: list[tuple[np.ndarray, float]]) -> list[PaletteSwatch]:
    raw: list[dict[str, object]] = []
    total_ratio = sum(r for _, r in clusters) or 1.0
    for cent, ratio in clusters:
        L, C, H = oklab_to_oklch(float(cent[0]), float(cent[1]), float(cent[2]))
        hex_code = oklch_to_hex(L, C, H)
        lum = relative_luminance(hex_code)
        raw.append(
            {
                "hex": hex_code,
                "oklch": (round(L, 4), round(C, 4), round(H, 1)),
                "ratio": round(ratio / total_ratio, 4),
                "chroma": round(C, 4),
                "luminance": round(lum, 4),
            }
        )

    # Identify top chroma accents
    by_chroma = sorted(range(len(raw)), key=lambda i: float(raw[i]["chroma"]), reverse=True)
    accent_primary_idx = by_chroma[0] if raw and float(raw[by_chroma[0]]["chroma"]) >= 0.06 else -1
    accent_secondary_idx = (
        by_chroma[1] if len(raw) > 1 and float(raw[by_chroma[1]]["chroma"]) >= 0.05 else -1
    )

    swatches: list[PaletteSwatch] = []
    for i, item in enumerate(raw):
        lum = float(item["luminance"])
        if i == 0:
            role = "dominant_dark" if lum < 0.30 else ("dominant_light" if lum > 0.70 else "dominant_mid")
        elif i == accent_primary_idx:
            role = "accent_primary"
        elif i == accent_secondary_idx:
            role = "accent_secondary"
        elif lum < 0.15:
            role = "shadow"
        elif lum > 0.78:
            role = "highlight"
        else:
            role = "mid_surface"

        swatches.append(
            PaletteSwatch(
                hex=str(item["hex"]),
                oklch=item["oklch"],  # type: ignore[arg-type]
                ratio=float(item["ratio"]),
                chroma=float(item["chroma"]),
                luminance=lum,
                role_hint=role,
            )
        )
    return swatches


def _compute_tone_profile(rgb_arrays: list[np.ndarray]) -> ToneProfile:
    lums = []
    for rgb in rgb_arrays:
        lin = srgb_to_linear_np(rgb)
        y = 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]
        lums.append(y.reshape(-1))
    all_y = np.concatenate(lums)

    median_y = float(np.median(all_y))
    mean_y = float(np.mean(all_y))
    p05 = float(np.percentile(all_y, 5))
    p95 = float(np.percentile(all_y, 95))
    contrast = max(0.0, min(1.0, p95 - p05))

    dark_ratio = float(np.mean(all_y < 0.20))
    light_ratio = float(np.mean(all_y > 0.70))
    mid_ratio = max(0.0, 1.0 - dark_ratio - light_ratio)

    if median_y < 0.26:
        key = "low-key"
    elif median_y > 0.62:
        key = "high-key"
    else:
        key = "mid-key"

    if contrast >= 0.65:
        dr = "high"
    elif contrast >= 0.35:
        dr = "medium"
    else:
        dr = "low"

    return ToneProfile(
        key=key,
        median_luminance=round(median_y, 4),
        mean_luminance=round(mean_y, 4),
        contrast_p95_p05=round(contrast, 4),
        dynamic_range=dr,
        dark_ratio=round(dark_ratio, 4),
        mid_ratio=round(mid_ratio, 4),
        light_ratio=round(light_ratio, 4),
    )


def _compute_saturation_stats(rgb_arrays: list[np.ndarray]) -> SaturationStats:
    sats = []
    for rgb in rgb_arrays:
        cmax = np.max(rgb, axis=-1)
        cmin = np.min(rgb, axis=-1)
        delta = cmax - cmin
        sat = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
        sats.append(sat.reshape(-1))
    all_s = np.concatenate(sats)

    mean_s = float(np.mean(all_s))
    p90_s = float(np.percentile(all_s, 90))

    if p90_s < 0.12:
        profile = "achromatic"
    elif mean_s < 0.28 and p90_s >= 0.62:
        profile = "muted-base-vivid-accents"
    elif mean_s < 0.32:
        profile = "muted"
    elif mean_s > 0.56:
        profile = "vivid"
    else:
        profile = "balanced"

    return SaturationStats(
        mean=round(mean_s, 4),
        p90=round(p90_s, 4),
        profile=profile,
    )


def _compute_texture_metrics(rgb_arrays: list[np.ndarray]) -> TextureMetrics:
    edge_scores = []
    grain_scores = []
    sharp_scores = []

    for rgb in rgb_arrays:
        gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        if gray.shape[0] < 3 or gray.shape[1] < 3:
            edge_scores.append(0.0)
            grain_scores.append(0.0)
            sharp_scores.append(0.0)
            continue

        # Pure NumPy Sobel gradient magnitude
        gx = (
            -gray[:-2, :-2]
            + gray[:-2, 2:]
            - 2.0 * gray[1:-1, :-2]
            + 2.0 * gray[1:-1, 2:]
            - gray[2:, :-2]
            + gray[2:, 2:]
        )
        gy = (
            -gray[:-2, :-2]
            - 2.0 * gray[:-2, 1:-1]
            - gray[:-2, 2:]
            + gray[2:, :-2]
            + 2.0 * gray[2:, 1:-1]
            + gray[2:, 2:]
        )
        grad = np.hypot(gx, gy) / 4.0
        edge_density = float(np.mean(grad > 0.12))
        edge_scores.append(min(1.0, edge_density * 2.0))

        # High-frequency grain: local residual relative to 3x3 mean on non-strong-edge regions
        box_mean = (
            gray[:-2, :-2]
            + gray[:-2, 1:-1]
            + gray[:-2, 2:]
            + gray[1:-1, :-2]
            + gray[1:-1, 1:-1]
            + gray[1:-1, 2:]
            + gray[2:, :-2]
            + gray[2:, 1:-1]
            + gray[2:, 2:]
        ) / 9.0
        residual = np.abs(gray[1:-1, 1:-1] - box_mean)
        smooth_mask = grad < 0.12
        if np.any(smooth_mask):
            grain_raw = float(np.mean(residual[smooth_mask]))
        else:
            grain_raw = float(np.mean(residual))
        grain_scores.append(float(np.tanh(grain_raw * 22.0)))

        # Laplacian variance for overall sharpness
        lap = (
            gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
            - 4.0 * gray[1:-1, 1:-1]
        )
        lap_var = float(np.var(lap))
        sharp_scores.append(float(np.tanh(math.sqrt(lap_var) * 6.5)))

    return TextureMetrics(
        edge_density=round(float(np.mean(edge_scores)), 4),
        high_freq_grain=round(float(np.mean(grain_scores)), 4),
        sharpness_score=round(float(np.mean(sharp_scores)), 4),
    )


def _classify_oklab_tint(mean_a: float, mean_b: float, is_shadow: bool) -> str:
    """Classify shadow or highlight OKLAB (a, b) chromatic bias into human-readable tint."""
    chroma = math.hypot(mean_a, mean_b)
    if chroma < 0.012:
        return "neutral"
    hue = math.degrees(math.atan2(mean_b, mean_a)) % 360.0
    if 20.0 <= hue < 65.0:
        return "warm-umber" if is_shadow else "warm-peach"
    if 65.0 <= hue < 115.0:
        return "warm-olive" if is_shadow else "warm-cream"
    if 115.0 <= hue < 175.0:
        return "green-film" if is_shadow else "mint-tint"
    if 175.0 <= hue < 235.0:
        return "cool-teal" if is_shadow else "cool-cyan"
    if 235.0 <= hue < 305.0:
        return "cool-indigo" if is_shadow else "cool-lavender"
    return "warm-plum" if is_shadow else "warm-rose"


def _compute_craft_metrics(
    rgb_arrays: list[np.ndarray],
    lab_arrays: list[np.ndarray],
) -> CraftMetrics:
    """Compute pure-NumPy v1.1 craft telemetry: flat-region, dark-outline, detail concentration, margin openness & tint."""
    flat_scores: list[float] = []
    outline_scores: list[float] = []
    conc_scores: list[float] = []
    margin_scores: list[float] = []
    shadow_a_list: list[float] = []
    shadow_b_list: list[float] = []
    hi_a_list: list[float] = []
    hi_b_list: list[float] = []

    for rgb, lab_flat in zip(rgb_arrays, lab_arrays):
        h, w = rgb.shape[0], rgb.shape[1]
        lab = lab_flat.reshape(h, w, 3)
        L = lab[..., 0]

        if h >= 3 and w >= 3:
            # 1. Flat-region ratio: local 3x3 max-min range in OKLAB L, a, b is very small
            l_max = np.maximum.reduce(
                [
                    L[:-2, :-2], L[:-2, 1:-1], L[:-2, 2:],
                    L[1:-1, :-2], L[1:-1, 1:-1], L[1:-1, 2:],
                    L[2:, :-2], L[2:, 1:-1], L[2:, 2:],
                ]
            )
            l_min = np.minimum.reduce(
                [
                    L[:-2, :-2], L[:-2, 1:-1], L[:-2, 2:],
                    L[1:-1, :-2], L[1:-1, 1:-1], L[1:-1, 2:],
                    L[2:, :-2], L[2:, 1:-1], L[2:, 2:],
                ]
            )
            l_span = l_max - l_min
            a_ch = lab[..., 1]
            b_ch = lab[..., 2]
            ab_diff = np.maximum(
                np.abs(a_ch[1:-1, 1:-1] - a_ch[1:-1, :-2]) + np.abs(b_ch[1:-1, 1:-1] - b_ch[1:-1, :-2]),
                np.abs(a_ch[1:-1, 1:-1] - a_ch[:-2, 1:-1]) + np.abs(b_ch[1:-1, 1:-1] - b_ch[:-2, 1:-1]),
            )
            flat_mask = (l_span < 0.035) & (ab_diff < 0.025)
            flat_scores.append(float(np.mean(flat_mask)))

            # 2. Dark outline ratio: dark pixels (L < 0.34) sitting on a strong local contrast jump against lighter neighbors
            center_l = L[1:-1, 1:-1]
            dark_contour_mask = (center_l < 0.34) & ((l_max - center_l) > 0.18)
            raw_outline = float(np.mean(dark_contour_mask))
            outline_scores.append(min(1.0, raw_outline * 4.2))

            # 3. Sobel gradient magnitude for spatial detail distribution
            gx = (
                -L[:-2, :-2] + L[:-2, 2:]
                - 2.0 * L[1:-1, :-2] + 2.0 * L[1:-1, 2:]
                - L[2:, :-2] + L[2:, 2:]
            )
            gy = (
                -L[:-2, :-2] - 2.0 * L[:-2, 1:-1] - L[:-2, 2:]
                + L[2:, :-2] + 2.0 * L[2:, 1:-1] + L[2:, 2:]
            )
            grad = np.hypot(gx, gy) / 4.0

            # 8x8 spatial block energy -> Gini-like concentration in [0, 1]
            gh, gw = grad.shape
            bh = max(1, gh // 8)
            bw = max(1, gw // 8)
            block_energies: list[float] = []
            for r_i in range(8):
                r0 = r_i * bh
                r1 = gh if r_i == 7 else min(gh, (r_i + 1) * bh)
                for c_i in range(8):
                    c0 = c_i * bw
                    c1 = gw if c_i == 7 else min(gw, (c_i + 1) * bw)
                    if r1 > r0 and c1 > c0:
                        block_energies.append(float(np.mean(grad[r0:r1, c0:c1])))
            be = np.array(block_energies, dtype=np.float64)
            be_sum = float(np.sum(be))
            if be_sum > 1e-8 and len(be) > 1:
                sorted_be = np.sort(be)
                n_b = len(sorted_be)
                idx_arr = np.arange(1, n_b + 1, dtype=np.float64)
                gini = float(np.sum((2.0 * idx_arr - n_b - 1.0) * sorted_be) / (n_b * be_sum))
                conc_scores.append(max(0.0, min(1.0, gini * 1.35)))
            else:
                conc_scores.append(0.0)

            # 4. Margin openness: fraction of outer 12% frame border that is calm/low-gradient
            mh = max(1, int(round(gh * 0.12)))
            mw = max(1, int(round(gw * 0.12)))
            border_mask = np.zeros_like(grad, dtype=bool)
            border_mask[:mh, :] = True
            border_mask[-mh:, :] = True
            border_mask[:, :mw] = True
            border_mask[:, -mw:] = True
            border_quiet = float(np.mean(grad[border_mask] < 0.045))
            margin_scores.append(border_quiet)
        else:
            flat_scores.append(0.0)
            outline_scores.append(0.0)
            conc_scores.append(0.0)
            margin_scores.append(0.0)

        # 5. Shadow & Highlight OKLAB chromatic tint
        l_vec = lab_flat[:, 0]
        p20 = float(np.percentile(l_vec, 20))
        p80 = float(np.percentile(l_vec, 80))
        sh_mask = l_vec <= p20
        hi_mask = l_vec >= p80
        if np.any(sh_mask):
            shadow_a_list.append(float(np.mean(lab_flat[sh_mask, 1])))
            shadow_b_list.append(float(np.mean(lab_flat[sh_mask, 2])))
        if np.any(hi_mask):
            hi_a_list.append(float(np.mean(lab_flat[hi_mask, 1])))
            hi_b_list.append(float(np.mean(lab_flat[hi_mask, 2])))

    sh_a = float(np.mean(shadow_a_list)) if shadow_a_list else 0.0
    sh_b = float(np.mean(shadow_b_list)) if shadow_b_list else 0.0
    hi_a = float(np.mean(hi_a_list)) if hi_a_list else 0.0
    hi_b = float(np.mean(hi_b_list)) if hi_b_list else 0.0

    return CraftMetrics(
        flat_region_ratio=round(float(np.mean(flat_scores)), 4),
        dark_outline_ratio=round(float(np.mean(outline_scores)), 4),
        detail_concentration=round(float(np.mean(conc_scores)), 4),
        margin_openness=round(float(np.mean(margin_scores)), 4),
        shadow_tint=_classify_oklab_tint(sh_a, sh_b, is_shadow=True),
        highlight_tint=_classify_oklab_tint(hi_a, hi_b, is_shadow=False),
        shadow_oklab_ab=(round(sh_a, 4), round(sh_b, 4)),
        highlight_oklab_ab=(round(hi_a, 4), round(hi_b, 4)),
    )


def analyze_images(
    image_paths: Sequence[str | Path],
    include_color: bool = True,
) -> CVTelemetry:
    """Analyze 1..N reference images deterministically in OKLAB/OKLCH space.

    When include_color=False (e.g., line-only or composition-only extraction), color palette
    clusters and chromatic shadow/highlight tints are masked so original colors cannot bleed
    into downstream VLM prompts or Style Packs.
    """
    if not image_paths:
        raise ValueError("At least one image path is required.")

    paths = [Path(p).expanduser().resolve() for p in image_paths]
    for p in paths:
        if not p.is_file():
            raise FileNotFoundError(f"Reference image not found: {p}")

    sources: list[SourceImageInfo] = []
    rgb_arrays: list[np.ndarray] = []
    per_image_labs: list[np.ndarray] = []
    per_image_clusters: list[list[tuple[np.ndarray, float]]] = []
    per_image_medians: list[float] = []
    per_image_sats: list[float] = []

    for idx, p in enumerate(paths):
        arr, orig_w, orig_h = _load_resized_rgb(p)
        rgb_arrays.append(arr)
        sources.append(
            SourceImageInfo(
                sha256=_sha256_file(p),
                width=orig_w,
                height=orig_h,
                aspect_ratio=canonical_aspect_ratio(orig_w, orig_h),
                ref_path=None,
            )
        )
        lab = rgb_to_oklab_np(arr).reshape(-1, 3)
        per_image_labs.append(lab)

        if len(paths) > 1:
            if include_color:
                per_image_clusters.append(_kmeans_oklab(lab, k=6, max_samples=6000, seed=42 + idx))
            t_single = _compute_tone_profile([arr])
            s_single = _compute_saturation_stats([arr])
            per_image_medians.append(t_single.median_luminance)
            per_image_sats.append(s_single.mean)

    tone_profile = _compute_tone_profile(rgb_arrays)
    sat_stats = (
        _compute_saturation_stats(rgb_arrays)
        if include_color
        else SaturationStats(mean=0.0, p90=0.0, profile="achromatic")
    )
    tex_metrics = _compute_texture_metrics(rgb_arrays)
    craft_metrics = _compute_craft_metrics(rgb_arrays, per_image_labs)
    if not include_color:
        craft_metrics.shadow_tint = "masked"
        craft_metrics.highlight_tint = "masked"
        craft_metrics.shadow_oklab_ab = (0.0, 0.0)
        craft_metrics.highlight_oklab_ab = (0.0, 0.0)

    palette: list[PaletteSwatch] = []
    pooled_clusters: list[tuple[np.ndarray, float]] = []
    if include_color:
        if len(paths) == 1:
            pooled_lab = per_image_labs[0]
        else:
            rng = np.random.default_rng(42)
            per_cap = max(2000, 12000 // len(paths))
            chunks = []
            for lab in per_image_labs:
                if lab.shape[0] > per_cap:
                    chosen = rng.choice(lab.shape[0], size=per_cap, replace=False)
                    chunks.append(lab[chosen])
                else:
                    chunks.append(lab)
            pooled_lab = np.vstack(chunks)
        pooled_clusters = _kmeans_oklab(pooled_lab, k=7, max_samples=12000, seed=42)
        palette = _clusters_to_swatches(pooled_clusters)

    # Dominant aspect ratio (mode, falling back to first image)
    ar_counts: dict[str, int] = {}
    for s in sources:
        ar_counts[s.aspect_ratio] = ar_counts.get(s.aspect_ratio, 0) + 1
    dominant_ar = max(ar_counts.items(), key=lambda kv: kv[1])[0]

    multi_consistency = None
    if len(paths) > 1:
        consistent_hexes: list[str] = []
        outlier_hexes: list[str] = []
        stability = 1.0
        if include_color and palette:
            threshold_count = math.ceil(len(paths) * 0.5)
            for swatch, (cent, _) in zip(palette, pooled_clusters):
                present_in = 0
                for img_clusters in per_image_clusters:
                    if any(delta_e_ok(cent, ic) < 0.11 for ic, _ in img_clusters):
                        present_in += 1
                if present_in >= threshold_count:
                    consistent_hexes.append(swatch.hex)
                else:
                    outlier_hexes.append(swatch.hex)
            stability = len(consistent_hexes) / max(1, len(palette))

        multi_consistency = MultiImageConsistency(
            palette_stability=round(stability, 4),
            luminance_std=round(float(np.std(per_image_medians)), 4),
            saturation_std=round(float(np.std(per_image_sats)), 4) if include_color else 0.0,
            consistent_hexes=consistent_hexes,
            outlier_hexes=outlier_hexes,
        )

    return CVTelemetry(
        image_count=len(paths),
        sources=sources,
        palette=palette,
        color_masked=not include_color,
        tone_profile=tone_profile,
        saturation_stats=sat_stats,
        texture_metrics=tex_metrics,
        craft_metrics=craft_metrics,
        dominant_aspect_ratio=dominant_ar,
        multi_image_consistency=multi_consistency,
    )
