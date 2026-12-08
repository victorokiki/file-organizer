# file-organizer

A command-line tool that sorts the files in a folder into sub-folders **by type** (configurable YAML rules), **by date**, or both. It is built to be safe on real data:

- **Dry run by default.** It prints the plan and changes nothing; `--apply` is needed to move files.
- **Never deletes or overwrites.** On a name clash the incoming file is renamed `name (1).ext`, `name (2).ext`, ...
- **Undo log + `undo` command.** Each move is appended (and fsynced) to `.file-organizer-undo.jsonl` in the target folder as it happens. `undo` reverses the most recent run, and is a dry run too until `--apply`.
- **Leaves alone:** hidden files (dot-files and Windows *hidden* attribute), system files (Windows *system* attribute, `desktop.ini`, `Thumbs.db`, `.DS_Store`), sub-folders, symlinks, and unfinished downloads (`.crdownload`, `.part`, ...).
- **Refuses to run on** a drive root (`C:\`, `/`), the Windows folder or anything inside it, or your home folder itself (a sub-folder such as a specific downloads folder is fine).

Only the top level of the target folder is sorted. Existing sub-folders are not descended into.

## Install (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

This installs a `file-organizer` command in the virtual environment (`python -m file_organizer` also works).

## Usage

```text
file-organizer sort PATH [--by type|date|type-date] [--rules RULES.yaml] [--apply]
file-organizer undo PATH [--apply]
```

| `--by` | Result |
| --- | --- |
| `type` (default) | `Documents/report.pdf`, `Images/photo.jpg`, `Other/...` |
| `date` | `2026-11/report.pdf` (from the file's modification time) |
| `type-date` | `Documents/2026-11/report.pdf` |

Exit codes: `0` success, `1` some moves failed (others completed and are logged), `2` refused (unsafe folder or invalid rules).

## Rules file

Without `--rules`, built-in rules are used. They are the same as [`rules.example.yaml`](rules.example.yaml):

```yaml
categories:            # folder name -> extensions (case-insensitive; longest match wins, so .tar.gz beats .gz)
  Images: [.jpg, .jpeg, .png, .gif, .bmp, .webp, .heic, .svg, .tif, .tiff]
  Documents: [.pdf, .doc, .docx, .odt, .rtf, .txt, .md]
  CAD: [.dwg, .dxf, .step, .stp, .iges, .igs, .stl, .sldprt, .sldasm]
  # ...
other: Other           # folder for unmatched files; null = leave them where they are
date_format: "%Y-%m"   # strftime pattern for --by date; "/" makes nested folders, e.g. "%Y/%m"
skip_extensions: [.part, .crdownload, .download, .tmp, .partial]
```

Folder names in the rules must be relative and stay inside the target folder (`../x`, `C:/x` and `/x` are rejected).

## Example (real output)

Produced by `tests/test_demo.py`, which builds a sample folder **inside pytest's `tmp_path`** and runs the CLI against it (`python -m pytest tests/test_demo.py -s`). The temporary folder path is shortened to `<tmp>`.

```text
$ file-organizer sort <tmp>/inbox
DRY RUN - nothing will be moved. Re-run with --apply to do it.
Folder: <tmp>\inbox  (sort by type)
  bracket.STEP           ->  CAD\bracket.STEP
  chiller-schedule.xlsx  ->  Spreadsheets\chiller-schedule.xlsx
  notes.txt              ->  Documents\notes (1).txt
  pump-curve.pdf         ->  Documents\pump-curve.pdf
  readings.csv           ->  Spreadsheets\readings.csv
  setup.exe              ->  Installers\setup.exe
  site-photo.JPG         ->  Images\site-photo.JPG
Skipped:
  .hidden-config  (hidden or system file)
  desktop.ini  (hidden or system file)
  Documents  (folder)
  large-file.iso.crdownload  (temporary or incomplete file)
  Old projects  (folder)
Plan: 7 to move, 5 skipped.

$ file-organizer sort <tmp>/inbox --apply
Folder: <tmp>\inbox  (sort by type)
  bracket.STEP           ->  CAD\bracket.STEP
  chiller-schedule.xlsx  ->  Spreadsheets\chiller-schedule.xlsx
  notes.txt              ->  Documents\notes (1).txt
  pump-curve.pdf         ->  Documents\pump-curve.pdf
  readings.csv           ->  Spreadsheets\readings.csv
  setup.exe              ->  Installers\setup.exe
  site-photo.JPG         ->  Images\site-photo.JPG
Skipped:
  .hidden-config  (hidden or system file)
  desktop.ini  (hidden or system file)
  Documents  (folder)
  large-file.iso.crdownload  (temporary or incomplete file)
  Old projects  (folder)
Plan: 7 to move, 5 skipped.
Moved 7 file(s). Undo log: <tmp>\inbox\.file-organizer-undo.jsonl
To reverse: file-organizer undo "<tmp>\inbox" --apply

Files after sorting:
  .file-organizer-undo.jsonl
  .hidden-config
  CAD/bracket.STEP
  Documents/notes (1).txt
  Documents/notes.txt
  Documents/pump-curve.pdf
  Images/site-photo.JPG
  Installers/setup.exe
  Spreadsheets/chiller-schedule.xlsx
  Spreadsheets/readings.csv
  desktop.ini
  large-file.iso.crdownload

$ file-organizer undo <tmp>/inbox
DRY RUN - nothing will be moved. Re-run with --apply to do it.
Undo run 20261208T035750-7c3d73 in <tmp>\inbox
  Images\site-photo.JPG  ->  site-photo.JPG
  Installers\setup.exe  ->  setup.exe
  Spreadsheets\readings.csv  ->  readings.csv
  Documents\pump-curve.pdf  ->  pump-curve.pdf
  Documents\notes (1).txt  ->  notes.txt
  Spreadsheets\chiller-schedule.xlsx  ->  chiller-schedule.xlsx
  CAD\bracket.STEP  ->  bracket.STEP
Plan: 7 to restore, 0 missing.

$ file-organizer undo <tmp>/inbox --apply
Undo run 20261208T035750-7c3d73 in <tmp>\inbox
  Images\site-photo.JPG  ->  site-photo.JPG
  Installers\setup.exe  ->  setup.exe
  Spreadsheets\readings.csv  ->  readings.csv
  Documents\pump-curve.pdf  ->  pump-curve.pdf
  Documents\notes (1).txt  ->  notes.txt
  Spreadsheets\chiller-schedule.xlsx  ->  chiller-schedule.xlsx
  CAD\bracket.STEP  ->  bracket.STEP
Plan: 7 to restore, 0 missing.
Restored 7 file(s); removed 4 empty folder(s).

Files after undo:
  .file-organizer-undo.jsonl
  .hidden-config
  Documents/notes.txt
  bracket.STEP
  chiller-schedule.xlsx
  desktop.ini
  large-file.iso.crdownload
  notes.txt
  pump-curve.pdf
  readings.csv
  setup.exe
  site-photo.JPG
```

Points to notice: `notes.txt` clashed with an existing `Documents/notes.txt`, so it became `notes (1).txt` and the original was not touched; the hidden file, `desktop.ini`, the unfinished download and the existing folders were skipped; undo put everything back and removed only the four folders the run had created (the pre-existing `Documents` folder stayed).

## Tests

```text
$ .venv\Scripts\python -m pytest
.......s.......................................................          [100%]
62 passed, 1 skipped in 0.61s
```

All tests work only inside pytest's `tmp_path`. An autouse fixture in `tests/conftest.py` wraps `os.rename`, `os.replace` and `os.rmdir` and fails any test that would touch a path outside `tmp_path`. Refusal tests for the home and Windows folders point those locations at directories inside `tmp_path`; the drive-root test only inspects the path. The skipped test needs permission to create symlinks, which Windows grants only with Developer Mode or admin rights.

Covered: type/date/type-date planning, longest-extension matching, rule validation, hidden/system/temp/folder/symlink skipping, Windows hidden and system attributes, clash renaming (including a clash that appears between planning and applying), no file ever lost, undo (full restore, not overwriting a newer file, keeping folders the user added files to, missing files, several runs), and the CLI (dry-run default, apply, undo, refusals, bad rules).

## Design

- `safety.py`: target-folder guard and hidden/system detection.
- `rules.py`: YAML loading and validation.
- `organizer.py`: `build_plan` (read-only), `apply_plan`, `build_undo_plan`, `apply_undo`.
- `cli.py`: argparse front end; prints plans and results.

Moves use `os.rename` inside one folder tree. On Windows `os.rename` refuses to replace an existing file; on POSIX the code checks for an existing file first. Undo removes a folder only if this run created it and it is empty (`os.rmdir` cannot remove a non-empty folder).

## Limitations

- On POSIX there is a small window between the existence check and the rename in which another process could create the same file name. Windows does not have this gap.
- The undo log lives in the target folder. If you delete it, that run cannot be undone automatically.
- Date sorting uses modification time, not photo EXIF dates.

## Licence

Code: MIT, see [LICENSE](LICENSE).
