"""Portable .stylepack.zip archive export and import (excluding refs/ by default)."""

from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path
from typing import Literal

from stylepack.registry.store import ScopeChoice, StyleRegistry
from stylepack.schema.ir import StyleIR
from stylepack.validation.validator import validate_style_ir


def export_style_pack(
    pack_dir: str | Path,
    output_zip: str | Path,
    include_refs: bool = False,
) -> Path:
    """Export a Style Pack directory to a portable .stylepack.zip archive.

    Reference images in refs/ are stripped by default for copyright & size safety.
    """
    src_dir = Path(pack_dir).expanduser().resolve()
    if not (src_dir / "style.json").is_file():
        raise FileNotFoundError(f"Not a valid Style Pack directory (missing style.json): {src_dir}")

    out = Path(output_zip).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(src_dir.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(src_dir)
            parts = rel.parts
            if not include_refs and parts and parts[0] == "refs":
                continue

            if rel.as_posix() == "style.json" and not include_refs:
                # Strip ref_path metadata when exporting without refs
                raw = json.loads(item.read_text(encoding="utf-8"))
                style = StyleIR.model_validate(raw)
                for s in style.meta.sources:
                    s.ref_path = None
                for s in style.cv_telemetry.sources:
                    s.ref_path = None
                zf.writestr("style.json", style.model_dump_json(indent=2) + "\n")
            else:
                zf.write(item, arcname=rel.as_posix())

    return out


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = (dest_dir / member.filename).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise ValueError(f"Unsafe path in archive: {member.filename}")
        zf.extractall(dest_dir)


def import_style_pack(
    source: str | Path,
    registry: StyleRegistry,
    scope: ScopeChoice = "global",
    overwrite: bool = False,
    strict_leakage: bool = True,
) -> tuple[StyleIR, Path]:
    """Import a .stylepack.zip file or Style Pack directory into the registry with validation."""
    src = Path(source).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Import source does not exist: {src}")

    with tempfile.TemporaryDirectory(prefix="stylepack_import_") as tmp:
        if src.is_file():
            tmp_dir = Path(tmp)
            _safe_extract_zip(src, tmp_dir)
            # Support either flat zip (style.json at root) or single-subfolder zip
            if (tmp_dir / "style.json").is_file():
                extracted_root = tmp_dir
            else:
                subdirs = [d for d in tmp_dir.iterdir() if d.is_dir() and (d / "style.json").is_file()]
                if not subdirs:
                    raise ValueError(f"Archive does not contain style.json: {src}")
                extracted_root = subdirs[0]
        else:
            extracted_root = src

        style_file = extracted_root / "style.json"
        if not style_file.is_file():
            raise ValueError(f"Missing style.json in {extracted_root}")

        style = StyleIR.model_validate_json(style_file.read_text(encoding="utf-8"))
        val = validate_style_ir(style, strict_leakage=strict_leakage)
        if not val.passed:
            raise ValueError("Imported Style Pack failed static validation: " + "; ".join(val.errors))

        target_dir = registry.root_for(scope) / style.meta.id
        if target_dir.exists() and not overwrite:
            raise FileExistsError(
                f"Style '{style.meta.id}' already exists in {scope} registry. Pass overwrite=True to replace."
            )

        # Preserve optional refs/ if present in imported source
        ref_files: list[Path] = []
        refs_src = extracted_root / "refs"
        if refs_src.is_dir():
            ref_files = sorted(
                p for p in refs_src.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            )

        pack_dir = registry.save_pack(
            style,
            scope=scope,
            ref_images=ref_files if ref_files else None,
            keep_refs=bool(ref_files),
        )
        return style, pack_dir
