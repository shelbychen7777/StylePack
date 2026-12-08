"""Canonical Style IR (Intermediate Representation) Pydantic v2 models."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stylepack import SCHEMA_VERSION

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

SuitableTarget = Literal["image_gen", "web_ui", "ppt", "poster"]
IntensityLevel = Literal["subtle", "balanced", "strong"]
ImageDialect = Literal["natural", "midjourney", "sdxl"]
ThemePolarity = Literal["light", "dark", "high-contrast"]
DimensionKey = Literal["medium", "line_form", "color_light", "texture", "composition_detail"]
ALL_DIMENSIONS: tuple[DimensionKey, ...] = (
    "medium",
    "line_form",
    "color_light",
    "texture",
    "composition_detail",
)

PillarKey = Literal[
    "medium_shading",
    "line_edge",
    "form_stylization",
    "color_value",
    "lighting_optics",
    "texture_substrate",
    "detail_economy",
    "composition_motifs",
]
ALL_PILLARS: tuple[PillarKey, ...] = (
    "medium_shading",
    "line_edge",
    "form_stylization",
    "color_value",
    "lighting_optics",
    "texture_substrate",
    "detail_economy",
    "composition_motifs",
)

PILLAR_LABELS_ZH: dict[PillarKey, str] = {
    "medium_shading": "媒介着色",
    "line_edge": "线条边缘",
    "form_stylization": "形体比例",
    "color_value": "色彩影调",
    "lighting_optics": "光影光学",
    "texture_substrate": "肌理颗粒",
    "detail_economy": "细节留白",
    "composition_motifs": "构图符号",
}

PILLAR_PRESETS: dict[str, tuple[PillarKey, ...]] = {
    "full": ALL_PILLARS,
    "line_only": ("line_edge",),
    "line_and_form": ("line_edge", "form_stylization"),
    "composition_only": ("composition_motifs", "detail_economy"),
    "color_and_light": ("color_value", "lighting_optics"),
    "texture_medium": ("medium_shading", "texture_substrate"),
}


def resolve_selected_pillars(
    selected_dimensions: Optional[Sequence[str]] = None,
    preset: Optional[str] = None,
) -> list[PillarKey]:
    """Resolve 1..8 canonical pre-extraction pillars from an explicit list or named preset."""
    if preset:
        key = preset.strip().lower()
        if key not in PILLAR_PRESETS:
            raise ValueError(
                f"Unknown extraction preset: {preset!r}. Valid presets: {sorted(PILLAR_PRESETS)}"
            )
        return list(PILLAR_PRESETS[key])

    if not selected_dimensions:
        return list(ALL_PILLARS)

    alias_map: dict[str, list[PillarKey]] = {
        "medium": ["medium_shading"],
        "shading": ["medium_shading"],
        "line": ["line_edge"],
        "lines": ["line_edge"],
        "edge": ["line_edge"],
        "form": ["form_stylization"],
        "line_form": ["line_edge", "form_stylization"],
        "color": ["color_value"],
        "palette": ["color_value"],
        "lighting": ["lighting_optics"],
        "light": ["lighting_optics"],
        "color_light": ["color_value", "lighting_optics"],
        "texture": ["texture_substrate"],
        "grain": ["texture_substrate"],
        "detail": ["detail_economy"],
        "composition": ["composition_motifs"],
        "composition_detail": ["composition_motifs", "detail_economy"],
    }
    valid_set = set(ALL_PILLARS)
    resolved: set[PillarKey] = set()
    for raw in selected_dimensions:
        tok = raw.strip().lower()
        if not tok:
            continue
        if tok in valid_set:
            resolved.add(tok)  # type: ignore[arg-type]
        elif tok in alias_map:
            resolved.update(alias_map[tok])
        else:
            raise ValueError(
                f"Unknown extraction pillar: {raw!r}. Valid pillars: {list(ALL_PILLARS)}"
            )
    if not resolved:
        raise ValueError("At least one pillar must be selected for extraction.")
    return [p for p in ALL_PILLARS if p in resolved]


def _validate_hex(value: str) -> str:
    cleaned = value.strip()
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    if not HEX_RE.match(cleaned):
        raise ValueError(f"Invalid hex color: {value!r} (expected #RRGGBB)")
    return cleaned.upper()


def slugify_style_id(text: str, fallback: str = "custom-style") -> str:
    """Convert arbitrary text into a safe lowercase slug matching SLUG_RE."""
    lowered = text.strip().lower()
    ascii_only = re.sub(r"[^a-z0-9_-]+", "-", lowered)
    compact = re.sub(r"-{2,}", "-", ascii_only).strip("-_")
    if not compact:
        compact = fallback
    if not compact[0].isalnum():
        compact = f"s-{compact}"
    return compact[:64]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SourceImageInfo(BaseModel):
    sha256: str = Field(..., min_length=16, description="SHA-256 fingerprint of source image")
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    aspect_ratio: str = Field(..., description="Canonical aspect ratio such as 16:9 or 4:3")
    ref_path: Optional[str] = Field(
        default=None,
        description="Relative path inside refs/ when --keep-refs is enabled; null otherwise",
    )


class ExtractionProvenance(BaseModel):
    mode: Literal["host_agent", "byok", "manual", "refined"] = "host_agent"
    provider: Optional[str] = None
    model: Optional[str] = None
    intent_hints: Optional[str] = None


class RoundTripVerification(BaseModel):
    neutral_subject: str
    test_image_path: Optional[str] = None
    palette_fidelity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    lighting_atmosphere: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    medium_texture: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    form_and_line_fidelity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    composition_detail_fidelity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    subject_isolation: float = Field(..., ge=0.0, le=1.0)
    overall_score: float = Field(..., ge=0.0, le=1.0)
    passed: bool
    delta_e_ok: Optional[float] = Field(default=None, ge=0.0)
    craft_deltas: Optional[dict[str, float]] = None
    evaluated_dimensions: list[str] = Field(default_factory=list)
    notes: str = ""
    suggested_patches: list[str] = Field(default_factory=list)
    verified_at: datetime = Field(default_factory=utc_now)


class VerificationRecord(BaseModel):
    static_passed: bool = True
    static_errors: list[str] = Field(default_factory=list)
    static_warnings: list[str] = Field(default_factory=list)
    roundtrip: Optional[RoundTripVerification] = None


class StyleMeta(BaseModel):
    id: str = Field(..., description="Unique URL/filesystem-safe style identifier")
    name: str = Field(..., min_length=1, max_length=120)
    version: int = Field(default=1, ge=1)
    parent_id: Optional[str] = Field(
        default=None, description="Parent style ID if derived via refine"
    )
    pack_kind: Literal["full", "partial"] = Field(
        default="full",
        description="'full' when all 8 pillars were extracted; 'partial' for targeted modular packs",
    )
    extracted_dimensions: list[PillarKey] = Field(
        default_factory=lambda: list(ALL_PILLARS),
        description="Exact subset of the 8 pillars explicitly extracted into this Style Pack",
    )
    language: str = Field(default="zh-CN")
    summary: str = Field(..., min_length=1, max_length=500)
    tags: list[str] = Field(default_factory=list)
    suitable_for: list[SuitableTarget] = Field(
        default_factory=lambda: ["image_gen", "web_ui", "ppt", "poster"]
    )
    sources: list[SourceImageInfo] = Field(default_factory=list)
    extraction: ExtractionProvenance = Field(default_factory=ExtractionProvenance)
    verification: VerificationRecord = Field(default_factory=VerificationRecord)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("id")
    @classmethod
    def check_slug(cls, v: str) -> str:
        if not SLUG_RE.match(v):
            raise ValueError(
                f"Style id {v!r} must match ^[a-z0-9][a-z0-9_-]{{0,63}}$"
            )
        return v

    @model_validator(mode="after")
    def sync_pack_kind(self) -> "StyleMeta":
        if not self.extracted_dimensions:
            self.extracted_dimensions = list(ALL_PILLARS)
        self.pack_kind = "full" if set(self.extracted_dimensions) == set(ALL_PILLARS) else "partial"
        return self


class PaletteSwatch(BaseModel):
    hex: str
    oklch: tuple[float, float, float] = Field(
        ..., description="(L in [0,1], C >= 0, H in [0,360))"
    )
    ratio: float = Field(..., ge=0.0, le=1.0)
    chroma: float = Field(default=0.0, ge=0.0)
    luminance: float = Field(default=0.0, ge=0.0, le=1.0)
    role_hint: str = "neutral"

    @field_validator("hex")
    @classmethod
    def check_hex(cls, v: str) -> str:
        return _validate_hex(v)


class ToneProfile(BaseModel):
    key: Literal["low-key", "mid-key", "high-key"]
    median_luminance: float = Field(..., ge=0.0, le=1.0)
    mean_luminance: float = Field(..., ge=0.0, le=1.0)
    contrast_p95_p05: float = Field(..., ge=0.0, le=1.0)
    dynamic_range: Literal["low", "medium", "high"]
    dark_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    mid_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    light_ratio: float = Field(default=0.0, ge=0.0, le=1.0)


class SaturationStats(BaseModel):
    mean: float = Field(..., ge=0.0, le=1.0)
    p90: float = Field(..., ge=0.0, le=1.0)
    profile: Literal[
        "achromatic",
        "muted",
        "balanced",
        "muted-base-vivid-accents",
        "vivid",
    ]


class TextureMetrics(BaseModel):
    edge_density: float = Field(..., ge=0.0, le=1.0)
    high_freq_grain: float = Field(..., ge=0.0, le=1.0)
    sharpness_score: float = Field(..., ge=0.0, le=1.0)


class CraftMetrics(BaseModel):
    """v1.1 deterministic pure-NumPy visual craft measurements supporting shading, line, detail & tint."""

    flat_region_ratio: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Proportion of low-variance flat color regions (high = cel/flat vector, low = textured/volumetric)",
    )
    dark_outline_ratio: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Proportion of dark ink/contour edge pixels bordered by lighter regions",
    )
    detail_concentration: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Spatial Gini-like concentration of edge detail across 8x8 blocks (high = selective detail + negative space)",
    )
    margin_openness: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Quiet/low-gradient openness along the outer 12% page margin",
    )
    shadow_tint: str = Field(
        default="neutral",
        description="Semantic OKLAB chromatic bias of bottom-20% dark pixels (e.g. cool-indigo, warm-umber, green-film, neutral)",
    )
    highlight_tint: str = Field(
        default="neutral",
        description="Semantic OKLAB chromatic bias of top-20% highlight pixels (e.g. warm-cream, cool-cyan, neutral)",
    )
    shadow_oklab_ab: tuple[float, float] = (0.0, 0.0)
    highlight_oklab_ab: tuple[float, float] = (0.0, 0.0)


class MultiImageConsistency(BaseModel):
    palette_stability: float = Field(..., ge=0.0, le=1.0)
    luminance_std: float = Field(..., ge=0.0)
    saturation_std: float = Field(..., ge=0.0)
    consistent_hexes: list[str] = Field(default_factory=list)
    outlier_hexes: list[str] = Field(default_factory=list)


class CVTelemetry(BaseModel):
    image_count: int = Field(..., ge=1)
    sources: list[SourceImageInfo] = Field(default_factory=list)
    palette: list[PaletteSwatch] = Field(default_factory=list)
    color_masked: bool = Field(
        default=False,
        description="True when color_value pillar was intentionally excluded and palette/tints were masked",
    )
    tone_profile: ToneProfile
    saturation_stats: SaturationStats
    texture_metrics: TextureMetrics
    craft_metrics: Optional[CraftMetrics] = None
    dominant_aspect_ratio: str = "16:9"
    multi_image_consistency: Optional[MultiImageConsistency] = None


class ColorSystemDNA(BaseModel):
    harmony: str
    temperature: str
    contrast_character: str
    palette_notes: str


class LightingDNA(BaseModel):
    source_type: str
    direction: str
    softness: str
    shadow_quality: str
    atmosphere: str


class MediumTextureDNA(BaseModel):
    primary_medium: str
    shading_paradigm: Optional[str] = Field(
        default=None,
        description="Rendering/shading mechanism e.g. hard-edge cel two-tone, layered transparent wash, painterly impasto, flat vector, photorealistic volumetric",
    )
    secondary_influences: list[str] = Field(default_factory=list)
    brushwork_or_linework: str
    surface_grain: str
    material_finishes: list[str] = Field(default_factory=list)


class FormStylizationDNA(BaseModel):
    """v1.1 Pillar: Form abstraction, anatomical proportions, and geometric distortion."""

    abstraction_level: str = Field(
        ...,
        description="Degree of stylization e.g. photorealistic, semi-stylized graphic, expressive manga exaggeration, geometric minimalist",
    )
    proportion_character: str = Field(
        ...,
        description="Proportion tendencies e.g. natural anatomy, elongated dynamic limbs, chunky cute chibi, angular architectural",
    )
    silhouette_and_anatomy: str = ""
    distortion_or_exaggeration: str = ""


class LineEdgeDNA(BaseModel):
    """v1.1 Pillar: Explicit outline presence, line weight behavior, and edge treatment."""

    outline_presence: str = Field(
        ...,
        description="e.g. crisp hand-inked black outlines, colored subtle outlines, lineless painterly edges, uniform technical pen",
    )
    line_weight_behavior: str = Field(
        ...,
        description="e.g. dynamic tapered thick-to-thin G-pen strokes, monoline uniform weight, none",
    )
    edge_treatment: str = Field(
        ...,
        description="e.g. hard crisp graphic cut, lost-and-found painterly blending, optical bokeh falloff, watercolor bleed",
    )
    hatching_or_contour_craft: str = ""


class DetailEconomyDNA(BaseModel):
    """v1.1 Pillar: Where detail concentrates vs. where surfaces intentionally simplify."""

    density_distribution: str = Field(
        ...,
        description="e.g. intricate focal clusters against clean flat open paper, uniformly dense fine texture, minimalist flat planes",
    )
    focal_vs_simplified_contrast: str = Field(
        ...,
        description="How high-detail anchor areas contrast with broad simplified color masses",
    )
    negative_space_role: str = Field(
        ...,
        description="Role of calm breathing space or page margins",
    )
    surface_clutter_tolerance: str = ""


class CompositionGeometryDNA(BaseModel):
    shape_language: str
    spatial_density: str
    framing_tendency: str
    depth_of_field: str = ""
    visual_rhythm: str


class AtmosphereSemanticsDNA(BaseModel):
    mood_keywords: list[str] = Field(default_factory=list)
    era_or_movement: str
    emotional_valence: str = ""
    energy_level: str


class TypographyGraphicCues(BaseModel):
    display_character: str
    body_character: str
    graphic_motifs: list[str] = Field(default_factory=list)
    layout_style: str = ""


class StyleConstraints(BaseModel):
    positive_invariants: list[str] = Field(..., min_length=1)
    negative_avoid: list[str] = Field(default_factory=list)
    stripped_subjects: list[str] = Field(
        default_factory=list,
        description="Concrete subjects/objects/text detected in source image(s) and stripped to prevent leakage",
    )


class VisualDNA(BaseModel):
    color_system: Optional[ColorSystemDNA] = None
    lighting: Optional[LightingDNA] = None
    medium_and_texture: Optional[MediumTextureDNA] = None
    form_and_stylization: Optional[FormStylizationDNA] = None
    line_and_edge: Optional[LineEdgeDNA] = None
    detail_economy: Optional[DetailEconomyDNA] = None
    composition_and_geometry: Optional[CompositionGeometryDNA] = None
    atmosphere_and_semantics: Optional[AtmosphereSemanticsDNA] = None
    typography_and_graphic_cues: Optional[TypographyGraphicCues] = None
    constraints: StyleConstraints


class PromptSeeds(BaseModel):
    core_style_en: Optional[str] = None
    line_edge_en: Optional[str] = None
    form_stylization_en: Optional[str] = None
    form_line_en: Optional[str] = None
    color_value_en: Optional[str] = None
    lighting_optics_en: Optional[str] = None
    lighting_color_en: Optional[str] = None
    texture_medium_en: Optional[str] = None
    detail_shading_en: Optional[str] = None
    composition_en: Optional[str] = None
    negative_en: str = Field(default="")
    core_style_zh: Optional[str] = None
    line_edge_zh: Optional[str] = None
    form_stylization_zh: Optional[str] = None
    form_line_zh: Optional[str] = None
    color_value_zh: Optional[str] = None
    lighting_optics_zh: Optional[str] = None
    lighting_color_zh: Optional[str] = None
    texture_medium_zh: Optional[str] = None
    detail_shading_zh: Optional[str] = None
    composition_zh: Optional[str] = None
    negative_zh: Optional[str] = None

    @model_validator(mode="after")
    def ensure_at_least_one_seed(self) -> "PromptSeeds":
        positive_fields = (
            self.core_style_en,
            self.line_edge_en,
            self.form_stylization_en,
            self.form_line_en,
            self.color_value_en,
            self.lighting_optics_en,
            self.lighting_color_en,
            self.texture_medium_en,
            self.detail_shading_en,
            self.composition_en,
            self.core_style_zh,
            self.line_edge_zh,
            self.form_stylization_zh,
            self.form_line_zh,
            self.color_value_zh,
            self.lighting_optics_zh,
            self.lighting_color_zh,
            self.texture_medium_zh,
            self.detail_shading_zh,
            self.composition_zh,
        )
        if not any(f and f.strip() for f in positive_fields):
            raise ValueError("PromptSeeds must contain at least one non-empty style seed clause.")
        return self


class DesignHints(BaseModel):
    """Optional semantic hints from VLM to guide deterministic WCAG design projection."""

    preferred_polarity: Optional[ThemePolarity] = None
    border_radius: Optional[str] = None
    shadow_feel: Optional[str] = None
    texture_hint: Optional[str] = None
    display_style: Optional[str] = None
    body_style: Optional[str] = None
    suggested_fonts: list[str] = Field(default_factory=list)
    whitespace: Optional[str] = None
    hierarchy: Optional[str] = None
    grid_feel: Optional[str] = None


class SemanticColors(BaseModel):
    bg: str
    surface: str
    surface_elevated: str
    text_primary: str
    text_secondary: str
    accent: str
    accent_secondary: str
    accent_on_accent: str
    border: str

    @field_validator(
        "bg",
        "surface",
        "surface_elevated",
        "text_primary",
        "text_secondary",
        "accent",
        "accent_secondary",
        "accent_on_accent",
        "border",
    )
    @classmethod
    def check_hex_fields(cls, v: str) -> str:
        return _validate_hex(v)


class WCAGReport(BaseModel):
    text_primary_on_bg: float
    text_secondary_on_bg: float
    accent_on_bg: float
    accent_on_accent_ratio: float
    passes_aa: bool
    passes_aaa_primary: bool
    auto_adjusted_tokens: list[str] = Field(default_factory=list)


class SurfaceStyle(BaseModel):
    border_radius: str
    shadow_recipe: str
    texture_hint: str
    border_style: str = "1px solid var(--sp-border)"


class TypographyPairing(BaseModel):
    display_style: str
    body_style: str
    suggested_fonts: list[str] = Field(default_factory=list)
    letter_spacing_feel: str = "normal"


class LayoutRhythm(BaseModel):
    whitespace: str
    hierarchy: str
    grid_feel: str = "balanced editorial grid"


class DesignProjection(BaseModel):
    theme_polarity: ThemePolarity
    semantic_colors: SemanticColors
    wcag_report: WCAGReport
    surface_style: SurfaceStyle
    typography_pairing: TypographyPairing
    layout_rhythm: LayoutRhythm


class NeuralRefsExtension(BaseModel):
    """Reserved v2 extension slot for ComfyUI / IP-Adapter / Style LoRA assets."""

    ip_adapter: Optional[dict[str, Any]] = None
    style_lora: Optional[dict[str, Any]] = None
    comfyui_workflow: Optional[dict[str, Any]] = None
    embeddings: list[dict[str, Any]] = Field(default_factory=list)


class StyleExtensions(BaseModel):
    model_config = ConfigDict(extra="allow")

    neural_refs: NeuralRefsExtension = Field(default_factory=NeuralRefsExtension)


class SemanticDraft(BaseModel):
    """Compact semantic output produced by a VLM (Host Agent or BYOK provider) in Stage 2.

    Separating SemanticDraft from CVTelemetry and DesignProjection avoids VLM transcription
    errors on hex codes and guarantees mathematically accurate WCAG calibration in Stage 3.
    """

    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=120)
    language: str = Field(default="zh-CN")
    summary: str = Field(..., min_length=1, max_length=500)
    tags: list[str] = Field(default_factory=list)
    suitable_for: list[SuitableTarget] = Field(
        default_factory=lambda: ["image_gen", "web_ui", "ppt", "poster"]
    )
    visual_dna: VisualDNA
    prompt_seeds: PromptSeeds
    design_hints: Optional[DesignHints] = None


class StyleIR(BaseModel):
    """Canonical Style Pack Intermediate Representation (style.json)."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    meta: StyleMeta
    cv_telemetry: CVTelemetry
    visual_dna: VisualDNA
    prompt_seeds: PromptSeeds
    design_projection: Optional[DesignProjection] = None
    extensions: StyleExtensions = Field(default_factory=StyleExtensions)


class StyleIndexEntry(BaseModel):
    """Lightweight registry summary (~130 tokens) for fast Agent discovery."""

    id: str
    name: str
    version: int = 1
    parent_id: Optional[str] = None
    pack_kind: Literal["full", "partial"] = "full"
    extracted_dimensions: list[PillarKey] = Field(default_factory=lambda: list(ALL_PILLARS))
    scope: Literal["global", "local"] = "global"
    summary: str
    tags: list[str] = Field(default_factory=list)
    suitable_for: list[SuitableTarget] = Field(default_factory=list)
    palette_hexes: list[str] = Field(default_factory=list)
    theme_polarity: Optional[ThemePolarity] = None
    key: Literal["low-key", "mid-key", "high-key"] = "mid-key"
    primary_medium: str = ""
    verified_score: Optional[float] = None
    path: str = ""
    updated_at: datetime = Field(default_factory=utc_now)


class StyleIndex(BaseModel):
    schema_version: str = Field(default=SCHEMA_VERSION)
    updated_at: datetime = Field(default_factory=utc_now)
    styles: list[StyleIndexEntry] = Field(default_factory=list)
