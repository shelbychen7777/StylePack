"""Abstract VLM/ImageGen provider interfaces, disentanglement rubrics, and env-based factory."""

from __future__ import annotations

import base64
import copy
import io
import json
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from PIL import Image
from pydantic import ValidationError

from stylepack.schema.ir import (
    ALL_PILLARS,
    PILLAR_LABELS_ZH,
    CVTelemetry,
    PillarKey,
    SemanticDraft,
    StyleIR,
    resolve_selected_pillars,
)

FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


def build_semantic_draft_template(
    selected_dimensions: Optional[Sequence[PillarKey]] = None,
) -> str:
    """Build a concrete SemanticDraft JSON template containing ONLY the selected pillars."""
    selected = set(selected_dimensions or ALL_PILLARS)

    vd: dict[str, Any] = {}
    if "color_value" in selected:
        vd["color_system"] = {
            "harmony": "<color harmony type in concise English>",
            "temperature": "<warm/cool balance>",
            "contrast_character": "<highlight/shadow contrast character>",
            "palette_notes": "<how dominant/secondary/accent colors interact, in user language>",
        }
    else:
        vd["color_system"] = None

    if "lighting_optics" in selected:
        vd["lighting"] = {
            "source_type": "<light source character>",
            "direction": "<key light direction>",
            "softness": "<hard/soft edge transition>",
            "shadow_quality": "<shadow tone and depth>",
            "atmosphere": "<air/haze/halation/optical lens character>",
        }
    else:
        vd["lighting"] = None

    if "medium_shading" in selected or "texture_substrate" in selected:
        vd["medium_and_texture"] = {
            "primary_medium": "<core artistic or photographic medium>",
            "shading_paradigm": (
                "<rendering/shading mechanism e.g. hard-edge cel, transparent wash, impasto, flat vector>"
                if "medium_shading" in selected
                else None
            ),
            "secondary_influences": ["<optional secondary medium>"],
            "brushwork_or_linework": "<brush strokes, pen craft, or lens optics>",
            "surface_grain": "<paper tooth, film grain, or clean digital finish>",
            "material_finishes": ["<matte/glossy/wet/translucent finish>"],
        }
    else:
        vd["medium_and_texture"] = None

    if "form_stylization" in selected:
        vd["form_and_stylization"] = {
            "abstraction_level": "<photorealistic / semi-stylized graphic / expressive manga exaggeration / geometric minimalist>",
            "proportion_character": "<natural anatomy / dynamic foreshortened / chunky stylized / architectural geometric>",
            "silhouette_and_anatomy": "<silhouette simplification and shape rhythm>",
            "distortion_or_exaggeration": "<perspective or form exaggeration tendencies, or none>",
        }
    else:
        vd["form_and_stylization"] = None

    if "line_edge" in selected:
        vd["line_and_edge"] = {
            "outline_presence": "<crisp hand-inked black outlines / colored outlines / lineless painterly / uniform technical pen>",
            "line_weight_behavior": "<dynamic tapered thick-to-thin / uniform monoline / none>",
            "edge_treatment": "<hard crisp graphic cut / soft optical bokeh / lost-and-found painterly blending / bleed>",
            "hatching_or_contour_craft": "<directional cross-hatching, stippling, screentone, or none>",
        }
    else:
        vd["line_and_edge"] = None

    if "detail_economy" in selected:
        vd["detail_economy"] = {
            "density_distribution": "<selective intricate focal clusters against clean open space / uniformly dense / minimalist flat>",
            "focal_vs_simplified_contrast": "<how high-detail regions contrast with broad simplified masses>",
            "negative_space_role": "<breathing margins, open backdrop, or full-bleed framing>",
            "surface_clutter_tolerance": "<low clean restraint / moderate / high ornate maximalism>",
        }
    else:
        vd["detail_economy"] = None

    if "composition_motifs" in selected:
        vd["composition_and_geometry"] = {
            "shape_language": "<angular/organic/geometric silhouette character>",
            "spatial_density": "<negative space vs dense focal clustering>",
            "framing_tendency": "<camera/layout framing tendencies>",
            "depth_of_field": "<shallow/deep focus character>",
            "visual_rhythm": "<eye flow and compositional rhythm>",
        }
        vd["atmosphere_and_semantics"] = {
            "mood_keywords": ["<mood keyword in user language>"],
            "era_or_movement": "<art movement, era, or visual tradition>",
            "emotional_valence": "<emotional feel>",
            "energy_level": "<calm/restrained/dynamic/explosive>",
        }
    else:
        vd["composition_and_geometry"] = None
        vd["atmosphere_and_semantics"] = (
            {
                "mood_keywords": ["<mood keyword in user language>"],
                "era_or_movement": "<art movement, era, or visual tradition>",
                "emotional_valence": "<emotional feel>",
                "energy_level": "<calm/restrained/dynamic/explosive>",
            }
            if selected == set(ALL_PILLARS)
            else None
        )

    vd["typography_and_graphic_cues"] = None
    vd["constraints"] = {
        "positive_invariants": [
            "<must-preserve invariant strictly for selected pillar(s), NO stripped subjects or excluded dimensions>"
        ],
        "negative_avoid": ["<anti-style trait to avoid>"],
        "stripped_subjects": ["<concrete source subject/object/character/text>"],
    }

    ps: dict[str, Any] = {}
    if "medium_shading" in selected:
        ps["core_style_en"] = "<idiomatic English core medium & shading paradigm, NO stripped subjects>"
        ps["core_style_zh"] = "<optional concise Chinese medium & shading>"
    if "line_edge" in selected:
        ps["line_edge_en"] = "<idiomatic English outline grammar, line-weight taper, hatching & edge treatment>"
        ps["line_edge_zh"] = "<optional concise Chinese line & edge grammar>"
    if "form_stylization" in selected:
        ps["form_stylization_en"] = "<idiomatic English form abstraction, proportions & silhouette stylization>"
        ps["form_stylization_zh"] = "<optional concise Chinese form & proportion stylization>"
    if "color_value" in selected:
        ps["color_value_en"] = "<idiomatic English exact CV HEX palette, value key & chromatic harmony>"
        ps["color_value_zh"] = "<optional concise Chinese palette & value harmony>"
    if "lighting_optics" in selected:
        ps["lighting_optics_en"] = "<idiomatic English lighting physics, shadows, atmosphere & lens optics>"
        ps["lighting_optics_zh"] = "<optional concise Chinese lighting & optics>"
    if "texture_substrate" in selected:
        ps["texture_medium_en"] = "<idiomatic English substrate grain, brushwork & tactile surface finish>"
        ps["texture_medium_zh"] = "<optional concise Chinese texture & substrate>"
    if "detail_economy" in selected:
        ps["detail_shading_en"] = "<idiomatic English detail economy & negative space balance>"
        ps["detail_shading_zh"] = "<optional concise Chinese detail economy>"
    if "composition_motifs" in selected:
        ps["composition_en"] = "<idiomatic English compositional framing, perspective & graphic motifs>"
        ps["composition_zh"] = "<optional concise Chinese composition & motifs>"
    ps["negative_en"] = "<comma-separated English negative traits to exclude>"
    ps["negative_zh"] = "<optional concise Chinese negative traits>"

    template_obj: dict[str, Any] = {
        "id": "<optional-lowercase-english-slug-or-null>",
        "name": "<short display name in user language>",
        "language": "<user language e.g. zh-CN>",
        "summary": "<1-2 sentence summary describing ONLY the selected pillar(s), in user language>",
        "tags": ["<user-language-tag>", "<english-search-tag>"],
        "suitable_for": ["image_gen", "web_ui", "ppt", "poster"] if "color_value" in selected else ["image_gen", "poster"],
        "visual_dna": vd,
        "prompt_seeds": ps,
    }
    if "color_value" in selected:
        template_obj["design_hints"] = {
            "preferred_polarity": "light or dark or high-contrast",
            "border_radius": "<optional CSS radius feel>",
            "suggested_fonts": ["<optional font 1>", "<optional font 2>"],
            "whitespace": "<optional layout whitespace feel>",
        }
    else:
        template_obj["design_hints"] = None

    return json.dumps(template_obj, ensure_ascii=False, indent=2)


