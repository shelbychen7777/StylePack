"""Static 3-gate validator: Pydantic Schema, Subject Leakage Linter, and CV-Semantic Consistency."""

from .leakage import find_subject_leaks
from .validator import ValidationResult, validate_style_ir

__all__ = ["ValidationResult", "find_subject_leaks", "validate_style_ir"]
