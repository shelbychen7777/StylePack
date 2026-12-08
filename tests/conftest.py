"""Shared synthetic image fixtures and SemanticDraft helpers for StylePack tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image


def _save_np_image(arr: np.ndarray, path: Path) -> Path:
    clipped = np.clip(arr, 0, 255).astype(np.uint8)
    Image.fromarray(clipped, mode="RGB").save(path, format="PNG")
    return path


@pytest.fixture()
def neon_dark_image(tmp_path: Path) -> Path:
    """Synthetic 320x180 low-key midnight-indigo image with cyan/magenta accents & subtle film grain."""
    rng = np.random.default_rng(123)
    h, w = 180, 320
    img = np.zeros((h, w, 3), dtype=np.float64)
    # Midnight indigo base (#0B101B)
    img[:, :] = [11.0, 16.0, 27.0]
    # Secondary dark slate surface (#16243A)
    img[95:, :] = [22.0, 36.0, 58.0]
    # Vivid cyan rim stripe (#00D4C8) ~10%
    img[30:130, 35:68] = [0.0, 212.0, 200.0]
    # Vivid magenta accent block (#FF3E7F) ~8%
    img[45:125, 235:278] = [255.0, 62.0, 127.0]
    # Subtle analog film grain
    noise = rng.normal(0.0, 4.5, size=(h, w, 3))
    img += noise
    return _save_np_image(img, tmp_path / "neon_dark_1.png")


@pytest.fixture()
def neon_dark_image_2(tmp_path: Path) -> Path:
    """Second moodboard reference sharing the dark indigo + cyan/magenta palette plus a yellow outlier."""
    rng = np.random.default_rng(456)
    h, w = 180, 320
    img = np.zeros((h, w, 3), dtype=np.float64)
    img[:, :] = [12.0, 18.0, 30.0]
    img[100:, :] = [20.0, 34.0, 56.0]
    img[25:120, 40:75] = [0.0, 210.0, 198.0]
    img[40:115, 220:260] = [250.0, 65.0, 130.0]
    # Image-specific warm yellow subject blob (outlier across the 2-image set)
    img[55:105, 135:185] = [245.0, 215.0, 40.0]
    img += rng.normal(0.0, 4.0, size=(h, w, 3))
    return _save_np_image(img, tmp_path / "neon_dark_2.png")


@pytest.fixture()
def pastel_light_image(tmp_path: Path) -> Path:
    """Synthetic 240x240 high-key smooth Morandi warm cream & muted sage image."""
    h, w = 240, 240
    img = np.zeros((h, w, 3), dtype=np.float64)
    # Warm paper cream (#F4EFE6)
    img[:, :] = [244.0, 239.0, 230.0]
    # Soft sand band (#DDD0BF)
    img[140:, :] = [221.0, 208.0, 191.0]
    # Muted sage panel (#8FA394)
    img[50:150, 65:175] = [143.0, 163.0, 148.0]
    return _save_np_image(img, tmp_path / "pastel_light.png")


@pytest.fixture()
def grayscale_image(tmp_path: Path) -> Path:
    """Pure achromatic mid-key grayscale image for consistency-check testing."""
    h, w = 160, 160
    grad = np.linspace(30.0, 225.0, w, dtype=np.float64)
    img = np.tile(grad[None, :, None], (h, 1, 3))
    return _save_np_image(img, tmp_path / "grayscale.png")


@pytest.fixture()
def sample_neon_draft() -> dict[str, Any]:
    """Clean, leak-free SemanticDraft corresponding to neon_dark_image."""
    return {
        "id": "neon-rain-analog",
        "name": "雨夜霓虹胶片风",
        "language": "zh-CN",
        "summary": "深蓝黑暗调基底搭配高饱和青/洋红边缘光，带细腻 35mm 胶片颗粒与湿润反光。",
        "tags": ["霓虹", "胶片", "暗调", "电影感", "neo-noir", "analog-35mm"],
        "suitable_for": ["image_gen", "web_ui", "ppt", "poster"],
        "visual_dna": {
            "color_system": {
                "harmony": "split-complementary cyan and magenta over midnight indigo",
                "temperature": "cool dark base with vivid neon highlights",
                "contrast_character": "deep crushed indigo shadows with luminous specular accents",
                "palette_notes": "大面积深蓝黑营造沉浸呼吸感，青色与洋红克制用于焦点与边缘高光。",
            },
            "lighting": {
                "source_type": "practical ambient neon edge light",
                "direction": "strong rim lighting with bounced specular sheen",
                "softness": "halated glowing highlights against crisp dark silhouettes",
                "shadow_quality": "rich indigo-tinted shadows, never flat gray",
                "atmosphere": "subtle nocturnal mist diffusion and soft halation",
            },
            "medium_and_texture": {
                "primary_medium": "35mm anamorphic cinema still photography",
                "secondary_influences": ["neo-noir cinematography"],
                "brushwork_or_linework": "vintage anamorphic optics with gentle highlight bloom",
                "surface_grain": "fine organic analog film grain",
                "material_finishes": ["wet glossy reflections", "matte deep indigo backdrop"],
            },
            "composition_and_geometry": {
                "shape_language": "clean architectural contours softened by luminous glow",
                "spatial_density": "generous dark negative space framing bright accents",
                "framing_tendency": "cinematic wide-frame depth with shallow bokeh",
                "depth_of_field": "shallow cinematic focus falloff",
                "visual_rhythm": "calm dark expanse punctuated by sharp luminous focal points",
            },
            "atmosphere_and_semantics": {
                "mood_keywords": ["沉浸", "冷峻", "夜色电影感"],
                "era_or_movement": "late-1980s neo-noir cinema",
                "emotional_valence": "contemplative nocturnal tension",
                "energy_level": "restrained tension",
            },
            "typography_and_graphic_cues": None,
            "constraints": {
                "positive_invariants": [
                    "deep midnight-indigo shadow base",
                    "cyan and magenta rim-light accent contrast",
                    "subtle 35mm film grain with soft highlight halation",
                ],
                "negative_avoid": [
                    "flat daylight illumination",
                    "washed-out pastel palette",
                    "glossy plastic CGI look",
                ],
                "stripped_subjects": [
                    "cat",
                    "raindrops",
                    "alleyway",
                    "kanji signboard",
                    "猫",
                ],
            },
        },
        "prompt_seeds": {
            "core_style_en": "35mm anamorphic cinema still photography, neo-noir atmospheric aesthetic",
            "lighting_color_en": "deep midnight-indigo shadows contrasted with luminous cyan (#00D4C8) and magenta (#FF3E7F) rim lighting, subtle halation",
            "texture_medium_en": "fine analog film grain, subtle lens bloom, wet specular reflections against matte dark shadows",
            "composition_en": "cinematic wide-frame depth of field with generous dark negative space",
            "negative_en": "flat daylight, washed-out pastel, plastic CGI, harsh digital HDR",
            "core_style_zh": "35mm 变形宽银幕电影剧照风格，新黑色电影氛围",
            "lighting_color_zh": "深邃午夜蓝黑暗部与发光青色、洋红轮廓光高对比碰撞，轻微光晕",
            "texture_medium_zh": "细腻胶片颗粒、柔和镜头光晕与湿润高光反射",
            "composition_zh": "电影感浅景深与克制的大面积暗色留白",
            "negative_zh": "平淡日光、粉彩糖果色、塑料感3D、生硬HDR",
        },
        "design_hints": {
            "preferred_polarity": "dark",
            "suggested_fonts": ["Space Grotesk", "Inter", "Noto Sans SC", "JetBrains Mono"],
        },
    }
