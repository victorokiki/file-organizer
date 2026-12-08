"""Planning, applying and undoing - all inside tmp_path."""

from __future__ import annotations

import io
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from file_organizer.cli import EXIT_OK, EXIT_REFUSED, main
from file_organizer.organizer import (
    SortBy,
    apply_plan,
    apply_undo,
    build_plan,
    build_undo_plan,
    read_log,
    unique_path,
)
from file_organizer.rules import load_rules, parse_rules
from file_organizer.safety import UNDO_LOG_NAME
from tests.conftest import make, tree

RULES = load_rules()


def run_cli(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(argv), out=out)
    return code, out.getvalue()


# ---------------------------------------------------------------- planning


def test_plan_by_type(messy: Path) -> None:
    for name in ["a.pdf", "b.JPG", "c.zip", "d.unknownext", "e.backup.tar.gz"]:
        make(messy, name)
    plan = build_plan(messy, RULES, SortBy.TYPE)
    got = {m.src.name: m.dst.relative_to(messy).as_posix() for m in plan.moves}
    assert got == {
        "a.pdf": "Documents/a.pdf",
        "b.JPG": "Images/b.JPG",
        "c.zip": "Archives/c.zip",
        "d.unknownext": "Other/d.unknownext",
        "e.backup.tar.gz": "Archives/e.backup.tar.gz",
    }


def test_plan_does_not_touch_anything(messy: Path) -> None:
    make(messy, "a.pdf")
    before = tree(messy)
    build_plan(messy, RULES)
    assert tree(messy) == before
    assert not (messy / "Documents").exists()


def test_plan_by_date_uses_modification_time(messy: Path) -> None:
    make(messy, "old.txt", mtime=datetime(2024, 3, 9, 12, 0))
    make(messy, "new.txt", mtime=datetime(2026, 11, 30, 12, 0))
    plan = build_plan(messy, RULES, SortBy.DATE)
    got = {m.src.name: m.dst.relative_to(messy).as_posix() for m in plan.moves}
    assert got == {"old.txt": "2024-03/old.txt", "new.txt": "2026-11/new.txt"}


def test_plan_by_type_and_nested_date_format(messy: Path) -> None:
    rules = parse_rules({"categories": {"Images": [".png"]}, "date_format": "%Y/%m"})
    make(messy, "shot.png", mtime=datetime(2025, 7, 4, 9, 0))
    (move,) = build_plan(messy, rules, SortBy.TYPE_DATE).moves
    assert move.dst.relative_to(messy).as_posix() == "Images/2025/07/shot.png"


def test_date_format_with_illegal_characters_is_sanitised(messy: Path) -> None:
    rules = parse_rules({"categories": {"Images": [".png"]}, "date_format": "%H:%M"})
    make(messy, "shot.png", mtime=datetime(2025, 7, 4, 9, 30))
    (move,) = build_plan(messy, rules, SortBy.DATE).moves
    assert move.dst.parent.name == "09-30"


def test_skips_hidden_system_temp_folders_and_log(messy: Path) -> None:
    make(messy, ".secret.pdf")
    make(messy, "desktop.ini")
    make(messy, "Thumbs.db")
    make(messy, "movie.mp4.crdownload")
    (messy / "Projects").mkdir()
    make(messy, UNDO_LOG_NAME, "")
    make(messy, "keep.pdf")
    plan = build_plan(messy, RULES)
    assert [m.src.name for m in plan.moves] == ["keep.pdf"]
    reasons = {p.name: r for p, r in plan.skipped}
    assert reasons == {
        ".secret.pdf": "hidden or system file",
        "desktop.ini": "hidden or system file",
        "Thumbs.db": "hidden or system file",
        "movie.mp4.crdownload": "temporary or incomplete file",
        "Projects": "folder",
    }


def test_skips_symlinks(messy: Path, tmp_path: Path) -> None:
    target = make(tmp_path, "real.pdf")
    link = messy / "link.pdf"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks need extra privileges on this system")
    assert build_plan(messy, RULES).skipped == [(link, "symbolic link")]


def test_unmatched_files_left_when_other_is_null(messy: Path) -> None:
    rules = parse_rules({"categories": {"Images": [".png"]}, "other": None})
    make(messy, "a.png")
    make(messy, "b.txt")
    plan = build_plan(messy, rules)
    assert [m.src.name for m in plan.moves] == ["a.png"]
    assert plan.skipped[0][1] == "no matching rule"


