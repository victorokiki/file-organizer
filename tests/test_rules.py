from __future__ import annotations

from pathlib import Path

import pytest

from file_organizer.rules import RulesError, load_rules, parse_rules


def test_default_rules_load() -> None:
    rules = load_rules()
    assert rules.category_for("photo.JPG") == "Images"
    assert rules.category_for("report.pdf") == "Documents"
    assert rules.category_for("part.STEP") == "CAD"
    assert rules.category_for("mystery.xyz") == "Other"
    assert rules.category_for("noextension") == "Other"


def test_longest_extension_wins() -> None:
    rules = parse_rules({"categories": {"Gz": [".gz"], "Tarballs": [".tar.gz"]}})
    assert rules.category_for("backup.tar.gz") == "Tarballs"
    assert rules.category_for("log.gz") == "Gz"


def test_extension_without_dot_and_case_normalised() -> None:
    rules = parse_rules({"categories": {"Images": ["PNG", ".Jpg"]}})
    assert rules.categories["Images"] == (".png", ".jpg")


def test_bare_extension_name_is_not_a_match() -> None:
    # a file literally called ".png" is a dot-file, not a PNG
    rules = parse_rules({"categories": {"Images": [".png"]}, "other": None})
    assert rules.category_for(".png") is None


def test_other_null_leaves_unmatched() -> None:
    rules = parse_rules({"categories": {"Images": [".png"]}, "other": None})
    assert rules.category_for("a.txt") is None


def test_skip_extensions() -> None:
    rules = load_rules()
    assert rules.should_skip("big.iso.crdownload")
    assert rules.should_skip("movie.PART")
    assert not rules.should_skip("movie.mp4")


def test_load_rules_from_yaml_file(tmp_path: Path) -> None:
    f = tmp_path / "rules.yaml"
    f.write_text(
        "categories:\n  Drawings: [.dwg, .pdf]\nother: Misc\ndate_format: '%Y/%m'\n", encoding="utf-8"
    )
    rules = load_rules(f)
    assert rules.category_for("plan.pdf") == "Drawings"
    assert rules.other == "Misc"
    assert rules.date_format == "%Y/%m"


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        {"categories": {}},
        {"categories": {"Images": []}},
        {"categories": {"Images": "png"}},
        {"categories": {"../escape": [".png"]}},
        {"categories": {"C:/abs": [".png"]}},
        {"categories": {"/abs": [".png"]}},
        {"categories": {"Images": [".png"]}, "other": "../up"},
        {"categories": {"Images": [".png"]}, "date_format": "no-percent"},
        {"categories": {"Images": [".png"]}, "skip_extensions": ".tmp"},
        {"categories": {"Images": [""]}},
    ],
)
def test_invalid_rules_rejected(data: object) -> None:
    with pytest.raises(RulesError):
        parse_rules(data)


def test_invalid_yaml(tmp_path: Path) -> None:
    f = tmp_path / "bad.yaml"
    f.write_text("categories: [unclosed\n", encoding="utf-8")
    with pytest.raises(RulesError, match="parse YAML"):
        load_rules(f)
