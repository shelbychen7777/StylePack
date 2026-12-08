---
name: stylepack
description: Extract transferable visual styles from 1..N reference images into reusable Style Packs (structured Style IR, WCAG-calibrated UI/PPT Design Tokens, and multi-model image generation prompts) and apply saved styles across image generation, web UI, PPT, and poster tasks.
---

# StylePack Agent Skill

Use this skill whenever the user wants to:
- Extract the aesthetic/visual style from one or more reference images (while stripping out concrete subjects/content).
- Save, browse, search, refine, or verify reusable visual style libraries.
- Reuse a saved Style Pack to generate new images (Gemini Image / Flux / Midjourney / SDXL) OR design web UIs, slide decks (PPT), and posters with consistent colors, lighting, texture, and WCAG-safe contrast.

---

## Mode 1: Host-Agent Collaborative Extraction (Zero Extra API Key Required)

When extracting a style inside a multimodal AI Agent (Antigravity, Claude Code, etc.), prefer the **3-stage collaborative flow** so no external VLM API key is needed and CV hex colors remain 100% mathematically accurate:

### Step 1 — Run Deterministic CV Telemetry (with Optional Pre-Extraction 8-Pillar Selection)
- **Via MCP**: Call `cv_analyze_images(image_paths=[...], selected_dimensions=[...], preset="full"|"line_only"|"line_and_form"|"composition_only"|"color_and_light"|"texture_medium", intent_hints="...", language="zh-CN")`.
- **Via CLI**: Run `stylepack cv <img1> [img2...] --preset line_only --rubric -o cv_bundle.json` (or `--dims line_edge,composition_motifs`).
- When `color_value` is excluded, original palette HEX codes are masked automatically (`color_masked=True`) and BYOK mode feeds grayscale images to prevent any color contamination!

This gives you exact OKLCH/HEX palette clusters, area ratios, median luminance, contrast span, saturation profile, edge density, surface grain, and (for multi-image inputs) cross-image consensus colors.

### Step 2 — Perform 2-Step Content-Style Disentanglement (8-Pillar v1.1 Model)
Inspect the original image(s) with your vision capability **alongside** `cv_telemetry` (including `craft_metrics`: `flat_region_ratio`, `dark_outline_ratio`, `detail_concentration`, `margin_openness`, `shadow_tint`, `highlight_tint`), and construct a `SemanticDraft` JSON object:
1. **Explicitly isolate source content first**: List every concrete object, person, animal, place, or embedded text from the source image(s) inside `visual_dna.constraints.stripped_subjects`.
2. **Describe ONLY transferable style across all 8 pillars**:
   - Medium & Shading Paradigm (`medium_and_texture.primary_medium`, `shading_paradigm`)
   - Line & Edge Grammar (`line_and_edge`)
   - Form Stylization & Proportions (`form_and_stylization`)
   - Color System & Shadow/Highlight Tint (`color_system`)
   - Lighting & Optics (`lighting`)
   - Surface Texture & Substrate (`medium_and_texture`)
   - Detail Economy & Negative Space (`detail_economy`)
   - Composition & Graphic Motifs (`composition_and_geometry`, `typography_and_graphic_cues`)
   **NEVER mention any noun from `stripped_subjects`** inside `prompt_seeds.*` (including `form_line_en`, `detail_shading_en`) or `positive_invariants`.
3. **Language convention**:
   - Write `name`, `summary`, `palette_notes`, and `mood_keywords` in the user's language (`zh-CN` by default).
   - Provide bilingual `tags` (user language + English search tags).
   - Write `prompt_seeds.*_en` (`core_style_en`, `form_line_en`, `lighting_color_en`, `texture_medium_en`, `detail_shading_en`, `composition_en`, `negative_en`) in crisp, idiomatic **English**. Optionally include `prompt_seeds.*_zh`.
   - Set `typography_and_graphic_cues` to `null` for pure photographs/paintings unless graphic/editorial cues exist.

