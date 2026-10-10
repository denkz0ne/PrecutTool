# Baseline audit: imported PrecutTool source

Audit date: 2026-10-09
Status: source inventory and copy complete; live-runtime and VEGAS acceptance remain open.

## Source and runtime

- The authoritative legacy source was found outside this repository and remains untouched.
- The local source directory is not a Git checkout, so its original commit history is unavailable.
- The app is Python 3.12 with the `bf_highlight` package, FastAPI/Uvicorn HTTP server, and a Jinja-rendered single-page HTML interface. Detection and export are Python modules; VEGAS integration uses a C# script launched by the Python bridge.
- This repository now contains 38 source, test, and script files (220,590 bytes) copied as a baseline on `chore/import-legacy-source`. `docs/LEGACY_SOURCE_SHA256.txt` records hashes for the imported files. The old design and implementation documents are preserved in `docs/legacy/`.
- Legacy import paths and the old project name remain intact for compatibility. Renaming them is a later, incremental change.

## UI and behavior observed

The last available browser page showed a three-column review screen: Media Library, video player and timeline, and Inspector. It included project selection, Videos/Clips views, draft/candidate/selected/used filters, clip editing, detection controls, project settings, and individual and batch VEGAS export actions. The media pane showed 35 videos and 57 clips for the active project at that time; the database totals below cover all projects.

The persisted keyboard handlers include Space for play/pause; Enter to save; Delete to remove the active clip; arrow-key seeking with hold handling; A/S one-second movement; Q/W frame movement; X/C clip boundaries; N to add a clip; and P to set the active clip to selected.

The original local HTTP server was not responding during this audit. The migrated source was then started from this branch using an SQLite backup in the ignored `data/` folder. The page returned HTTP 200, its media API returned byte-range HTTP 206, and a video frame rendered. The cloned server was stopped after verification. The user's live database was not opened by the migrated app.

## Data and outputs (read-only inventory)

SQLite contained 3 projects, 123 video records, 222 clip records, 324 event records, and 100 retained activity entries. Clip states were 103 draft, 1 candidate, 54 selected, and 64 used. Video states were 32 new and 91 done. These counts are the legacy baseline, not migration output.

Detection logs from 2026-10-08 show the last queued batch completed on three 2304×1440 H.264 recordings, yielding 4, 3, and 2 proposed clips. Detection quality on those clips has not been independently reviewed here.

The last observed project export produced a VEGAS project and an MP4 render. VEGAS Pro 21 opened the latest exported project through its existing `ValidateVegas.cs` script and generated a snapshot at two seconds; the script reported `Complete`. The snapshot shows the vertical blurred background and sharp center crop. This verifies project opening and frame rendering, but exact event-marker placement and full timeline playback still need separate acceptance.

Baseline tests on the original source passed: `py -3.12 -m pytest -q` → 47 passed, 104 subtests passed.

## Preservation checklist for later migration work

- Preserve all three existing projects, source-file identities, and project-level source/export settings.
- Preserve video metadata, review states, clip boundaries, names, tags, notes, event timestamps, and export history.
- Preserve manual clip editing, candidate/selected/used status controls, keyboard editing, folder browsing, safe video deletion, and scan/detection queue behavior.
- Preserve the working VEGAS bridge and its media preparation path until a replacement passes real VEGAS 21 acceptance.
- Keep recordings, generated media, local settings, SQLite files, logs, and `.veg` files outside the repository, including while it is private.

## Migration and rollback

The original app directory and its data were not moved or modified. To roll back the repository source migration, check out the prior `main` branch or remove the `chore/import-legacy-source` branch. No database schema or user project migration has been performed. A sanitized `config/pipeline.example.yaml` is provided; local `config/pipeline.yaml` is ignored and must be created on the user's machine.

## Open baseline discrepancies

- The export screen reported that two clips were marked `used` after the latest successful export. Preserve this observed behavior during source migration; reconcile it with the carried-forward request to pause automatic `used` marking before changing export behavior.
- The P0 gate is not complete until the app runs from the migrated source and the baseline VEGAS project is visibly verified in VEGAS Pro 21.
