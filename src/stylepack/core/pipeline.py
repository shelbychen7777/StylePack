"""End-to-end StylePack pipeline orchestrating CV, dual-mode VLM, validation, compilation, refine, and verify."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any, Literal, Optional, Sequence

from stylepack.compilers.design_brief import compile_design_brief
from stylepack.compilers.design_tokens import (
    build_design_projection,
    compile_tokens_css,
    compile_tokens_json,
)
from stylepack.compilers.dimensions import resolve_active_dimensions
from stylepack.compilers.image_midjourney import compile_midjourney_prompt
from stylepack.compilers.image_natural import compile_natural_prompt
from stylepack.compilers.image_sdxl import compile_sdxl_prompt
from stylepack.core.verifier import (
    active_verify_criteria,
    build_roundtrip_judge_prompt,
    compute_cv_craft_deltas,
    compute_cv_palette_fidelity,
    finalize_roundtrip_report,
    save_verify_report,
    select_neutral_subject,
)
from stylepack.cv.analyzer import analyze_images
from stylepack.providers.base import (
    BaseImageGenProvider,
    BaseVLMProvider,
    build_extraction_rubric,
    normalize_semantic_draft_dict,
)
from stylepack.registry.store import ScopeChoice, SearchScope, StyleRegistry
from stylepack.schema.export_json_schema import get_semantic_draft_json_schema
from stylepack.schema.ir import (
    ALL_PILLARS,
    CVTelemetry,
    DesignHints,
    ExtractionProvenance,
    IntensityLevel,
    PillarKey,
    RoundTripVerification,
    SemanticDraft,
    StyleIR,
    StyleMeta,
    ThemePolarity,
    VerificationRecord,
    resolve_selected_pillars,
    slugify_style_id,
    utc_now,
)
from stylepack.validation.validator import ValidationResult, validate_style_ir


def _set_nested_field(data: dict[str, Any], dotted_key: str, raw_value: str) -> None:
    """Apply a dotted path override such as 'visual_dna.lighting.atmosphere=misty' or 'meta.tags+=noir'."""
    append_mode = dotted_key.endswith("+")
    key_path = dotted_key[:-1] if append_mode else dotted_key
    parts = [p for p in key_path.split(".") if p]
    if not parts:
        raise ValueError(f"Invalid override key: {dotted_key!r}")

    # Parse simple JSON literals (booleans, numbers, lists, null) gracefully, else keep string
    parsed_val: Any
    stripped = raw_value.strip()
    if stripped.startswith(("[", "{")) or stripped in ("true", "false", "null"):
        try:
            parsed_val = json.loads(stripped)
        except json.JSONDecodeError:
            parsed_val = raw_value
    else:
        parsed_val = raw_value

    cursor: Any = data
    for segment in parts[:-1]:
        if not isinstance(cursor, dict):
            raise ValueError(f"Cannot traverse non-object at '{segment}' in '{key_path}'")
        if segment not in cursor or cursor[segment] is None:
            cursor[segment] = {}
        cursor = cursor[segment]

    leaf = parts[-1]
    if append_mode:
        existing = cursor.get(leaf)
        if not isinstance(existing, list):
            existing = [] if existing is None else [existing]
        if isinstance(parsed_val, list):
            existing.extend(parsed_val)
        else:
            existing.append(parsed_val)
        cursor[leaf] = existing
    else:
        cursor[leaf] = parsed_val


class StylePackPipeline:
    """High-level facade shared by CLI, MCP Server, and Python SDK callers."""

    def __init__(self, registry: Optional[StyleRegistry] = None) -> None:
        self.registry = registry or StyleRegistry()

    def prepare_host_extraction(
        self,
        image_paths: Sequence[str | Path],
        intent_hints: Optional[str] = None,
        language: str = "zh-CN",
        selected_dimensions: Optional[Sequence[str]] = None,
        preset: Optional[str] = None,
    ) -> dict[str, Any]:
        """Stage 1 for Host-Agent Collaborative Mode (supports pre-extraction 8-pillar selection)."""
        pillars = resolve_selected_pillars(selected_dimensions, preset=preset)
        include_color = "color_value" in pillars
        cv = analyze_images(image_paths, include_color=include_color)
        rubric = build_extraction_rubric(
            cv=cv,
            intent_hints=intent_hints,
            language=language,
            selected_dimensions=pillars,
        )
        return {
            "selected_dimensions": pillars,
            "color_masked": not include_color,
            "cv_telemetry": cv.model_dump(mode="json"),
            "extraction_rubric": rubric,
            "semantic_draft_schema": get_semantic_draft_json_schema(),
            "next_step": (
                "Inspect the original reference image(s) alongside cv_telemetry (ignoring color if color_masked=True), "
                "construct a valid SemanticDraft JSON for ONLY selected_dimensions, "
                "then pass semantic_draft, cv_telemetry, and selected_dimensions to save_style_pack."
            ),
        }

    def build_from_draft(
        self,
        draft: SemanticDraft | dict[str, Any],
        cv_telemetry: CVTelemetry | dict[str, Any],
        *,
        style_id: Optional[str] = None,
        name: Optional[str] = None,
        mode: Literal["host_agent", "byok", "manual", "refined"] = "host_agent",
        provider_name: Optional[str] = None,
        model_name: Optional[str] = None,
        intent_hints: Optional[str] = None,
        selected_dimensions: Optional[Sequence[str]] = None,
        preset: Optional[str] = None,
        scope: ScopeChoice = "global",
        keep_refs: bool = False,
        ref_image_paths: Optional[Sequence[str | Path]] = None,
        strict_leakage: bool = True,
        polarity_override: Optional[ThemePolarity] = None,
    ) -> tuple[StyleIR, Path, ValidationResult]:
        """Stage 3: Merge SemanticDraft + CVTelemetry -> optional WCAG DesignProjection -> Validate -> Save."""
        cv_obj = (
            cv_telemetry
            if isinstance(cv_telemetry, CVTelemetry)
            else CVTelemetry.model_validate(cv_telemetry)
        )
        if selected_dimensions is not None or preset is not None:
            pillars = resolve_selected_pillars(selected_dimensions, preset=preset)
        elif cv_obj.color_masked:
            pillars = [p for p in ALL_PILLARS if p != "color_value"]
        else:
            pillars = list(ALL_PILLARS)

        draft_obj = (
            draft
            if isinstance(draft, SemanticDraft)
            else SemanticDraft.model_validate(
                normalize_semantic_draft_dict(draft, selected_dimensions=pillars)
            )
        )

        resolved_name = (name or draft_obj.name).strip()
        raw_id = style_id or draft_obj.id or slugify_style_id(resolved_name)
        resolved_id = slugify_style_id(raw_id)

        include_color = "color_value" in pillars and bool(cv_obj.palette) and not cv_obj.color_masked
        design_proj = (
            build_design_projection(
                cv=cv_obj,
                visual_dna=draft_obj.visual_dna,
                hints=draft_obj.design_hints,
                polarity_override=polarity_override,
            )
            if include_color
            else None
        )

        now = utc_now()
        meta = StyleMeta(
            id=resolved_id,
            name=resolved_name,
            version=1,
            parent_id=None,
            extracted_dimensions=pillars,
            language=draft_obj.language,
            summary=draft_obj.summary,
            tags=list(dict.fromkeys(draft_obj.tags)),
            suitable_for=list(draft_obj.suitable_for),
            sources=copy.deepcopy(cv_obj.sources),
            extraction=ExtractionProvenance(
                mode=mode,
                provider=provider_name,
                model=model_name,
                intent_hints=intent_hints,
            ),
            verification=VerificationRecord(),
            created_at=now,
            updated_at=now,
        )

        style = StyleIR(
            meta=meta,
            cv_telemetry=cv_obj,
            visual_dna=draft_obj.visual_dna,
            prompt_seeds=draft_obj.prompt_seeds,
            design_projection=design_proj,
        )

        val = validate_style_ir(style, strict_leakage=strict_leakage)
        style.meta.verification.static_passed = val.passed
        style.meta.verification.static_errors = list(val.errors)
        style.meta.verification.static_warnings = list(val.warnings)

        if not val.passed:
            raise ValueError(
                "Static validation failed (fix errors before saving): " + "; ".join(val.errors)
            )

        pack_dir = self.registry.save_pack(
            style,
            scope=scope,
            ref_images=ref_image_paths,
            keep_refs=keep_refs,
        )
        return style, pack_dir, val

    def extract_autonomous(
        self,
        image_paths: Sequence[str | Path],
        provider: BaseVLMProvider,
        *,
        style_id: Optional[str] = None,
        name: Optional[str] = None,
        intent_hints: Optional[str] = None,
        language: str = "zh-CN",
        selected_dimensions: Optional[Sequence[str]] = None,
        preset: Optional[str] = None,
        scope: ScopeChoice = "global",
        keep_refs: bool = False,
        strict_leakage: bool = True,
    ) -> tuple[StyleIR, Path, ValidationResult]:
        """Autonomous BYOK extraction supporting pre-extraction 8-pillar focus & grayscale masking."""
        pillars = resolve_selected_pillars(selected_dimensions, preset=preset)
        include_color = "color_value" in pillars
        cv = analyze_images(image_paths, include_color=include_color)
        draft = provider.extract_semantic_draft(
            image_paths=image_paths,
            cv=cv,
            intent_hints=intent_hints,
            language=language,
            selected_dimensions=pillars,
        )
        return self.build_from_draft(
            draft=draft,
            cv_telemetry=cv,
            style_id=style_id,
            name=name,
            mode="byok",
            provider_name=provider.provider_name,
            model_name=provider.model_name,
            intent_hints=intent_hints,
            selected_dimensions=pillars,
            scope=scope,
            keep_refs=keep_refs,
            ref_image_paths=image_paths if keep_refs else None,
            strict_leakage=strict_leakage,
        )

    def apply(
        self,
        style_id: str,
        subject: str,
        *,
        target: Literal["natural", "midjourney", "sdxl", "design", "all"] = "natural",
        intensity: IntensityLevel = "balanced",
        lang: Literal["en", "zh"] = "en",
        aspect_ratio: Optional[str] = None,
        include_dimensions: Optional[Sequence[str]] = None,
        exclude_dimensions: Optional[Sequence[str]] = None,
        overlay_style_ids: Optional[Sequence[str]] = None,
        custom_direction: Optional[str] = None,
        scope: SearchScope = "all",
    ) -> dict[str, Any]:
        """Dynamically apply a saved Style Pack (with optional complementary overlay packs & custom direction)."""
        style, pack_dir, found_scope = self.registry.load_style(style_id, scope=scope)
        overlays: list[StyleIR] = []
        for ov_id in overlay_style_ids or []:
            ov_clean = ov_id.strip()
            if ov_clean and ov_clean != style.meta.id:
                ov_style, _, _ = self.registry.load_style(ov_clean, scope=scope)
                overlays.append(ov_style)

        active_dims = resolve_active_dimensions(include_dimensions, exclude_dimensions)
        result: dict[str, Any] = {
            "style_id": style.meta.id,
            "name": style.meta.name,
            "pack_kind": style.meta.pack_kind,
            "extracted_dimensions": list(style.meta.extracted_dimensions),
            "overlay_style_ids": [ov.meta.id for ov in overlays],
            "custom_direction": custom_direction,
            "scope": found_scope,
            "pack_dir": str(pack_dir),
            "target": target,
            "intensity": intensity,
            "lang": lang,
            "active_dimensions": list(active_dims),
        }

        if target == "natural":
            result["prompt"] = compile_natural_prompt(
                style,
                subject=subject,
                intensity=intensity,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
        elif target == "midjourney":
            result["prompt"] = compile_midjourney_prompt(
                style,
                subject=subject,
                intensity=intensity,
                aspect_ratio=aspect_ratio,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
        elif target == "sdxl":
            result["sdxl"] = compile_sdxl_prompt(
                style,
                subject=subject,
                intensity=intensity,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
        elif target == "design":
            # If primary pack is colorless but an overlay pack has color/design tokens, use the overlay!
            design_src = style
            if design_src.design_projection is None:
                for ov in overlays:
                    if ov.design_projection is not None:
                        design_src = ov
                        break
            result["design_task"] = subject
            result["tokens_css"] = compile_tokens_css(design_src)
            result["tokens_json"] = compile_tokens_json(design_src)
            result["design_brief"] = compile_design_brief(design_src)
        elif target == "all":
            result["natural"] = compile_natural_prompt(
                style,
                subject=subject,
                intensity=intensity,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
            result["midjourney"] = compile_midjourney_prompt(
                style,
                subject=subject,
                intensity=intensity,
                aspect_ratio=aspect_ratio,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
            result["sdxl"] = compile_sdxl_prompt(
                style,
                subject=subject,
                intensity=intensity,
                lang=lang,
                include_dimensions=include_dimensions,
                exclude_dimensions=exclude_dimensions,
                overlay_styles=overlays,
                custom_direction=custom_direction,
            )
            result["tokens_css"] = compile_tokens_css(style)
            result["design_brief"] = compile_design_brief(style)
        else:
            raise ValueError(f"Unsupported target: {target!r}")

        return result

    def refine(
        self,
        style_id: str,
        *,
        overrides: Optional[dict[str, str]] = None,
        instruction: Optional[str] = None,
        provider: Optional[BaseVLMProvider] = None,
        polarity: Optional[ThemePolarity] = None,
        accent_hex: Optional[str] = None,
        as_variant: Optional[str] = None,
        scope: SearchScope = "all",
        target_scope: Optional[ScopeChoice] = None,
        strict_leakage: bool = True,
    ) -> tuple[StyleIR, Path, ValidationResult]:
        """Refine an existing style via parametric overrides and/or natural-language VLM instruction."""
        style, _, found_scope = self.registry.load_style(style_id, scope=scope)
        save_scope: ScopeChoice = target_scope or found_scope

        raw = style.model_dump(mode="python")

        # 1. Optional VLM natural-language refinement
        if instruction:
            if provider is None:
                raise ValueError(
                    "Natural-language refine requires a configured BYOK VLM provider, "
                    "or use parametric overrides (--set key=value / --polarity)."
                )
            refined_draft = provider.refine_semantic_draft(style=style, instruction=instruction)
            raw["meta"]["name"] = refined_draft.name
            raw["meta"]["summary"] = refined_draft.summary
            raw["meta"]["tags"] = list(dict.fromkeys(refined_draft.tags))
            raw["meta"]["suitable_for"] = list(refined_draft.suitable_for)
            raw["visual_dna"] = refined_draft.visual_dna.model_dump(mode="python")
            raw["prompt_seeds"] = refined_draft.prompt_seeds.model_dump(mode="python")
            hints = refined_draft.design_hints
        else:
            hints = None

        # 2. Parametric dotted-path overrides (supports shorthand like name=..., polarity=...)
        if overrides:
            for k, v in overrides.items():
                if k in ("polarity", "theme_polarity"):
                    polarity = v.strip()  # type: ignore[assignment]
                elif k in ("accent", "accent_hex"):
                    accent_hex = v.strip()
                elif k in ("name", "summary", "language"):
                    _set_nested_field(raw, f"meta.{k}", v)
                elif k in ("tags", "tags+"):
                    _set_nested_field(raw, f"meta.{k}", v)
                else:
                    _set_nested_field(raw, k, v)

        updated = StyleIR.model_validate(raw)

        # Recompute WCAG-calibrated DesignProjection only when this pack includes color_value
        if (
            "color_value" in updated.meta.extracted_dimensions
            and updated.cv_telemetry.palette
            and not updated.cv_telemetry.color_masked
        ):
            cur_pol = updated.design_projection.theme_polarity if updated.design_projection else None
            effective_polarity = polarity or (
                hints.preferred_polarity if hints and hints.preferred_polarity else cur_pol
            )
            updated.design_projection = build_design_projection(
                cv=updated.cv_telemetry,
                visual_dna=updated.visual_dna,
                hints=hints,
                polarity_override=effective_polarity,
                accent_hex_override=accent_hex,
            )
        else:
            updated.design_projection = None

        # Update versioning or fork lineage
        now = utc_now()
        if as_variant:
            updated.meta.parent_id = style.meta.id
            updated.meta.id = slugify_style_id(as_variant)
            updated.meta.version = 1
            updated.meta.created_at = now
        else:
            updated.meta.version = style.meta.version + 1
        updated.meta.updated_at = now
        if instruction:
            updated.meta.extraction.mode = "refined"

        val = validate_style_ir(updated, strict_leakage=strict_leakage)
        updated.meta.verification.static_passed = val.passed
        updated.meta.verification.static_errors = list(val.errors)
        updated.meta.verification.static_warnings = list(val.warnings)

        if not val.passed:
            raise ValueError(
                "Refined style failed static validation: " + "; ".join(val.errors)
            )

        pack_dir = self.registry.save_pack(updated, scope=save_scope)
        return updated, pack_dir, val

    def verify(
        self,
        style_id: str,
        *,
        test_image_path: Optional[str | Path] = None,
        neutral_subject: Optional[str] = None,
        vlm_provider: Optional[BaseVLMProvider] = None,
        image_provider: Optional[BaseImageGenProvider] = None,
        vlm_scores: Optional[dict[str, Any]] = None,
        target: Literal["natural", "midjourney", "sdxl"] = "natural",
        threshold: float = 0.80,
        scope: SearchScope = "all",
    ) -> dict[str, Any]:
        """Run or scaffold opt-in Round-Trip Style Verification."""
        style, pack_dir, found_scope = self.registry.load_style(style_id, scope=scope)
        subject = neutral_subject or select_neutral_subject(style.visual_dna.constraints.stripped_subjects)

        if target == "midjourney":
            test_prompt = compile_midjourney_prompt(style, subject=subject, intensity="balanced", lang="en")
        elif target == "sdxl":
            test_prompt = compile_sdxl_prompt(style, subject=subject, intensity="balanced", lang="en")["positive"]
        else:
            test_prompt = compile_natural_prompt(style, subject=subject, intensity="balanced", lang="en")

        resolved_test_img: Optional[Path] = None
        if test_image_path is not None:
            resolved_test_img = Path(test_image_path).expanduser().resolve()
            if not resolved_test_img.is_file():
                raise FileNotFoundError(f"Test image not found: {resolved_test_img}")
        elif image_provider is not None:
            verify_dir = pack_dir / "verify"
            verify_dir.mkdir(parents=True, exist_ok=True)
            out_img = verify_dir / "roundtrip_test.png"
            resolved_test_img = image_provider.generate_image(prompt=test_prompt, output_path=out_img)

        # Collaborative scaffold mode when no test image exists yet
        if resolved_test_img is None:
            return {
                "status": "needs_test_image",
                "style_id": style.meta.id,
                "neutral_subject": subject,
                "test_prompt": test_prompt,
                "judge_rubric": build_roundtrip_judge_prompt(style, neutral_subject=subject),
                "next_step": (
                    "Generate a test image using test_prompt (via your image-generation tool or model), "
                    "then call verify_style again with test_image_path (and optional vlm_scores)."
                ),
            }

        # Copy test image inside verify/ for traceability
        verify_dir = pack_dir / "verify"
        verify_dir.mkdir(parents=True, exist_ok=True)
        stored_test_img = verify_dir / f"test{resolved_test_img.suffix.lower() or '.png'}"
        if resolved_test_img.resolve() != stored_test_img.resolve():
            shutil.copy2(resolved_test_img, stored_test_img)

        criteria = active_verify_criteria(style)
        has_color = "palette_fidelity" in criteria

        if has_color and style.cv_telemetry.palette and not style.cv_telemetry.color_masked:
            cv_score, delta_e, test_cv = compute_cv_palette_fidelity(style.cv_telemetry, stored_test_img)
        else:
            test_cv = analyze_images([stored_test_img], include_color=False)
            cv_score, delta_e = None, None
        craft_deltas = compute_cv_craft_deltas(style.cv_telemetry, test_cv)

        # Obtain perceptual scores from explicit Host-Agent scores, BYOK VLM judge, or CV-only fallback
        ref_paths: list[Path] = []
        refs_dir = pack_dir / "refs"
        if refs_dir.is_dir():
            ref_paths = sorted(
                p for p in refs_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            )

        if vlm_scores is not None:
            scores = {k: v for k, v in vlm_scores.items() if k in criteria or k in ("notes", "suggested_patches")}
            mode_used = "host_agent_judge+cv"
        elif vlm_provider is not None:
            judge_prompt = build_roundtrip_judge_prompt(
                style,
                neutral_subject=subject,
                cv_delta_e=delta_e,
                cv_palette_score=cv_score,
                craft_deltas=craft_deltas,
            )
            raw_scores = vlm_provider.judge_roundtrip(
                reference_images=ref_paths,
                test_image=stored_test_img,
                judge_prompt=judge_prompt,
            )
            scores = {k: v for k, v in raw_scores.items() if k in criteria or k in ("notes", "suggested_patches")}
            if has_color and cv_score is not None and "palette_fidelity" in scores and scores["palette_fidelity"] is not None:
                scores["palette_fidelity"] = round(
                    0.5 * float(scores["palette_fidelity"]) + 0.5 * cv_score, 4
                )
            mode_used = f"byok_judge({vlm_provider.provider_name})+cv"
        else:
            scores = {"subject_isolation": 1.0}
            if has_color and cv_score is not None:
                scores["palette_fidelity"] = cv_score
            if "lighting_atmosphere" in criteria:
                scores["lighting_atmosphere"] = cv_score if cv_score is not None else round(
                    max(0.0, 1.0 - abs(style.cv_telemetry.tone_profile.median_luminance - test_cv.tone_profile.median_luminance)),
                    4,
                )
            if "medium_texture" in criteria:
                grain_diff = abs(
                    style.cv_telemetry.texture_metrics.high_freq_grain - test_cv.texture_metrics.high_freq_grain
                )
                scores["medium_texture"] = round(max(0.0, min(1.0, 1.0 - grain_diff * 1.4)), 4)
            if "form_and_line_fidelity" in criteria and craft_deltas is not None:
                avg_craft_err = 0.5 * (craft_deltas["flat_region_diff"] + craft_deltas["dark_outline_diff"])
                scores["form_and_line_fidelity"] = round(max(0.0, min(1.0, 1.0 - avg_craft_err * 1.6)), 4)
            if "composition_detail_fidelity" in criteria and craft_deltas is not None:
                avg_comp_err = 0.5 * (
                    craft_deltas["detail_concentration_diff"] + craft_deltas["margin_openness_diff"]
                )
                scores["composition_detail_fidelity"] = round(max(0.0, min(1.0, 1.0 - avg_comp_err * 1.5)), 4)

            scores["notes"] = (
                f"Adaptive CV-only evaluation on extracted criteria {criteria} "
                "(pass a BYOK VLM provider or Host Agent vlm_scores for full perceptual judging)."
            )
            scores["suggested_patches"] = []
            mode_used = "cv_only_adaptive"

        report = finalize_roundtrip_report(
            neutral_subject=subject,
            scores=scores,
            test_image_path=stored_test_img.relative_to(pack_dir).as_posix(),
            delta_e_ok=delta_e,
            craft_deltas=craft_deltas,
            evaluated_dimensions=criteria,
            threshold=threshold,
        )
        report_path = save_verify_report(pack_dir, report)

        # Persist verification result back into style.json and index.json
        style.meta.verification.roundtrip = report
        style.meta.updated_at = utc_now()
        self.registry.save_pack(style, scope=found_scope)

        return {
            "status": "completed",
            "mode": mode_used,
            "style_id": style.meta.id,
            "report_path": str(report_path),
            "report": report.model_dump(mode="json"),
        }
