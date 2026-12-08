"""Command-line interface.

    file-organizer sort PATH [--by type|date|type-date] [--rules FILE] [--apply]
    file-organizer undo PATH [--apply]

Both commands are dry runs unless ``--apply`` is given.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from file_organizer import __version__
from file_organizer.organizer import (
    SortBy,
    apply_plan,
    apply_undo,
    build_plan,
    build_undo_plan,
)
from file_organizer.rules import RulesError, load_rules
from file_organizer.safety import UNDO_LOG_NAME, UnsafeTargetError, check_target_allowed

EXIT_OK, EXIT_ERRORS, EXIT_REFUSED = 0, 1, 2
DRY_RUN_BANNER = "DRY RUN - nothing will be moved. Re-run with --apply to do it."


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="file-organizer",
        description="Sort a folder's files into sub-folders by type and/or date. "
        "Dry run by default; never deletes or overwrites; every run can be undone.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sort = sub.add_parser("sort", help="Plan (or with --apply, perform) the sort.")
    sort.add_argument("path", type=Path, help="Folder whose top-level files will be sorted.")
    sort.add_argument(
        "--by",
        type=SortBy,
        choices=list(SortBy),
        default=SortBy.TYPE,
        help="type: Images/, Documents/... | date: 2026-01/... | type-date: Images/2026-01/...",
    )
    sort.add_argument("--rules", type=Path, help="YAML rules file (defaults to built-in rules).")
    sort.add_argument("--apply", action="store_true", help="Actually move the files.")

    undo = sub.add_parser("undo", help="Reverse the most recent applied sort in PATH.")
    undo.add_argument("path", type=Path)
    undo.add_argument("--apply", action="store_true", help="Actually move the files back.")
    return parser


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _cmd_sort(args: argparse.Namespace, root: Path, out: TextIO) -> int:
    rules = load_rules(args.rules)
    plan = build_plan(root, rules, args.by)

    if not args.apply:
        print(DRY_RUN_BANNER, file=out)
    print(f"Folder: {root}  (sort by {args.by})", file=out)
    width = max((len(m.src.name) for m in plan.moves), default=0)
    for move in plan.moves:
        print(f"  {move.src.name:<{width}}  ->  {_rel(root, move.dst)}", file=out)
    if plan.skipped:
        print("Skipped:", file=out)
        for path, reason in plan.skipped:
            print(f"  {path.name}  ({reason})", file=out)
    print(f"Plan: {len(plan.moves)} to move, {len(plan.skipped)} skipped.", file=out)

    if not args.apply or not plan.moves:
        return EXIT_OK

    result = apply_plan(plan)
    for move, error in result.errors:
        print(f"  ERROR moving {move.src.name}: {error}", file=out)
    print(f"Moved {len(result.moved)} file(s). Undo log: {root / UNDO_LOG_NAME}", file=out)
    print(f'To reverse: file-organizer undo "{root}" --apply', file=out)
    return EXIT_ERRORS if result.errors else EXIT_OK


def _cmd_undo(args: argparse.Namespace, root: Path, out: TextIO) -> int:
    plan = build_undo_plan(root)
    if plan.run_id is None:
        print(f"Nothing to undo in {root}.", file=out)
        return EXIT_OK

    if not args.apply:
        print(DRY_RUN_BANNER, file=out)
    print(f"Undo run {plan.run_id} in {root}", file=out)
    for move in plan.moves:
        print(f"  {_rel(root, move.src)}  ->  {_rel(root, move.dst)}", file=out)
    for path in plan.missing:
        print(f"  {_rel(root, path)}  (no longer there; cannot restore)", file=out)
    print(f"Plan: {len(plan.moves)} to restore, {len(plan.missing)} missing.", file=out)

    if not args.apply:
        return EXIT_OK

    result = apply_undo(plan)
    for move, error in result.errors:
        print(f"  ERROR restoring {_rel(root, move.src)}: {error}", file=out)
    print(
        f"Restored {len(result.restored)} file(s); removed {len(result.removed_dirs)} empty folder(s).",
        file=out,
    )
    return EXIT_ERRORS if result.errors else EXIT_OK


def main(argv: Sequence[str] | None = None, out: TextIO | None = None) -> int:
    out = out or sys.stdout
    args = _build_parser().parse_args(argv)
    try:
        root = check_target_allowed(args.path)
        if args.command == "sort":
            return _cmd_sort(args, root, out)
        return _cmd_undo(args, root, out)
    except (UnsafeTargetError, RulesError) as exc:
        print(f"Refused: {exc}", file=out)
        return EXIT_REFUSED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
