"""Global + project-local dual-scope filesystem registry and lightweight index.json."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Literal, Optional, Sequence

from PIL import Image

from stylepack.compilers.design_brief import compile_design_brief
from stylepack.compilers.design_tokens import compile_tokens_css, dump_tokens_json
from stylepack.compilers.image_midjourney import compile_midjourney_prompt
from stylepack.compilers.image_natural import compile_natural_template_md
from stylepack.compilers.image_sdxl import dump_sdxl_json
from stylepack.compilers.markdown_brief import compile_style_md
from stylepack.cv.swatch import render_swatch_card
from stylepack.schema.ir import StyleIR, StyleIndex, StyleIndexEntry, utc_now

ScopeChoice = Literal["global", "local"]
SearchScope = Literal["all", "global", "local"]


def default_global_home() -> Path:
    env = os.environ.get("STYLEPACK_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".stylepack").resolve()


def _clean_path(raw: str | Path) -> Path:
    """Clean accidental stray quotes from Windows batch trailing-backslash escaping (e.g. 'D:\\App\"')."""
    s = str(raw).strip().strip('"').strip("'")
    return Path(s).expanduser().resolve()


class StyleRegistry:
    """Manages Global (~/.stylepack/styles) and Project-local (./.styles) Style Packs."""

    def __init__(
        self,
        global_root: Optional[str | Path] = None,
        local_root: Optional[str | Path] = None,
        project_dir: Optional[str | Path] = None,
    ) -> None:
        self.global_root = (
            _clean_path(global_root)
            if global_root is not None
            else (default_global_home() / "styles")
        )
        if local_root is not None:
            self.local_root = _clean_path(local_root)
        else:
            base = _clean_path(project_dir) if project_dir is not None else Path.cwd()
            self.local_root = base / ".styles"

    def root_for(self, scope: ScopeChoice) -> Path:
        return self.local_root if scope == "local" else self.global_root

    def _entry_from_style(self, style: StyleIR, scope: ScopeChoice, pack_dir: Path) -> StyleIndexEntry:
        rt_score = style.meta.verification.roundtrip.overall_score if style.meta.verification.roundtrip else None
        return StyleIndexEntry(
            id=style.meta.id,
            name=style.meta.name,
            version=style.meta.version,
            parent_id=style.meta.parent_id,
            pack_kind=style.meta.pack_kind,
            extracted_dimensions=list(style.meta.extracted_dimensions),
            scope=scope,
            summary=style.meta.summary,
            tags=list(style.meta.tags),
            suitable_for=list(style.meta.suitable_for),
            palette_hexes=[sw.hex for sw in style.cv_telemetry.palette[:5]],
            theme_polarity=style.design_projection.theme_polarity if style.design_projection else None,
            key=style.cv_telemetry.tone_profile.key,
            primary_medium=(
                style.visual_dna.medium_and_texture.primary_medium
                if style.visual_dna.medium_and_texture
                else ""
            ),
            verified_score=rt_score,
            path=str(pack_dir),
            updated_at=style.meta.updated_at,
        )

    def _copy_ref_images(
        self,
        style: StyleIR,
        pack_dir: Path,
        ref_images: Sequence[str | Path],
        max_side: int = 1024,
    ) -> None:
        refs_dir = pack_dir / "refs"
        refs_dir.mkdir(parents=True, exist_ok=True)
        # Ensure Git ignores reference images inside refs/ by default
        (refs_dir / ".gitignore").write_text("*\n!.gitignore\n", encoding="utf-8")

        for idx, raw_path in enumerate(ref_images):
            src = Path(raw_path).expanduser().resolve()
            if not src.is_file():
                continue
            rel = f"refs/ref_{idx + 1:02d}.png"
            dst = pack_dir / rel
            with Image.open(src) as img:
                rgb = img.convert("RGB")
                w, h = rgb.size
                scale = min(1.0, max_side / max(w, h))
                if scale < 1.0:
                    rgb = rgb.resize(
                        (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                        Image.Resampling.LANCZOS,
                    )
                rgb.save(dst, format="PNG", optimize=True)
            if idx < len(style.meta.sources):
                style.meta.sources[idx].ref_path = rel
            if idx < len(style.cv_telemetry.sources):
                style.cv_telemetry.sources[idx].ref_path = rel

    def save_pack(
        self,
        style: StyleIR,
        scope: ScopeChoice = "global",
        ref_images: Optional[Sequence[str | Path]] = None,
        keep_refs: bool = False,
    ) -> Path:
        """Persist StyleIR, pre-compile all targets, render swatch.png, and refresh index.json."""
        root = self.root_for(scope)
        pack_dir = root / style.meta.id
        (pack_dir / "targets" / "image").mkdir(parents=True, exist_ok=True)
        (pack_dir / "targets" / "design").mkdir(parents=True, exist_ok=True)

        if keep_refs and ref_images:
            self._copy_ref_images(style, pack_dir, ref_images)

        # Canonical Style IR
        (pack_dir / "style.json").write_text(
            style.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )

        # Human & Agent readable master brief
        (pack_dir / "STYLE.md").write_text(compile_style_md(style), encoding="utf-8")

        # Copyright-free visual swatch preview card
        render_swatch_card(style, pack_dir / "swatch.png")

        # Pre-compiled image generation dialect templates
        (pack_dir / "targets" / "image" / "natural.md").write_text(
            compile_natural_template_md(style), encoding="utf-8"
        )
        mj_lines = [
            f"# Midjourney Prompt Templates ({style.meta.id})",
            "",
            "## Balanced",
            compile_midjourney_prompt(style, subject="{subject}", intensity="balanced", lang="en"),
            "",
            "## Subtle",
            compile_midjourney_prompt(style, subject="{subject}", intensity="subtle", lang="en"),
            "",
            "## Strong",
            compile_midjourney_prompt(style, subject="{subject}", intensity="strong", lang="en"),
            "",
        ]
        (pack_dir / "targets" / "image" / "midjourney.txt").write_text(
            "\n".join(mj_lines), encoding="utf-8"
        )
        (pack_dir / "targets" / "image" / "sdxl.json").write_text(
            dump_sdxl_json(style), encoding="utf-8"
        )

        # Pre-compiled UI / PPT / Poster Design Tokens & Brief (skip fake color tokens for colorless partial packs)
        design_dir = pack_dir / "targets" / "design"
        if style.design_projection is not None:
            (design_dir / "tokens.json").write_text(dump_tokens_json(style), encoding="utf-8")
            (design_dir / "tokens.css").write_text(compile_tokens_css(style), encoding="utf-8")
        else:
            for stale in ("tokens.json", "tokens.css"):
                p_stale = design_dir / stale
                if p_stale.exists():
                    p_stale.unlink()
        (design_dir / "design-brief.md").write_text(compile_design_brief(style), encoding="utf-8")

        self.rebuild_index(scope)
        return pack_dir

    def rebuild_index(self, scope: ScopeChoice) -> StyleIndex:
        root = self.root_for(scope)
        entries: list[StyleIndexEntry] = []
        if root.is_dir():
            for child in sorted(root.iterdir()):
                style_file = child / "style.json"
                if not child.is_dir() or not style_file.is_file():
                    continue
                try:
                    raw = json.loads(style_file.read_text(encoding="utf-8"))
                    style = StyleIR.model_validate(raw)
                    entries.append(self._entry_from_style(style, scope, child))
                except Exception:
                    continue

        entries.sort(key=lambda e: e.updated_at, reverse=True)
        index = StyleIndex(updated_at=utc_now(), styles=entries)
        root.mkdir(parents=True, exist_ok=True)
        (root / "index.json").write_text(index.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return index

    def _read_scope_index(self, scope: ScopeChoice) -> StyleIndex:
        root = self.root_for(scope)
        idx_file = root / "index.json"
        if not root.is_dir():
            return StyleIndex(styles=[])
        if idx_file.is_file():
            try:
                return StyleIndex.model_validate_json(idx_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return self.rebuild_index(scope)

    def get_merged_index(self, scope: SearchScope = "all") -> StyleIndex:
        """Return merged index where project-local entries override global entries of the same ID."""
        merged: dict[str, StyleIndexEntry] = {}
        if scope in ("all", "global"):
            for entry in self._read_scope_index("global").styles:
                merged[entry.id] = entry
        if scope in ("all", "local"):
            for entry in self._read_scope_index("local").styles:
                merged[entry.id] = entry

        ordered = sorted(merged.values(), key=lambda e: e.updated_at, reverse=True)
        return StyleIndex(updated_at=utc_now(), styles=ordered)

    def resolve_pack_dir(
        self,
        style_id: str,
        scope: SearchScope = "all",
    ) -> tuple[Path, ScopeChoice]:
        """Resolve style directory path (local overrides global when scope='all')."""
        scopes: list[ScopeChoice] = (
            ["local", "global"] if scope == "all" else [scope]  # type: ignore[list-item]
        )
        for sc in scopes:
            candidate = self.root_for(sc) / style_id
            if (candidate / "style.json").is_file():
                return candidate, sc
        raise FileNotFoundError(
            f"Style '{style_id}' not found in scope='{scope}' "
            f"(local={self.local_root}, global={self.global_root})."
        )

    def load_style(
        self,
        style_id: str,
        scope: SearchScope = "all",
    ) -> tuple[StyleIR, Path, ScopeChoice]:
        pack_dir, found_scope = self.resolve_pack_dir(style_id, scope=scope)
        raw = json.loads((pack_dir / "style.json").read_text(encoding="utf-8"))
        return StyleIR.model_validate(raw), pack_dir, found_scope

    def list_styles(
        self,
        scope: SearchScope = "all",
        tag: Optional[str] = None,
        suitable_for: Optional[str] = None,
        polarity: Optional[str] = None,
        key: Optional[str] = None,
    ) -> list[StyleIndexEntry]:
        entries = self.get_merged_index(scope=scope).styles
        results: list[StyleIndexEntry] = []
        tag_low = tag.lower().strip() if tag else None

        for entry in entries:
            if tag_low and not any(tag_low in t.lower() for t in entry.tags):
                continue
            if suitable_for and suitable_for not in entry.suitable_for:
                continue
            if polarity and entry.theme_polarity != polarity:
                continue
            if key and entry.key != key:
                continue
            results.append(entry)
        return results

    def search_styles(
        self,
        query: str = "",
        scope: SearchScope = "all",
        tag: Optional[str] = None,
        suitable_for: Optional[str] = None,
        polarity: Optional[str] = None,
    ) -> list[StyleIndexEntry]:
        candidates = self.list_styles(
            scope=scope,
            tag=tag,
            suitable_for=suitable_for,
            polarity=polarity,
        )
        q = query.strip().lower()
        if not q:
            return candidates

        terms = [t for t in re.split(r"[\s,，、/]+", q) if t]
        scored: list[tuple[int, StyleIndexEntry]] = []

        for entry in candidates:
            score = 0
            id_low = entry.id.lower()
            name_low = entry.name.lower()
            tags_low = [t.lower() for t in entry.tags]
            summary_low = entry.summary.lower()
            med_low = entry.primary_medium.lower()
            meta_blob = f"{entry.theme_polarity or 'color-free'} {entry.pack_kind} {entry.key} {' '.join(entry.extracted_dimensions)} {' '.join(entry.palette_hexes).lower()}"

            for term in terms:
                if term == id_low or term == name_low:
                    score += 10
                elif term in id_low or term in name_low:
                    score += 6
                if any(term == tg for tg in tags_low):
                    score += 7
                elif any(term in tg for tg in tags_low):
                    score += 4
                if term in med_low:
                    score += 4
                if term in summary_low:
                    score += 3
                if term in meta_blob:
                    score += 2

            if score > 0:
                scored.append((score, entry))

        scored.sort(key=lambda pair: (pair[0], pair[1].updated_at), reverse=True)
        return [entry for _, entry in scored]

    def delete_style(self, style_id: str, scope: ScopeChoice = "local") -> bool:
        pack_dir = self.root_for(scope) / style_id
        if not pack_dir.is_dir():
            return False
        shutil.rmtree(pack_dir)
        self.rebuild_index(scope)
        return True

    def clear_scope(self, scope: ScopeChoice = "local") -> int:
        """Delete all valid Style Pack directories in the given scope and rebuild index.json."""
        root = self.root_for(scope)
        if not root.is_dir():
            return 0
        removed = 0
        for child in sorted(root.iterdir()):
            if child.is_dir() and (child / "style.json").is_file():
                shutil.rmtree(child)
                removed += 1
        self.rebuild_index(scope)
        return removed
