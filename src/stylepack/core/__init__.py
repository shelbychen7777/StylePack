"""Core orchestration pipeline and opt-in Round-Trip verifier."""

from .pipeline import StylePackPipeline
from .verifier import (
    NEUTRAL_TEST_SUBJECTS,
    build_roundtrip_judge_prompt,
    compute_cv_craft_deltas,
    compute_cv_palette_fidelity,
    select_neutral_subject,
)

__all__ = [
    "NEUTRAL_TEST_SUBJECTS",
    "StylePackPipeline",
    "build_roundtrip_judge_prompt",
    "compute_cv_craft_deltas",
    "compute_cv_palette_fidelity",
    "select_neutral_subject",
]