def test_file_in_the_way_of_folder_is_skipped(messy: Path) -> None:
    make(messy, "Other")  # a file literally named like the destination folder
    make(messy, "x.unknownext")
    plan = build_plan(messy, RULES)
    assert plan.moves == []
    assert {p.name for p, _ in plan.skipped} == {"Other", "x.unknownext"}


def test_unique_path(tmp_path: Path) -> None:
    make(tmp_path, "r.pdf")
    make(tmp_path, "r (1).pdf")
    assert unique_path(tmp_path / "r.pdf").name == "r (2).pdf"
    assert unique_path(tmp_path / "new.pdf").name == "new.pdf"
    taken = {str(tmp_path / "new.pdf").lower()}
    assert unique_path(tmp_path / "NEW.pdf", taken).name == "NEW (1).pdf"


# ---------------------------------------------------------------- applying


def test_apply_moves_files_and_writes_log(messy: Path) -> None:
    make(messy, "a.pdf", "A")
    make(messy, "b.png", "B")
    result = apply_plan(build_plan(messy, RULES))
    assert not result.errors
    assert tree(messy) == [UNDO_LOG_NAME, "Documents/a.pdf", "Images/b.png"]
    assert (messy / "Documents/a.pdf").read_text() == "A"
    ops = [(r["op"], r.get("src") or r.get("path")) for r in read_log(messy)]
    assert ops == [("mkdir", "Documents"), ("move", "a.pdf"), ("mkdir", "Images"), ("move", "b.png")]


def test_never_overwrites_existing_file(messy: Path) -> None:
    make(messy, "Documents/report.pdf", "ORIGINAL")
    make(messy, "report.pdf", "NEW")
    result = apply_plan(build_plan(messy, RULES))
    assert result.moved[0].dst.name == "report (1).pdf"
    assert (messy / "Documents/report.pdf").read_text() == "ORIGINAL"
    assert (messy / "Documents/report (1).pdf").read_text() == "NEW"


def test_clash_appearing_after_planning_is_still_renamed(messy: Path) -> None:
    make(messy, "report.pdf", "NEW")
    plan = build_plan(messy, RULES)
    make(messy, "Documents/report.pdf", "SNUCK IN")  # appears between plan and apply
    result = apply_plan(plan)
    assert result.moved[0].dst.name == "report (1).pdf"
    assert (messy / "Documents/report.pdf").read_text() == "SNUCK IN"


def test_no_file_is_ever_lost(messy: Path) -> None:
    contents = {f"f{i}.{ext}": f"content-{i}" for i, ext in enumerate(["pdf", "png", "zip", "xyz", "pdf"])}
    for name, text in contents.items():
        make(messy, name, text)
    make(messy, "Images/f1.png", "pre-existing")
    apply_plan(build_plan(messy, RULES))
    all_text = sorted(p.read_text() for p in messy.rglob("*") if p.is_file() and p.name != UNDO_LOG_NAME)
    assert all_text == sorted([*contents.values(), "pre-existing"])


# ---------------------------------------------------------------- undo


def test_undo_restores_everything_and_removes_created_folders(messy: Path) -> None:
    make(messy, "a.pdf", "A")
    make(messy, "b.png", "B")
    (messy / "Images").mkdir()  # existed before: must survive undo
    before = tree(messy)
    apply_plan(build_plan(messy, RULES))

    result = apply_undo(build_undo_plan(messy))
    assert not result.errors
    assert sorted(p.name for p in result.removed_dirs) == ["Documents"]
    assert [p for p in tree(messy) if p != UNDO_LOG_NAME] == before
    assert (messy / "Images").is_dir()
    assert read_log(messy) == []


def test_undo_never_overwrites_a_new_file_at_original_spot(messy: Path) -> None:
    make(messy, "a.pdf", "MOVED")
    apply_plan(build_plan(messy, RULES))
    make(messy, "a.pdf", "NEWER")  # user created a new a.pdf after sorting
    apply_undo(build_undo_plan(messy))
    assert (messy / "a.pdf").read_text() == "NEWER"
    assert (messy / "a (1).pdf").read_text() == "MOVED"


def test_undo_keeps_folder_the_user_has_added_files_to(messy: Path) -> None:
    make(messy, "a.pdf")
    apply_plan(build_plan(messy, RULES))
    make(messy, "Documents/added-later.pdf")
    result = apply_undo(build_undo_plan(messy))
    assert result.removed_dirs == []
    assert (messy / "Documents/added-later.pdf").exists()


