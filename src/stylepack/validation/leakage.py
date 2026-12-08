"""Subject leakage linter ensuring stripped source subjects do not bleed into transferable style prompts."""

from __future__ import annotations

import re
from dataclasses import dataclass

from stylepack.schema.ir import StyleIR

# Generic visual/style/color/modifier words that should not cause false-positive subject leak blocks
GENERIC_STYLE_WORDS = {
    "style",
    "color",
    "colors",
    "colour",
    "light",
    "lighting",
    "shadow",
    "shadows",
    "texture",
    "grain",
    "film",
    "background",
    "foreground",
    "surface",
    "glow",
    "tone",
    "tones",
    "contrast",
    "mood",
    "scene",
    "image",
    "photo",
    "art",
    "paint",
    "painting",
    "line",
    "lines",
    "shape",
    "shapes",
    "dark",
    "bright",
    "warm",
    "cool",
    "soft",
    "hard",
    "high",
    "low",
    "blue",
    "red",
    "green",
    "yellow",
    "orange",
    "amber",
    "purple",
    "violet",
    "pink",
    "brown",
    "olive",
    "ochre",
    "umber",
    "gold",
    "golden",
    "silver",
    "cream",
    "ivory",
    "beige",
    "khaki",
    "teal",
    "indigo",
    "navy",
    "crimson",
    "vermilion",
    "cyan",
    "magenta",
    "black",
    "white",
    "gray",
    "grey",
    "neon",
    "pastel",
    "muted",
    "vivid",
    "matte",
    "glossy",
    "wet",
    "dry",
    "hand",
    "ink",
    "inked",
    "paper",
    "parchment",
    "canvas",
    "drawn",
    "anime",
    "manga",
    "vintage",
    "classic",
    "modern",
    "traditional",
    "japanese",
    "chinese",
    "blond",
    "blonde",
    "spiky",
    "the",
    "and",
    "with",
    "from",
    "into",
    "onto",
    "over",
    "under",
    "near",
    "风格",
    "色彩",
    "光影",
    "质感",
    "背景",
    "画面",
    "构图",
}

ASCII_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
SINGLE_CJK_RE = re.compile(r"^[\u4e00-\u9fff]$")


@dataclass(frozen=True)
class LeakMatch:
    field_path: str
    stripped_subject: str
    matched_term: str
    severity: str  # "error" or "warning"


def _normalize_en_token(tok: str) -> set[str]:
    low = tok.lower()
    forms = {low}
    if len(low) > 3 and low.endswith("ies"):
        forms.add(low[:-3] + "y")
    if len(low) > 3 and low.endswith("es"):
        forms.add(low[:-2])
    if len(low) > 2 and low.endswith("s") and not low.endswith("ss"):
        forms.add(low[:-1])
    return forms


def _extract_subject_terms(subject: str) -> tuple[list[str], list[str]]:
    """Return (phrase_terms, significant_single_tokens) extracted from a stripped_subject entry.

    For multi-word English noun phrases (e.g. 'orange jumpsuit', 'hand seal'), matches the
    full phrase plus the head noun (trailing non-generic word) rather than leading color/craft
    modifiers so legitimate style terms like 'burnt-orange' or 'hand-inked' do not false-positive.
    """
    cleaned = subject.strip().lower()
    if not cleaned or cleaned in GENERIC_STYLE_WORDS:
        return [], []

    phrases: list[str] = []
    if len(cleaned) >= 2 or SINGLE_CJK_RE.match(subject.strip()):
        phrases.append(cleaned)

    tokens: list[str] = []
    ascii_words = ASCII_WORD_RE.findall(cleaned)
    if len(ascii_words) == 1:
        w = ascii_words[0]
        if len(w) >= 3 and w not in GENERIC_STYLE_WORDS:
            tokens.append(w)
    elif len(ascii_words) > 1:
        # Head noun of English noun phrase is the rightmost significant word
        head = ascii_words[-1]
        if len(head) >= 3 and head not in GENERIC_STYLE_WORDS:
            tokens.append(head)

    for cjk in CJK_RE.findall(subject):
        if cjk not in GENERIC_STYLE_WORDS:
            tokens.append(cjk)

    return phrases, tokens


