"""Plan, apply and undo file moves. Nothing here deletes or overwrites a file."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath

from file_organizer.rules import Rules
from file_organizer.safety import UNDO_LOG_NAME, is_hidden_or_system

_ILLEGAL_NAME_CHARS = re.compile(r'[<>:"\\|?*\x00-\x1f]')


class SortBy(StrEnum):
    TYPE = "type"
    DATE = "date"
    TYPE_DATE = "type-date"


@dataclass(frozen=True)
class Move:
    src: Path
    dst: Path


@dataclass
class Plan:
    root: Path
    moves: list[Move] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)


@dataclass
class ApplyResult:
    run_id: str
    moved: list[Move] = field(default_factory=list)
    errors: list[tuple[Move, str]] = field(default_factory=list)


# ---------------------------------------------------------------- helpers


def _rel(root: Path, path: Path) -> str:
    return PurePosixPath(path.relative_to(root)).as_posix()


def _date_parts(path: Path, fmt: str) -> list[str]:
    stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime(fmt)
    parts = [_ILLEGAL_NAME_CHARS.sub("-", p).strip() for p in stamp.split("/")]
    return [p for p in parts if p and p not in {".", ".."}]


def unique_path(candidate: Path, taken: set[str] | None = None) -> Path:
    """Return ``candidate`` or ``name (1).ext``, ``name (2).ext``... so that the
    result neither exists on disk nor is already in ``taken`` (case-insensitive,
    to match Windows filesystems)."""
    taken = taken if taken is not None else set()
    stem, suffix = candidate.stem, candidate.suffix
    path, n = candidate, 0
    while path.exists() or str(path).lower() in taken:
        n += 1
        path = candidate.with_name(f"{stem} ({n}){suffix}")
    return path


def _blocked_by_file(root: Path, folder: Path) -> bool:
    """True if any folder between ``root`` and ``folder`` exists as a file."""
    current = folder
    while current != root:
        if current.exists() and not current.is_dir():
            return True
        current = current.parent
    return False


def _move_no_overwrite(src: Path, dst: Path) -> None:
    """Rename ``src`` to ``dst`` but never replace an existing file.

    On Windows ``os.rename`` already refuses to overwrite. On POSIX it would
    overwrite silently, so we check first (all moves stay inside one folder
    tree, so a rename never crosses filesystems).
    """
    if dst.exists():
        raise FileExistsError(f"Destination exists: {dst}")
    os.rename(src, dst)


# ---------------------------------------------------------------- planning


def build_plan(root: Path, rules: Rules, by: SortBy = SortBy.TYPE) -> Plan:
    """Work out where each top-level file in ``root`` should go. Touches nothing."""
    plan = Plan(root=root)
    taken: set[str] = set()

    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if entry.name == UNDO_LOG_NAME:
            continue
        if entry.is_symlink():
            plan.skipped.append((entry, "symbolic link"))
            continue
        if entry.is_dir():
            plan.skipped.append((entry, "folder"))
            continue
        if is_hidden_or_system(entry):
            plan.skipped.append((entry, "hidden or system file"))
            continue
        if rules.should_skip(entry.name):
            plan.skipped.append((entry, "temporary or incomplete file"))
            continue

        parts: list[str] = []
        if by in (SortBy.TYPE, SortBy.TYPE_DATE):
            category = rules.category_for(entry.name)
            if category is None:
                plan.skipped.append((entry, "no matching rule"))
                continue
            parts.extend(PurePosixPath(category).parts)
        if by in (SortBy.DATE, SortBy.TYPE_DATE):
            parts.extend(_date_parts(entry, rules.date_format))

        folder = root.joinpath(*parts)
        if _blocked_by_file(root, folder):
            plan.skipped.append((entry, f"a file is in the way of folder '{_rel(root, folder)}'"))
            continue

        dst = unique_path(folder / entry.name, taken)
        # Defence in depth: never plan a move outside the target folder.
        if not dst.resolve().is_relative_to(root.resolve()):
            plan.skipped.append((entry, "destination outside target folder"))
            continue
        taken.add(str(dst).lower())
        plan.moves.append(Move(entry, dst))

    return plan


# ---------------------------------------------------------------- undo log


def _append_log(log_path: Path, record: dict[str, str]) -> None:
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def read_log(root: Path) -> list[dict[str, str]]:
    log_path = root / UNDO_LOG_NAME
    if not log_path.exists():
        return []
    records = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _write_log(root: Path, records: list[dict[str, str]]) -> None:
    log_path = root / UNDO_LOG_NAME
    tmp = log_path.with_name(log_path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    os.replace(tmp, log_path)  # replaces only our own log file


# ---------------------------------------------------------------- applying


def apply_plan(plan: Plan) -> ApplyResult:
    """Carry out ``plan``. Each move is logged (and fsynced) right after it
    happens, so the undo log stays correct even if the run is interrupted."""
    root = plan.root
    log_path = root / UNDO_LOG_NAME
    run_id = f"{datetime.now():%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    result = ApplyResult(run_id=run_id)

    for move in plan.moves:
        try:
            folder = move.dst.parent
            missing: list[Path] = []
            current = folder
            while current != root and not current.exists():
                missing.append(current)
                current = current.parent
            folder.mkdir(parents=True, exist_ok=True)
            for created in reversed(missing):
                _append_log(log_path, {"run": run_id, "op": "mkdir", "path": _rel(root, created)})

            dst = unique_path(move.dst)  # re-check: something may have appeared since planning
            _move_no_overwrite(move.src, dst)
            _append_log(
                log_path,
                {"run": run_id, "op": "move", "src": _rel(root, move.src), "dst": _rel(root, dst)},
            )
            result.moved.append(Move(move.src, dst))
        except OSError as exc:
            result.errors.append((move, str(exc)))

    return result


# ---------------------------------------------------------------- undo


@dataclass
class UndoPlan:
    root: Path
    run_id: str | None
    moves: list[Move] = field(default_factory=list)  # dst -> src, already reversed
    missing: list[Path] = field(default_factory=list)  # moved files no longer present
    created_dirs: list[Path] = field(default_factory=list)


def build_undo_plan(root: Path) -> UndoPlan:
    records = read_log(root)
    if not records:
        return UndoPlan(root=root, run_id=None)
    run_id = records[-1]["run"]
    plan = UndoPlan(root=root, run_id=run_id)
    taken: set[str] = set()
    for rec in reversed([r for r in records if r["run"] == run_id]):
        if rec["op"] == "mkdir":
            plan.created_dirs.append(root / rec["path"])
            continue
        current = root / rec["dst"]
        original = root / rec["src"]
        if not current.exists():
            plan.missing.append(current)
            continue
        target = unique_path(original, taken)  # never overwrite whatever is there now
        taken.add(str(target).lower())
        plan.moves.append(Move(current, target))
    return plan


@dataclass
class UndoResult:
    restored: list[Move] = field(default_factory=list)
    errors: list[tuple[Move, str]] = field(default_factory=list)
    removed_dirs: list[Path] = field(default_factory=list)


def apply_undo(plan: UndoPlan) -> UndoResult:
    """Move files back, remove folders this run created if they are now empty,
    and drop the run from the log (keeping any moves that failed)."""
    result = UndoResult()
    if plan.run_id is None:
        return result
    root = plan.root
    failed: set[str] = set()

    for move in plan.moves:
        try:
            _move_no_overwrite(move.src, unique_path(move.dst))
            result.restored.append(move)
        except OSError as exc:
            result.errors.append((move, str(exc)))
            failed.add(_rel(root, move.src))

    # Deepest first. os.rmdir only removes empty folders, so nothing else is lost.
    for folder in sorted(plan.created_dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            os.rmdir(folder)
            result.removed_dirs.append(folder)
        except OSError:
            pass  # not empty (user added files) or already gone: leave it

    kept = [
        r
        for r in read_log(root)
        if r["run"] != plan.run_id or (r["op"] == "move" and r["dst"] in failed)
    ]
    _write_log(root, kept)  # an empty log simply means "nothing to undo"
    return result