### Step 3 — Validate, WCAG-Calibrate, Compile, and Save
- **Via MCP**: Call `save_style_pack(semantic_draft=..., cv_telemetry=..., scope="global"|"local", keep_refs=false)`.
- **Via CLI**: Save your draft JSON to `draft.json` and run `stylepack build draft.json --cv cv_bundle.json --scope global`.

The engine automatically executes:
- Gate 1: Pydantic v2 Schema validation
- Gate 2: Subject Leakage Linter (blocks if stripped subjects bleed into prompt seeds)
- Gate 3: CV-Semantic Consistency check
- OKLCH WCAG 2.1 contrast calibration (`tokens.json`, `tokens.css`, `design-brief.md`)
- Multi-dialect compilation (`natural`, `midjourney`, `sdxl`), `STYLE.md`, and copyright-free `swatch.png`.

> If Gate 2 reports a subject leakage error, remove the offending noun from the flagged `prompt_seeds` / `positive_invariants` field and call `save_style_pack` again.

---

## Mode 2: Autonomous BYOK Extraction (CLI / Automated Batch)

If `GEMINI_API_KEY` or `OPENAI_API_KEY` (or local Ollama `STYLEPACK_OPENAI_BASE_URL`) is configured:
- **Via MCP**: Call `extract_style(image_paths=[...], name="...", intent_hints="...")`.
- **Via CLI**: Run `stylepack extract <img1> [img2...] --name "..." --intent "..."`.

---

## Reusing Saved Styles Across Downstream Tasks

### 1. Discover a Style
- **Via MCP**: `search_styles(query="...", suitable_for="image_gen"|"web_ui"|"ppt"|"poster", polarity="dark"|"light")` or read resource `stylepack://index`.
- **Via CLI**: `stylepack list` or `stylepack search "胶片 暗调"`.

### 2. Reuse for Image Generation (Selective Modules + Complementary Overlay Stacking + Custom Direction)
- **Via MCP**: Call `apply_style(style_id="...", subject="...", target="natural"|"midjourney"|"sdxl", intensity="subtle"|"balanced"|"strong", lang="en"|"zh", overlay_style_ids=["color-pack-id"], custom_direction="Morandi muted teal palette, soft morning light", include_dimensions=[...], exclude_dimensions=[...])`.
- **Via CLI**: `stylepack apply <line-pack-id> --subject "..." --overlay <color-pack-id> --custom "soft morning cyan palette"`.
- Pass the compiled prompt directly to your image generation tool (`image-generator`, Imagen, Flux, Midjourney, or ComfyUI).

### 3. Reuse for Web UI, PPT, or Poster Design
- **Via MCP**: Call `apply_style(style_id="...", subject="<your UI/PPT task>", target="design")`, or read `stylepack://styles/{id}/tokens.css` and `stylepack://styles/{id}/design-brief.md`.
- Always anchor canvas, text, and button colors to the WCAG-calibrated `--sp-*` semantic tokens so readability passes WCAG AA/AAA while preserving the reference image's exact hue mood and texture cues.

### 4. Refine or Fork a Style Variant
- Parametric tweak (zero API key): `refine_style(style_id="...", overrides={"polarity": "light", "visual_dna.medium_and_texture.surface_grain": "clean zero grain"}, as_variant="my-style-light")`.
- Natural-language tweak (BYOK VLM): `stylepack refine <style-id> --instruction "降低饱和度，去掉胶片颗粒" --as-variant <new-id>`.

### 5. Optional Closed-Loop Round-Trip Verification
1. Call `verify_style(style_id="...")` to get an orthogonal `neutral_subject`, `test_prompt`, and `judge_rubric`.
2. Generate the test image using your image generation tool with `test_prompt`.
3. Inspect the generated test image against the style invariants and call `verify_style(style_id="...", test_image_path="<path>", vlm_scores={...})` to compute CV OKLAB palette distance + perceptual scores and save `verify/report.json`.