def _scan_text(text: str, stripped_subjects: list[str], field_path: str, severity: str) -> list[LeakMatch]:
    if not text or not stripped_subjects:
        return []

    low_text = text.lower()
    text_tokens: set[str] = set()
    for w in ASCII_WORD_RE.findall(low_text):
        text_tokens.update(_normalize_en_token(w))

    matches: list[LeakMatch] = []
    seen: set[tuple[str, str]] = set()

    for subject in stripped_subjects:
        phrases, tokens = _extract_subject_terms(subject)
        matched_term = None

        # Exact phrase match first (with word boundaries for ASCII)
        for ph in phrases:
            if ASCII_WORD_RE.fullmatch(ph.replace(" ", "").replace("-", "")):
                pattern = r"\b" + re.escape(ph) + r"\b"
                if re.search(pattern, low_text):
                    matched_term = ph
                    break
            else:
                if ph in low_text:
                    matched_term = ph
                    break

        # Fallback: individual non-generic subject nouns (e.g., "cat" from "cyberpunk cat")
        if matched_term is None:
            for tok in tokens:
                if CJK_RE.fullmatch(tok):
                    if tok in text:
                        matched_term = tok
                        break
                else:
                    if _normalize_en_token(tok) & text_tokens:
                        matched_term = tok
                        break

        if matched_term is not None:
            key = (field_path, matched_term)
            if key not in seen:
                seen.add(key)
                matches.append(
                    LeakMatch(
                        field_path=field_path,
                        stripped_subject=subject,
                        matched_term=matched_term,
                        severity=severity,
                    )
                )
    return matches


def find_subject_leaks(style: StyleIR) -> list[LeakMatch]:
    """Scan style descriptors and prompt seeds for leaked concrete subjects."""
    stripped = style.visual_dna.constraints.stripped_subjects
    if not stripped:
        return []

    leaks: list[LeakMatch] = []

    # High-impact fields: leaking subjects into prompt seeds or positive invariants directly corrupts generation
    critical_fields: list[tuple[str, str]] = []
    for seed_name in (
        "core_style_en",
        "line_edge_en",
        "form_stylization_en",
        "form_line_en",
        "color_value_en",
        "lighting_optics_en",
        "lighting_color_en",
        "texture_medium_en",
        "detail_shading_en",
        "composition_en",
        "core_style_zh",
        "line_edge_zh",
        "form_stylization_zh",
        "form_line_zh",
        "color_value_zh",
        "lighting_optics_zh",
        "lighting_color_zh",
        "texture_medium_zh",
        "detail_shading_zh",
        "composition_zh",
    ):
        val = getattr(style.prompt_seeds, seed_name, None)
        if val:
            critical_fields.append((f"prompt_seeds.{seed_name}", val))

    for idx, inv in enumerate(style.visual_dna.constraints.positive_invariants):
        critical_fields.append((f"visual_dna.constraints.positive_invariants[{idx}]", inv))

    for fpath, text in critical_fields:
        leaks.extend(_scan_text(text, stripped, fpath, severity="error"))

    # Descriptive visual_dna fields: warn if subject nouns linger
    advisory_fields: list[tuple[str, str]] = []
    if style.visual_dna.lighting:
        advisory_fields.extend(
            [
                ("visual_dna.lighting.source_type", style.visual_dna.lighting.source_type),
                ("visual_dna.lighting.direction", style.visual_dna.lighting.direction),
                ("visual_dna.lighting.atmosphere", style.visual_dna.lighting.atmosphere),
            ]
        )
    if style.visual_dna.medium_and_texture:
        advisory_fields.append(
            ("visual_dna.medium_and_texture.primary_medium", style.visual_dna.medium_and_texture.primary_medium)
        )
        if style.visual_dna.medium_and_texture.shading_paradigm:
            advisory_fields.append(
                ("visual_dna.medium_and_texture.shading_paradigm", style.visual_dna.medium_and_texture.shading_paradigm)
            )
    if style.visual_dna.composition_and_geometry:
        advisory_fields.extend(
            [
                ("visual_dna.composition_and_geometry.framing_tendency", style.visual_dna.composition_and_geometry.framing_tendency),
                ("visual_dna.composition_and_geometry.visual_rhythm", style.visual_dna.composition_and_geometry.visual_rhythm),
            ]
        )
    if style.visual_dna.form_and_stylization:
        advisory_fields.extend(
            [
                ("visual_dna.form_and_stylization.abstraction_level", style.visual_dna.form_and_stylization.abstraction_level),
                ("visual_dna.form_and_stylization.proportion_character", style.visual_dna.form_and_stylization.proportion_character),
            ]
        )
    if style.visual_dna.line_and_edge:
        advisory_fields.extend(
            [
                ("visual_dna.line_and_edge.outline_presence", style.visual_dna.line_and_edge.outline_presence),
                ("visual_dna.line_and_edge.edge_treatment", style.visual_dna.line_and_edge.edge_treatment),
            ]
        )
    if style.visual_dna.detail_economy:
        advisory_fields.append(
            ("visual_dna.detail_economy.density_distribution", style.visual_dna.detail_economy.density_distribution)
        )
    for fpath, text in advisory_fields:
        leaks.extend(_scan_text(text, stripped, fpath, severity="warning"))

    return leaks