def test_undo_reports_missing_files(messy: Path) -> None:
    make(messy, "a.pdf")
    make(messy, "b.pdf")
    apply_plan(build_plan(messy, RULES))
    os.rename(messy / "Documents/b.pdf", messy / "elsewhere.bin")  # user moved it away
    plan = build_undo_plan(messy)
    assert [p.name for p in plan.missing] == ["b.pdf"]
    apply_undo(plan)
    assert (messy / "a.pdf").exists()


def test_undo_only_reverses_last_run(messy: Path) -> None:
    make(messy, "a.pdf")
    apply_plan(build_plan(messy, RULES))
    make(messy, "b.png")
    apply_plan(build_plan(messy, RULES))

    apply_undo(build_undo_plan(messy))
    assert (messy / "b.png").exists()
    assert (messy / "Documents/a.pdf").exists()

    apply_undo(build_undo_plan(messy))  # second undo reverses the first run
    assert (messy / "a.pdf").exists()
    assert build_undo_plan(messy).run_id is None


def test_log_is_json_lines(messy: Path) -> None:
    make(messy, "a.pdf")
    apply_plan(build_plan(messy, RULES))
    lines = (messy / UNDO_LOG_NAME).read_text(encoding="utf-8").splitlines()
    assert all(isinstance(json.loads(line), dict) for line in lines)


# ---------------------------------------------------------------- CLI


def test_cli_dry_run_is_default(messy: Path, fake_home: Path) -> None:
    make(messy, "a.pdf")
    code, out = run_cli("sort", str(messy))
    assert code == EXIT_OK
    assert out.startswith("DRY RUN")
    assert "a.pdf  ->  " in out
    assert tree(messy) == ["a.pdf"]
    assert not (messy / UNDO_LOG_NAME).exists()


def test_cli_apply_then_undo(messy: Path, fake_home: Path) -> None:
    make(messy, "a.pdf")
    make(messy, "b.png")
    code, out = run_cli("sort", str(messy), "--apply")
    assert code == EXIT_OK and "Moved 2 file(s)" in out
    assert "DRY RUN" not in out

    code, out = run_cli("undo", str(messy))  # undo is also a dry run by default
    assert out.startswith("DRY RUN") and (messy / "Documents/a.pdf").exists()

    code, out = run_cli("undo", str(messy), "--apply")
    assert code == EXIT_OK and "Restored 2 file(s); removed 2 empty folder(s)." in out
    assert [p for p in tree(messy) if p != UNDO_LOG_NAME] == ["a.pdf", "b.png"]

    code, out = run_cli("undo", str(messy), "--apply")
    assert "Nothing to undo" in out


def test_cli_custom_rules_and_by_date(messy: Path, fake_home: Path, tmp_path: Path) -> None:
    rules = tmp_path / "rules.yaml"
    rules.write_text("categories:\n  Drawings: [.dwg]\nother: null\n", encoding="utf-8")
    make(messy, "plan.dwg", mtime=datetime(2026, 2, 1, 8, 0))
    make(messy, "notes.txt")
    code, out = run_cli("sort", str(messy), "--rules", str(rules), "--by", "type-date", "--apply")
    assert code == EXIT_OK
    assert (messy / "Drawings/2026-02/plan.dwg").exists()
    assert (messy / "notes.txt").exists()


def test_cli_refuses_home(fake_home: Path) -> None:
    make(fake_home, "a.pdf")
    code, out = run_cli("sort", str(fake_home), "--apply")
    assert code == EXIT_REFUSED and "home folder" in out
    assert tree(fake_home) == ["a.pdf"]


def test_cli_refuses_windows_folder(fake_home: Path, tmp_path: Path) -> None:
    windows = tmp_path / "Windows"
    make(windows, "a.pdf")
    code, out = run_cli("sort", str(windows), "--apply")
    assert code == EXIT_REFUSED and "Windows folder" in out
    assert tree(windows) == ["a.pdf"]


def test_cli_refuses_bad_rules(messy: Path, fake_home: Path, tmp_path: Path) -> None:
    rules = tmp_path / "bad.yaml"
    rules.write_text("categories:\n  ../escape: [.pdf]\n", encoding="utf-8")
    make(messy, "a.pdf")
    code, out = run_cli("sort", str(messy), "--rules", str(rules), "--apply")
    assert code == EXIT_REFUSED and "relative path" in out
    assert tree(messy) == ["a.pdf"]


def test_cli_rejects_unknown_sort_mode(messy: Path) -> None:
    with pytest.raises(SystemExit):
        run_cli("sort", str(messy), "--by", "size")
