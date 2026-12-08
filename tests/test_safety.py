"""Safety checks. These only *inspect* paths; the guard functions never move
anything, and refusal tests use injected home/Windows folders inside tmp_path."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

import pytest

from file_organizer.safety import UnsafeTargetError, check_target_allowed, is_hidden_or_system


def test_allows_normal_folder(tmp_path: Path) -> None:
    target = tmp_path / "inbox"
    target.mkdir()
    assert check_target_allowed(target, home=tmp_path / "h", windows_dirs=[]) == target.resolve()


def test_refuses_drive_root(tmp_path: Path) -> None:
    root = Path(tmp_path.anchor)  # e.g. C:\ - only inspected, never listed or modified
    with pytest.raises(UnsafeTargetError, match="root"):
        check_target_allowed(root, home=tmp_path / "h", windows_dirs=[])


def test_refuses_home_itself_but_allows_subfolder(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    with pytest.raises(UnsafeTargetError, match="home folder"):
        check_target_allowed(home, home=home, windows_dirs=[])
    assert check_target_allowed(home / "Downloads", home=home, windows_dirs=[])


def test_refuses_home_via_dotdot(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "sub").mkdir(parents=True)
    with pytest.raises(UnsafeTargetError):
        check_target_allowed(home / "sub" / "..", home=home, windows_dirs=[])


def test_refuses_windows_folder_and_children(tmp_path: Path) -> None:
    windows = tmp_path / "Windows"
    (windows / "System32").mkdir(parents=True)
    for target in (windows, windows / "System32"):
        with pytest.raises(UnsafeTargetError, match="Windows"):
            check_target_allowed(target, home=tmp_path / "h", windows_dirs=[windows])


def test_real_windows_folder_is_in_defaults() -> None:
    from file_organizer.safety import default_windows_dirs

    if os.name != "nt":
        pytest.skip("Windows only")
    assert Path("C:/Windows") in default_windows_dirs()


def test_refuses_missing_or_file(tmp_path: Path) -> None:
    f = tmp_path / "file.txt"
    f.write_text("x")
    for target in (tmp_path / "nope", f):
        with pytest.raises(UnsafeTargetError, match="Not an existing folder"):
            check_target_allowed(target, home=tmp_path / "h", windows_dirs=[])


@pytest.mark.parametrize("name", [".env", ".gitignore", "desktop.ini", "Thumbs.db", ".DS_Store"])
def test_hidden_and_system_names(tmp_path: Path, name: str) -> None:
    p = tmp_path / name
    p.write_text("x")
    assert is_hidden_or_system(p)


def test_regular_file_not_hidden(tmp_path: Path) -> None:
    p = tmp_path / "report.pdf"
    p.write_text("x")
    assert not is_hidden_or_system(p)


@pytest.mark.skipif(os.name != "nt", reason="Windows file attributes")
@pytest.mark.parametrize("attr", [0x2, 0x4])  # FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM
def test_windows_hidden_and_system_attributes(tmp_path: Path, attr: int) -> None:
    p = tmp_path / "looks-normal.pdf"
    p.write_text("x")
    assert ctypes.windll.kernel32.SetFileAttributesW(str(p), attr)  # type: ignore[attr-defined]
    assert is_hidden_or_system(p)
