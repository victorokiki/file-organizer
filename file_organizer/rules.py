"""Sorting rules: which extensions go to which folder, loaded from YAML."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Any

import yaml

DEFAULT_RULES_YAML = """\
# Folder name -> list of file extensions (case-insensitive).
categories:
  Images: [.jpg, .jpeg, .png, .gif, .bmp, .webp, .heic, .svg, .tif, .tiff]
  Documents: [.pdf, .doc, .docx, .odt, .rtf, .txt, .md]
  Spreadsheets: [.xls, .xlsx, .ods, .csv]
  Presentations: [.ppt, .pptx, .odp]
  Archives: [.zip, .rar, .7z, .tar, .gz, .tar.gz, .bz2]
  Audio: [.mp3, .wav, .flac, .aac, .ogg, .m4a]
  Video: [.mp4, .mov, .avi, .mkv, .webm]
  Code: [.py, .js, .ts, .html, .css, .json, .yaml, .yml, .ipynb]
  CAD: [.dwg, .dxf, .step, .stp, .iges, .igs, .stl, .sldprt, .sldasm]
  Installers: [.exe, .msi]

# Folder for files that match no category. Set to null to leave them in place.
other: Other

# strftime pattern for --by date. "/" creates nested folders, e.g. "%Y/%m".
date_format: "%Y-%m"

# Never touch files with these extensions (unfinished downloads, temp files).
skip_extensions: [.part, .crdownload, .download, .tmp, .partial]
"""


class RulesError(ValueError):
    """Raised for an invalid rules file."""


@dataclass(frozen=True)
class Rules:
    categories: dict[str, tuple[str, ...]]
    other: str | None = "Other"
    date_format: str = "%Y-%m"
    skip_extensions: tuple[str, ...] = field(default_factory=tuple)

    def category_for(self, filename: str) -> str | None:
        """Return the folder for ``filename``, preferring the longest matching
        extension (so ``.tar.gz`` beats ``.gz``)."""
        name = filename.lower()
        best: tuple[int, str] | None = None
        for folder, extensions in self.categories.items():
            for ext in extensions:
                if name.endswith(ext) and len(name) > len(ext):
                    if best is None or len(ext) > best[0]:
                        best = (len(ext), folder)
        return best[1] if best else self.other

    def should_skip(self, filename: str) -> bool:
        name = filename.lower()
        return any(name.endswith(ext) for ext in self.skip_extensions)


def _check_folder_name(name: Any, where: str) -> str:
    """A destination folder must be a plain relative name that stays inside the
    target directory: no absolute paths, drive letters or '..'."""
    if not isinstance(name, str) or not name.strip():
        raise RulesError(f"{where}: folder name must be a non-empty string.")
    pure = PurePath(name)
    if pure.is_absolute() or pure.drive or pure.anchor or ".." in pure.parts:
        raise RulesError(f"{where}: folder '{name}' must be a relative path inside the target folder.")
    return name


def _normalise_ext(ext: Any, where: str) -> str:
    if not isinstance(ext, str) or not ext.strip(". "):
        raise RulesError(f"{where}: invalid extension {ext!r}.")
    ext = ext.strip().lower()
    return ext if ext.startswith(".") else f".{ext}"


def parse_rules(data: Any) -> Rules:
    if not isinstance(data, dict):
        raise RulesError("Rules file must be a mapping.")
    cats = data.get("categories")
    if not isinstance(cats, dict) or not cats:
        raise RulesError("'categories' must be a non-empty mapping of folder -> extensions.")

    categories: dict[str, tuple[str, ...]] = {}
    for folder, exts in cats.items():
        _check_folder_name(folder, "categories")
        if not isinstance(exts, list) or not exts:
            raise RulesError(f"categories.{folder}: must be a non-empty list of extensions.")
        categories[folder] = tuple(_normalise_ext(e, f"categories.{folder}") for e in exts)

    other = data.get("other", "Other")
    if other is not None:
        _check_folder_name(other, "other")

    date_format = data.get("date_format", "%Y-%m")
    if not isinstance(date_format, str) or "%" not in date_format or ".." in date_format:
        raise RulesError("'date_format' must be a strftime pattern such as '%Y-%m'.")

    skip = data.get("skip_extensions", []) or []
    if not isinstance(skip, list):
        raise RulesError("'skip_extensions' must be a list.")

    return Rules(
        categories=categories,
        other=other,
        date_format=date_format,
        skip_extensions=tuple(_normalise_ext(e, "skip_extensions") for e in skip),
    )


def load_rules(path: Path | None = None) -> Rules:
    """Load rules from ``path``, or the built-in defaults when ``path`` is None."""
    text = DEFAULT_RULES_YAML if path is None else Path(path).read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RulesError(f"Could not parse YAML: {exc}") from exc
    return parse_rules(data)
