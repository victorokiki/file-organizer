"""Guards that decide which folders may be organised and which files are left alone."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterable
from pathlib import Path

UNDO_LOG_NAME = ".file-organizer-undo.jsonl"

# OS-managed files that should never be moved even if not flagged hidden.
SYSTEM_FILE_NAMES = frozenset({"desktop.ini", "thumbs.db", "ehthumbs.db", ".ds_store", "icon\r"})

_HIDDEN_OR_SYSTEM = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2) | getattr(
    stat, "FILE_ATTRIBUTE_SYSTEM", 0x4
)


class UnsafeTargetError(Exception):
    """Raised when asked to organise a folder that must not be touched."""


def default_windows_dirs() -> list[Path]:
    dirs = {Path(os.environ[var]) for var in ("SystemRoot", "WINDIR") if os.environ.get(var)}
    if os.name == "nt":
        dirs.add(Path("C:/Windows"))
    return sorted(dirs)


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def check_target_allowed(
    target: Path,
    *,
    home: Path | None = None,
    windows_dirs: Iterable[Path] | None = None,
) -> Path:
    """Return the resolved target folder, or raise :class:`UnsafeTargetError`.

    Refuses: a path that is not an existing directory, any drive or filesystem
    root, the Windows folder or anything inside it, and the user's home folder
    itself (sub-folders of home, such as a specific download folder, are allowed).
    ``home`` and ``windows_dirs`` are injectable for tests.
    """
    resolved = Path(target).expanduser().resolve()
    if not resolved.is_dir():
        raise UnsafeTargetError(f"Not an existing folder: {resolved}")

    if resolved.parent == resolved or resolved == Path(resolved.anchor):
        raise UnsafeTargetError(f"Refusing to organise a drive or filesystem root: {resolved}")

    home_dir = (home if home is not None else Path.home()).resolve()
    if resolved == home_dir:
        raise UnsafeTargetError(
            f"Refusing to organise your home folder itself ({resolved}); pick a sub-folder."
        )

    for win in windows_dirs if windows_dirs is not None else default_windows_dirs():
        win_resolved = Path(win).resolve()
        if _is_within(resolved, win_resolved):
            raise UnsafeTargetError(f"Refusing to organise the Windows folder: {resolved}")

    return resolved


def is_hidden_or_system(path: Path) -> bool:
    """True for dot-files, known OS files, and files with the Windows hidden or
    system attribute."""
    name = path.name
    if name.startswith(".") or name.lower() in SYSTEM_FILE_NAMES:
        return True
    try:
        attrs = getattr(os.stat(path, follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True  # cannot inspect it -> do not touch it
    return bool(attrs & _HIDDEN_OR_SYSTEM)
