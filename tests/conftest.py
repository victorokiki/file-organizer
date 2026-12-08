"""Test fixtures.

Every test works only inside pytest's ``tmp_path``. An autouse guard wraps the
filesystem calls the organiser uses to move/rename/remove, and fails the test if
any of them would touch a path outside ``tmp_path``.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _confine_to_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path.resolve()

    def check(*paths: object) -> None:
        for p in paths:
            resolved = Path(os.fspath(p)).resolve()  # type: ignore[arg-type]
            assert resolved.is_relative_to(base), f"test tried to touch {resolved} outside tmp_path"

    real_rename, real_replace, real_rmdir = os.rename, os.replace, os.rmdir

    def rename(src, dst, *a, **k):  # type: ignore[no-untyped-def]
        check(src, dst)
        return real_rename(src, dst, *a, **k)

    def replace(src, dst, *a, **k):  # type: ignore[no-untyped-def]
        check(src, dst)
        return real_replace(src, dst, *a, **k)

    def rmdir(path, *a, **k):  # type: ignore[no-untyped-def]
        check(path)
        return real_rmdir(path, *a, **k)

    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "rmdir", rmdir)


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point Path.home() and the Windows folder variables at tmp_path so CLI
    refusal tests never involve the real home or Windows folders."""
    home = tmp_path / "home"
    windows = tmp_path / "Windows"
    home.mkdir()
    windows.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("SystemRoot", str(windows))
    monkeypatch.setenv("WINDIR", str(windows))
    return home


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    """A small 'Downloads-like' folder inside tmp_path."""
    root = tmp_path / "messy"
    root.mkdir()
    return root


def make(root: Path, name: str, content: str = "data", mtime: datetime | None = None) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if mtime is not None:
        ts = mtime.timestamp()
        os.utime(path, (ts, ts))
    return path


def tree(root: Path) -> list[str]:
    """Sorted list of files (relative, '/'-separated) under root."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
