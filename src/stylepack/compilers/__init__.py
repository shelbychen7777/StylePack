"""Multi-target compilers for image-generation dialects, WCAG design systems, and STYLE.md."""

from .design_brief import compile_design_brief
from .design_tokens import build_design_projection, compile_tokens_css, compile_tokens_json
from .dimensions import (
    DIMENSION_LABELS_ZH,
    derive_smart_negatives,
    extract_dimension_clauses,
    resolve_active_dimensions,
)
from .image_midjourney import compile_midjourney_prompt
from .image_natural import compile_natural_prompt, compile_natural_template_md
from .image_sdxl import compile_sdxl_prompt
from .markdown_brief import compile_style_md

__all__ = [
    "DIMENSION_LABELS_ZH",
    "build_design_projection",
    "compile_design_brief",
    "compile_midjourney_prompt",
    "compile_natural_prompt",
    "compile_natural_template_md",
    "compile_sdxl_prompt",
    "compile_style_md",
    "compile_tokens_css",
    "compile_tokens_json",
    "derive_smart_negatives",
    "extract_dimension_clauses",
    "resolve_active_dimensions",
]
