"""End-to-end walkthrough used to produce the README example.

Runs entirely inside pytest's tmp_path. To see the output:

    python -m pytest tests/test_demo.py -s
"""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from file_organizer.cli import main
from tests.conftest import make, tree


def _run(label: str, *argv: str) -> str:
    out = io.StringIO()
    main(list(argv), out=out)
    text = out.getvalue()
    print(f"\n$ file-organizer {label}\n{text}", end="")
    return text


def test_demo_walkthrough(tmp_path: Path, fake_home: Path) -> None:
    inbox = tmp_path / "inbox"
    when = datetime(2026, 11, 20, 10, 0)
    for name in [
        "pump-curve.pdf",
        "site-photo.JPG",
        "chiller-schedule.xlsx",
        "bracket.STEP",
        "notes.txt",
        "readings.csv",
        "setup.exe",
        "large-file.iso.crdownload",
        "desktop.ini",
        ".hidden-config",
    ]:
        make(inbox, name, mtime=when)
    make(inbox, "Documents/notes.txt", "already here")
    (inbox / "Old projects").mkdir()

    print(f"\n(demo folder: {inbox.name}, inside pytest tmp_path)")
    dry = _run("sort <tmp>/inbox", "sort", str(inbox))
    assert "DRY RUN" in dry and (inbox / "notes.txt").exists()

    applied = _run("sort <tmp>/inbox --apply", "sort", str(inbox), "--apply")
    assert "Moved 7 file(s)" in applied
    print("\nFiles after sorting:\n  " + "\n  ".join(tree(inbox)))

    _run("undo <tmp>/inbox", "undo", str(inbox))
    undone = _run("undo <tmp>/inbox --apply", "undo", str(inbox), "--apply")
    assert "Restored 7 file(s)" in undone
    print("\nFiles after undo:\n  " + "\n  ".join(tree(inbox)))
    assert (inbox / "Documents/notes.txt").read_text() == "already here"