SEMANTIC_DRAFT_TEMPLATE = build_semantic_draft_template(ALL_PILLARS)


def encode_image_base64(
    path: str | Path,
    max_side: int = 1024,
    grayscale: bool = False,
) -> tuple[str, str]:
    """Load an image, optionally desaturate to grayscale, downscale, and return (b64_jpeg, mime)."""
    p = Path(path).expanduser().resolve()
    with Image.open(p) as img:
        proc = img.convert("L").convert("RGB") if grayscale else img.convert("RGB")
        w, h = proc.size
        scale = min(1.0, max_side / max(w, h))
        if scale < 1.0:
            proc = proc.resize(
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                Image.Resampling.LANCZOS,
            )
        buf = io.BytesIO()
        proc.save(buf, format="JPEG", quality=90, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return b64, "image/jpeg"


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object robustly from plain JSON or markdown-fenced LLM output."""
    text = raw_text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    m = FENCE_RE.search(text)
    if m:
        parsed = json.loads(m.group(1))
        if isinstance(parsed, dict):
            return parsed

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"Could not parse JSON object from model response: {text[:300]!r}")


def build_extraction_rubric(
    cv: CVTelemetry,
    intent_hints: Optional[str] = None,
    language: str = "zh-CN",
    selected_dimensions: Optional[Sequence[str]] = None,
) -> str:
    """Build the 2-step Content-Style Disentanglement prompt scoped strictly to selected_dimensions."""
    pillars = resolve_selected_pillars(selected_dimensions)
    is_partial = set(pillars) != set(ALL_PILLARS)
    include_color = "color_value" in pillars
    excluded = [p for p in ALL_PILLARS if p not in pillars]

    telemetry_lines = [
        f"- Image count: {cv.image_count} | Dominant aspect ratio: {cv.dominant_aspect_ratio}",
        f"- Tone profile: key={cv.tone_profile.key}, median_luminance={cv.tone_profile.median_luminance}, contrast_p95_p05={cv.tone_profile.contrast_p95_p05} ({cv.tone_profile.dynamic_range})",
        f"- Texture: edge_density={cv.texture_metrics.edge_density}, high_freq_grain={cv.texture_metrics.high_freq_grain}, sharpness={cv.texture_metrics.sharpness_score}",
    ]
    if include_color and cv.palette and not cv.color_masked:
        palette_summary = ", ".join(
            f"{sw.hex} ({sw.role_hint}, {sw.ratio * 100:.1f}%, OKLCH={sw.oklch})"
            for sw in cv.palette
        )
        telemetry_lines.insert(1, f"- Extracted OKLCH Palette: {palette_summary}")
        telemetry_lines.append(
            f"- Saturation: mean={cv.saturation_stats.mean}, p90={cv.saturation_stats.p90}, profile={cv.saturation_stats.profile}"
        )
    else:
        telemetry_lines.append(
            "- Color Palette: INTENTIONALLY MASKED / EXCLUDED (color is user-controlled; do NOT mention colors or #HEX codes!)"
        )

    if cv.craft_metrics is not None:
        cm = cv.craft_metrics
        tint_str = (
            f", shadow_tint={cm.shadow_tint}, highlight_tint={cm.highlight_tint}"
            if include_color and not cv.color_masked
            else ""
        )
        telemetry_lines.append(
            f"- Craft & Shading Telemetry: flat_region_ratio={cm.flat_region_ratio}, "
            f"dark_outline_ratio={cm.dark_outline_ratio}, detail_concentration={cm.detail_concentration}, "
            f"margin_openness={cm.margin_openness}{tint_str}"
        )

    multi_note = ""
    if cv.image_count > 1 and cv.multi_image_consistency is not None:
        mc = cv.multi_image_consistency
        multi_note = f"\nMulti-Image Synthesis Mode ({cv.image_count} images): Extract ONLY shared invariants across images."
        if include_color and not cv.color_masked:
            multi_note += (
                f"\n- Palette stability: {mc.palette_stability:.2f} | Consistent: {mc.consistent_hexes} | Outliers: {mc.outlier_hexes}"
            )

    hints_block = (
        f"\nUser Intent Hints (prioritize / respect these boundaries):\n- {intent_hints}\n"
        if intent_hints
        else ""
    )

    scope_block = ""
    if is_partial:
        sel_labels = ", ".join(f"{p} ({PILLAR_LABELS_ZH[p]})" for p in pillars)
        exc_labels = ", ".join(f"{p} ({PILLAR_LABELS_ZH[p]})" for p in excluded)
        color_ban = (
            "\n- CRITICAL COLOR BAN: `color_value` is EXCLUDED and the input image has been desaturated to grayscale. "
            "NEVER mention ANY chromatic color names (e.g. red, orange, blue, olive, warm cream, cyan, 红色, 橘色) or #HEX codes "
            "anywhere in `prompt_seeds`, `positive_invariants`, or `summary`! Keep the extracted craft 100% color-agnostic."
            if not include_color
            else ""
        )
        scope_block = f"""
=== PARTIAL EXTRACTION MODE (STRICT PILLAR FOCUS) ===
- EXTRACT ONLY THESE SELECTED PILLAR(S): {sel_labels}
- EXCLUDED PILLAR(S) (LEAVE `null`, DO NOT EXTRACT OR MENTION): {exc_labels}{color_ban}
- Concentrate 100% of your analytical precision on the selected pillar(s) so this Style Pack acts as a clean, composable building block.
"""

    template_json = build_semantic_draft_template(pillars)

    return f"""You are StylePack's Visual Style Analyst. Your task is to extract a reusable, subject-independent visual style from the reference image(s), returning ONLY a strict JSON object matching the `SemanticDraft` v1.2 schema.

=== GROUND-TRUTH CV TELEMETRY ===
{chr(10).join(telemetry_lines)}
{multi_note}{hints_block}{scope_block}
=== MANDATORY 2-STEP CONTENT-STYLE DISENTANGLEMENT ===
Step A (Explicit Subject Isolation):
  Identify every concrete subject, object, character, animal, specific location, or embedded text depicted in the source image(s) and list them in `visual_dna.constraints.stripped_subjects` (include both English and {language} terms if helpful).

Step B (Subject-Free Style Abstraction):
  Describe ONLY transferable visual craft for the selected pillar(s).
  STRICT RULE: NEVER mention any noun or phrase from `stripped_subjects` inside `prompt_seeds.*` or `visual_dna.constraints.positive_invariants`! An automated Subject Leakage Linter will reject the output if subjects leak.

=== LANGUAGE & FORMAT POLICY ===
- `language`: "{language}"
- `name`, `summary`, `tags` (include both `{language}` and English search tags).
- Populate ONLY the `prompt_seeds` keys shown in the template below in crisp, idiomatic **English** (and optionally matching `*_zh`). Avoid cliché buzzwords like "masterpiece, 8k, best quality".

=== REQUIRED OUTPUT JSON STRUCTURE (USE THESE EXACT KEYS — KEEP UNSELECTED SECTIONS AS `null`) ===
{template_json}

Return ONLY a valid JSON object matching this exact key structure. No markdown prose outside JSON."""


def _as_str(val: Any, default: str = "") -> str:
    if val is None:
        return default
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        return ", ".join(str(x).strip() for x in val if str(x).strip())
    if isinstance(val, dict):
        return ", ".join(f"{k}: {v}" for k, v in val.items() if v is not None)
    return str(val).strip()


def _as_str_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [s.strip() for s in val.replace("，", ",").split(",") if s.strip()]
    return [str(val).strip()]


def normalize_semantic_draft_dict(
    raw: dict[str, Any],
    selected_dimensions: Optional[Sequence[PillarKey]] = None,
) -> dict[str, Any]:
    """Defensively normalize common VLM key aliases, wrapper objects, and enforce partial-pack exclusions."""
    data = copy.deepcopy(raw)
    if not isinstance(data, dict):
        return {}

    # Unwrap common single-key wrappers such as {"SemanticDraft": {...}} or {"style": {...}}
    for wrapper in ("SemanticDraft", "semantic_draft", "style_draft", "draft", "style"):
        if wrapper in data and isinstance(data[wrapper], dict) and "visual_dna" not in data:
            data = data[wrapper]
            break

    # Normalize suitable_for aliases
    if "suitable_for" in data and isinstance(data["suitable_for"], list):
        alias_map = {
            "image": "image_gen",
            "image_generation": "image_gen",
            "t2i": "image_gen",
            "illustration": "image_gen",
            "ui": "web_ui",
            "web": "web_ui",
            "frontend": "web_ui",
            "slides": "ppt",
            "presentation": "ppt",
            "graphic": "poster",
        }
        valid = {"image_gen", "web_ui", "ppt", "poster"}
        cleaned_sf: list[str] = []
        for item in data["suitable_for"]:
            low = str(item).strip().lower()
            mapped = alias_map.get(low, low)
            if mapped in valid and mapped not in cleaned_sf:
                cleaned_sf.append(mapped)
        data["suitable_for"] = cleaned_sf or ["image_gen", "web_ui", "ppt", "poster"]

    # Normalize visual_dna section key aliases
    vd = data.get("visual_dna")
    if isinstance(vd, dict):
        section_aliases = {
            "color": "color_system",
            "colors": "color_system",
            "palette": "color_system",
            "lighting_and_atmosphere": "lighting",
            "light": "lighting",
            "medium": "medium_and_texture",
            "texture": "medium_and_texture",
            "medium_texture": "medium_and_texture",
            "form": "form_and_stylization",
            "stylization": "form_and_stylization",
            "form_stylization": "form_and_stylization",
            "line": "line_and_edge",
            "linework": "line_and_edge",
            "edges": "line_and_edge",
            "line_edge": "line_and_edge",
            "detail": "detail_economy",
            "detail_density": "detail_economy",
            "composition": "composition_and_geometry",
            "geometry": "composition_and_geometry",
            "atmosphere": "atmosphere_and_semantics",
            "mood": "atmosphere_and_semantics",
            "semantics": "atmosphere_and_semantics",
            "typography": "typography_and_graphic_cues",
        }
        for alias, canonical in section_aliases.items():
            if alias in vd and canonical not in vd and isinstance(vd[alias], dict):
                vd[canonical] = vd.pop(alias)

        # Stringify accidental non-string leaves in v1.1 sections
        for sec_name in ("form_and_stylization", "line_and_edge", "detail_economy"):
            sec = vd.get(sec_name)
            if isinstance(sec, dict):
                for sk, sv in list(sec.items()):
                    if sv is not None and not isinstance(sv, str):
                        sec[sk] = _as_str(sv)

        # Normalize color_system field aliases
        cs = vd.get("color_system")
        if isinstance(cs, dict):
            if "harmony" not in cs and "color_harmony" in cs:
                cs["harmony"] = cs.pop("color_harmony")
            if "contrast_character" not in cs and "contrast" in cs:
                cs["contrast_character"] = cs.pop("contrast")
            if "palette_notes" not in cs and "notes" in cs:
                cs["palette_notes"] = cs.pop("notes")
            for k in ("harmony", "temperature", "contrast_character", "palette_notes"):
                if k in cs and not isinstance(cs[k], str):
                    cs[k] = _as_str(cs[k])

        # Normalize list vs string fields in sub-sections
        mt = vd.get("medium_and_texture")
        if isinstance(mt, dict):
            if "brushwork_or_linework" not in mt and "brushwork" in mt:
                mt["brushwork_or_linework"] = mt.pop("brushwork")
            if "material_finishes" in mt:
                mt["material_finishes"] = _as_str_list(mt["material_finishes"])
            if "secondary_influences" in mt:
                mt["secondary_influences"] = _as_str_list(mt["secondary_influences"])

        atm = vd.get("atmosphere_and_semantics")
        if isinstance(atm, dict) and "mood_keywords" in atm:
            atm["mood_keywords"] = _as_str_list(atm["mood_keywords"])

        cons = vd.get("constraints")
        if isinstance(cons, dict):
            for lk in ("positive_invariants", "negative_avoid", "stripped_subjects"):
                if lk in cons:
                    cons[lk] = _as_str_list(cons[lk])

        # Strictly null out unselected visual_dna branches for partial packs
        if selected_dimensions is not None and set(selected_dimensions) != set(ALL_PILLARS):
            sel = set(selected_dimensions)
            if "color_value" not in sel:
                vd["color_system"] = None
            if "lighting_optics" not in sel:
                vd["lighting"] = None
            if "medium_shading" not in sel and "texture_substrate" not in sel:
                vd["medium_and_texture"] = None
            if "form_stylization" not in sel:
                vd["form_and_stylization"] = None
            if "line_edge" not in sel:
                vd["line_and_edge"] = None
            if "detail_economy" not in sel:
                vd["detail_economy"] = None
            if "composition_motifs" not in sel:
                vd["composition_and_geometry"] = None

    # Normalize design_hints polarity if VLM returned descriptive prose instead of literal
    if selected_dimensions is not None and "color_value" not in set(selected_dimensions):
        data["design_hints"] = None
    dh = data.get("design_hints")
    if isinstance(dh, dict):
        pol = dh.get("preferred_polarity")
        if isinstance(pol, str):
            p_low = pol.strip().lower()
            if p_low in ("dark", "light", "high-contrast"):
                dh["preferred_polarity"] = p_low
            elif "high" in p_low and "contrast" in p_low:
                dh["preferred_polarity"] = "high-contrast"
            elif "dark" in p_low:
                dh["preferred_polarity"] = "dark"
            elif "light" in p_low:
                dh["preferred_polarity"] = "light"
            else:
                dh["preferred_polarity"] = None
        if "suggested_fonts" in dh:
            dh["suggested_fonts"] = _as_str_list(dh["suggested_fonts"])

    # Normalize prompt_seeds string types and strip unselected seed keys on partial packs
    ps = data.get("prompt_seeds")
    if isinstance(ps, dict):
        for k, v in list(ps.items()):
            if v is not None and not isinstance(v, str):
                ps[k] = _as_str(v)
        if selected_dimensions is not None and set(selected_dimensions) != set(ALL_PILLARS):
            sel = set(selected_dimensions)
            if "medium_shading" not in sel:
                ps["core_style_en"] = None
                ps["core_style_zh"] = None
            if "line_edge" not in sel:
                ps["line_edge_en"] = None
                ps["line_edge_zh"] = None
            if "form_stylization" not in sel:
                ps["form_stylization_en"] = None
                ps["form_stylization_zh"] = None
            if "line_edge" not in sel and "form_stylization" not in sel:
                ps["form_line_en"] = None
                ps["form_line_zh"] = None
            if "color_value" not in sel:
                ps["color_value_en"] = None
                ps["color_value_zh"] = None
                ps["lighting_color_en"] = None
                ps["lighting_color_zh"] = None
            if "lighting_optics" not in sel:
                ps["lighting_optics_en"] = None
                ps["lighting_optics_zh"] = None
            if "texture_substrate" not in sel:
                ps["texture_medium_en"] = None
                ps["texture_medium_zh"] = None
            if "detail_economy" not in sel:
                ps["detail_shading_en"] = None
                ps["detail_shading_zh"] = None
            if "composition_motifs" not in sel:
                ps["composition_en"] = None
                ps["composition_zh"] = None

    return data


def build_schema_repair_prompt(
    bad_json: dict[str, Any],
    validation_error: Exception,
    selected_dimensions: Optional[Sequence[PillarKey]] = None,
) -> str:
    """Build a compact text-only self-repair prompt when a VLM returns mismatched JSON keys."""
    template = build_semantic_draft_template(selected_dimensions)
    return f"""Your previous JSON output did not match the required `SemanticDraft` schema.

Pydantic validation errors:
{validation_error}

Your previous JSON:
{json.dumps(bad_json, ensure_ascii=False, indent=2)}

Fix ALL missing or renamed fields by mapping your analysis into this EXACT JSON structure (preserve all your visual observations and stripped_subjects, do NOT invent new key names):
{template}

Return ONLY the corrected valid JSON object."""


def validate_or_repair_semantic_draft(
    raw: dict[str, Any],
    repair_fn: Optional[Callable[[str], dict[str, Any]]] = None,
    selected_dimensions: Optional[Sequence[PillarKey]] = None,
) -> SemanticDraft:
    """Validate raw VLM JSON into SemanticDraft, running 1 lightweight self-repair call if needed."""
    normalized = normalize_semantic_draft_dict(raw, selected_dimensions=selected_dimensions)
    try:
        return SemanticDraft.model_validate(normalized)
    except ValidationError as first_err:
        if repair_fn is None:
            raise
        repair_prompt = build_schema_repair_prompt(
            normalized, first_err, selected_dimensions=selected_dimensions
        )
        repaired_raw = repair_fn(repair_prompt)
        repaired_norm = normalize_semantic_draft_dict(
            repaired_raw, selected_dimensions=selected_dimensions
        )
        return SemanticDraft.model_validate(repaired_norm)


def build_refine_rubric(style: StyleIR, instruction: str) -> str:
    """Build prompt for natural-language refinement of an existing StyleIR."""
    current_draft = {
        "name": style.meta.name,
        "language": style.meta.language,
        "summary": style.meta.summary,
        "tags": style.meta.tags,
        "suitable_for": style.meta.suitable_for,
        "visual_dna": style.visual_dna.model_dump(mode="json"),
        "prompt_seeds": style.prompt_seeds.model_dump(mode="json"),
    }
    return f"""You are StylePack's Style Refinement Editor.
Modify the following existing `SemanticDraft` according to the user's refinement instruction while keeping all unmodified stylistic traits intact and strictly avoiding any subject leakage from `stripped_subjects`.

Current SemanticDraft:
{json.dumps(current_draft, ensure_ascii=False, indent=2)}

Refinement Instruction:
"{instruction}"

Return ONLY the updated complete `SemanticDraft` JSON object."""


class BaseVLMProvider(ABC):
    provider_name: str = "base"
    model_name: str = "unknown"

    @abstractmethod
    def extract_semantic_draft(
        self,
        image_paths: Sequence[str | Path],
        cv: CVTelemetry,
        intent_hints: Optional[str] = None,
        language: str = "zh-CN",
        selected_dimensions: Optional[Sequence[PillarKey]] = None,
    ) -> SemanticDraft:
        ...

    @abstractmethod
    def refine_semantic_draft(
        self,
        style: StyleIR,
        instruction: str,
    ) -> SemanticDraft:
        ...

    @abstractmethod
    def judge_roundtrip(
        self,
        reference_images: Sequence[str | Path],
        test_image: str | Path,
        judge_prompt: str,
    ) -> dict[str, Any]:
        ...


class BaseImageGenProvider(ABC):
    provider_name: str = "base"
    model_name: str = "unknown"

    @abstractmethod
    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        aspect_ratio: Optional[str] = None,
    ) -> Path:
        ...


def resolve_vlm_provider_from_env(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> BaseVLMProvider:
    """Resolve a BYOK VLM provider from explicit arguments or environment variables."""
    from stylepack.providers.gemini import GeminiVLMProvider
    from stylepack.providers.openai_compat import OpenAICompatVLMProvider

    chosen = (provider or os.environ.get("STYLEPACK_PROVIDER") or "").strip().lower()

    if not chosen:
        if api_key and base_url:
            chosen = "openai"
        elif os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            chosen = "gemini"
        elif os.environ.get("OPENAI_API_KEY") or os.environ.get("STYLEPACK_OPENAI_BASE_URL"):
            chosen = "openai"
        else:
            raise ValueError(
                "No BYOK VLM provider configured. Set GEMINI_API_KEY (or GOOGLE_API_KEY) for Gemini, "
                "or OPENAI_API_KEY / STYLEPACK_OPENAI_BASE_URL for OpenAI-compatible APIs — "
                "or use Host-Agent Collaborative Mode (stylepack cv + stylepack build / MCP)."
            )

    if chosen in ("gemini", "google"):
        return GeminiVLMProvider(
            api_key=api_key,
            model=model or os.environ.get("STYLEPACK_GEMINI_MODEL") or "gemini-2.5-flash",
        )
    if chosen in ("openai", "openai-compat", "openrouter", "ollama"):
        return OpenAICompatVLMProvider(
            api_key=api_key,
            base_url=base_url,
            model=model or os.environ.get("STYLEPACK_OPENAI_MODEL") or "gpt-4o-mini",
        )
    raise ValueError(f"Unsupported VLM provider: {chosen!r} (expected 'gemini' or 'openai')")


def resolve_image_provider_from_env(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Optional[BaseImageGenProvider]:
    """Resolve an optional BYOK Image-Gen provider for automated Round-Trip verification."""
    from stylepack.providers.gemini import GeminiImageGenProvider
    from stylepack.providers.openai_compat import OpenAICompatImageGenProvider

    chosen = (provider or os.environ.get("STYLEPACK_IMAGE_PROVIDER") or "").strip().lower()
    if not chosen:
        return None
    if chosen in ("gemini", "google"):
        return GeminiImageGenProvider(
            api_key=api_key,
            model=model or os.environ.get("STYLEPACK_GEMINI_IMAGE_MODEL") or "gemini-3.1-flash-image",
        )
    if chosen in ("openai", "openai-compat"):
        return OpenAICompatImageGenProvider(
            api_key=api_key,
            base_url=base_url,
            model=model or os.environ.get("STYLEPACK_OPENAI_IMAGE_MODEL") or "gpt-image-1",
        )
    raise ValueError(f"Unsupported image provider: {chosen!r} (expected 'gemini' or 'openai')")
