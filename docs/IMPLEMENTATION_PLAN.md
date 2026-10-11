# PrecutTool – Implementation Plan & Acceptance Gates

**Target:** Incremental modernization of the existing locally running application into PrecutTool. The source audit, recoverable baseline import, and local-data preservation checks are complete; continue from `docs/PROGRESS.md` and the open gates below. Do not repeat migration or modify the original installation as part of further work.

**Rules:** Commit in small testable increments; preserve baseline export and projects; no silent changes to existing project data. Work on feature branches/PRs where practical. A green build alone is not proof of feature completion.

## Phase 0 — Inventory, baseline, backups, source migration (COMPLETE)

- Locate actual local application source directory, runtime/backend, frontend, scripts, configs, database and VEGAS export flow.
- Do not assume source lives in this repository yet. Verify which existing local folder/app is authoritative. **Ask for location only if it genuinely cannot be discovered.**
- Run/read app baseline. Record current UI screens, event extraction mechanics, metadata and current import/export formats.
- Gather baseline fixtures including user-approved/available test videos and existing project files; never commit private footage, secret tokens or large videos to public GitHub.
- Document installed VEGAS version and working steps; make one end-to-end baseline sample export and record result.
- Record all current features (even unmentioned), UX screens, directory paths and persistence schemas; make `docs/BASELINE_AUDIT.md`.
- Back up existing project storage and copy old app assets safely before renaming; include rollback commands and dry-run data conversion report.
- Migrate code to `denkz0ne/PrecutTool`, preserve credits/license/commit history if legally/practically possible, set clean `.gitignore` for media/cache/DB/secrets/logs/releases, and document README run/build instructions.
- Baseline tests and smoke checks recorded; *do not start redesign until this milestone is complete*.

**Gate P0 (verified):** The original app remains untouched; migrated source runs from the repo using a separate SQLite backup; app/media endpoints and a rendered frame were verified; local VEGAS Pro 21 baseline export was recorded; source hashes, baseline compatibility, backup and rollback evidence are in `docs/BASELINE_AUDIT.md` and `docs/PROGRESS.md`.

## Phase 1 — Data model, taxonomy & detector unit tests

- Define stable event occurrences separate from clips; migrate from existing fields without destructive drop.
- Implement classification atomicity: `kill`, `headshot`, `no_scope`, `death`, `first_blood`; ignore `bot_kill`, `assist`, but do not suppress simultaneous real events.
- Decouple observations/classification/temporal de-duping/window composition; retain debug trace option.
- Add representative false-positive fixtures. Recognize two distinct kills nearby.
- Deterministic interval-union composer; preserve all occurrence markers in merged clip (including transitive merge).
- Store detector version/config and provenance; use appropriate timestamp precision/media timebase.
- Add practical inspector and simple detection test CLI/test harness.

**Gate P1:** Synthetic and real fixture tests pass; detector ignores bot/assist alone; real kill coexists; multiple kill timestamps preserved in merged clip; no regression in old projects.

## Phase 2 — Incremental scan + asynchronous detection + redetect safe default

- Implement scan idempotency and per-file worker queue; new videos auto analyzed during *manual* scan.
- Distinguish NEW/DRAFT/DONE from QUEUED/ANALYZING/READY/FAILED.
- Support first completed video review while later detection running.
- Add pause/cancel/retry/error progress. Mark modified file; do not re-detect known/edited files automatically.
- Replace button with `Redetect` for detected media; show delta/proposal with preserve-user-edits behavior. Detailed policy stays open for later decision.
- Ensure videos not fully copied/written are deferred.

**Gate P2:** Repeated scan adds zero duplicates; first processed file can be reviewed immediately; redetect never silently destroys edits.

## Phase 3 — Review redesign + keyboard first UX

- Implement left sidebar and active-project context without deleting functionality.
- Review: file queue, player with precise timeline & visual markers, clip list and inspector together.
- Create/draft/done/unDONE workflow; click unDONE → DRAFT; maintain position and filters.
- Inline edit event timestamps and clip trims, names/tags, Candidate/Selected/Used, basic undo/autosave.
- Thumbnail performance and missing-media recovery.

**Gate P3:** Full manual review of 3+ videos without losing context; status transitions + restart persistence verified.

## Phase 4 — Export screen + VEGAS settings & precise markers

- Keep original exporter intact behind adapter; add capability check.
- Add full selectable cross-video clip table, thumbnails, names, tags, event chips/times, statuses, filters.
- Batch selection ≠ Selected persistent status; statuses Used only on successful job, manually reversible.
- Support presets and global/project/batch overrides.
- Verify available VEGAS marker/region/clip naming API in installed VEGAS; if current interchange cannot represent desired markers, add tested script/helper rather than invent undocumented fields.
- Add preflight, clear result UI, repeat-export guard and export history.
- Include explicit clip-source offsets / individual event markers for every composed clip.

**Gate P4:** In real VEGAS, 2 overlapping kills + HS from 1 clip give 3 correctly timed event markers; batch Used behavior reliable and manual rollback possible.

## Phase 5 — Project Final Renders

- Associate Vegas project folder `.veg` and render candidates without requiring any filename pattern.
- Add validation that excludes current source inputs, imported clips and partial outputs. User can confirm ambiguous files.
- Multiple finished videos per project, featured at project page top with media thumbnails and playback in semi-fullscreen.
- Open file/folder; metadata; robust missing/moved render handling.
- Never import final renders into detection pipeline by default.

**Gate P5:** Two arbitrary named renders appear automatically, play and remain on restart, while raw project input detection stays unchanged.

## Phase 6 — Settings, statistics, diagnostics, polish

- Build sidebar Settings, global + project + export-time inheritance, reset/default profile, add extensive VEGAS export options actually supported by adapter.
- Gather diagnostics (detector/debug profiles, last failures, logs, media info, app build, data migration state), statistics, safe cache clearing.
- Performance, virtualization, hotkeys, persistent layouts, display scale, small window and long-running batch validation.
- Collect usability feedback from end-to-end hands-on review and remove redundant clicks.

**Gate P6:** Common workflow requires minimal context changes, no settings buried in per-video screen, all UI control actions are functional.

## Phase 7 — Windows desktop EXE & release process

- Analyze current stack and decide Electron (default candidate) vs Tauri with documented tradeoffs.
- Bundle frontend and backend/media workers securely; package license-compatible media tools, handle native IPC/loopback security.
- Build Windows installer and preferably portable EXE.
- Verify no browser tab or separate terminal required; test clean Windows profile/machine, no dev dependencies, media preview, persisted data, Vegas integration, shutdown, error logging and upgrades.
- Preserve old project data and offer safe app-data migration; document uninstall/update/repair.
- For the owner's personal-use build, run `npm run build:win` locally and keep EXEs plus SHA-256 manifest on the owner's machine. Do not create a public GitHub release or upload application binaries.

**Gate P7:** Fully usable PrecutTool EXE, can resume existing project and roundtrip a clip with markers to VEGAS on user system.

## Phase 8 — Post-release optional features (NOT blocking P7)

- **Issue #11: BlockFront match-to-video pairing.** Schedule after the first stable Windows release. Fetch and cache recent matches only when detection starts or the user requests Sync; keep UUID configurable, compare UTC intervals with explicit confidence and user confirmation, and preserve cached/confirmed associations during API outages or history expiry. Keep this independent of detection results and VEGAS export.
- **Issue #9: Social publishing - CANCELLED by the owner on 2026-10-11.** Remove local publication preparation and all Instagram/YouTube commands and API routes. No future IG/YT, scheduler, caption/cover or social metadata integration remains planned. Preserve historical `publish_draft:*` settings without migration or erasure. Final-render discovery, confirmation, thumbnails and playback remain supported.

---

## Suggested agent commit conventions

- `chore: audit and import legacy source`
- `test: add detector and marker fixtures`
- `feat: separate event occurrences from clip ranges`
- `feat: auto analyze new media on manual folder scan`
- `feat(ui): simplify project and review workflows`
- `feat(export): add Vegas presets and event markers`
- `feat(finals): recognize linked Vegas renders`
- `feat(settings): centralize defaults and diagnostics`
- `build(windows): package standalone PrecutTool executable`

Use code review and passing tests before merging high-risk schema/export/packaging changes.

## Test data policy

Keep large recordings, proprietary game footage, local `.veg` projects, secrets, application DB and rendered outputs **outside the repository**, regardless of its visibility. Prefer tiny generated test data for algorithm tests. When sample frames from gameplay are truly necessary, obtain user approval and anonymize names and sensitive overlays. `.gitignore` must exclude local DBs, renders and cache.

## Progress ledger to maintain

Maintain `docs/PROGRESS.md` with a table:

| Phase | State | Evidence | Remaining blockers |
| --- | --- | --- | --- |
| 0 audit/migration | COMPLETE | BASELINE_AUDIT.md / issue #1 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 1 detection | COMPLETE | Detector fixtures / issues #2 and #21 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 2 scan/redetect | COMPLETE | Durable queue / issue #3 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 3 UI review | COMPLETE | Packaged UI gates / issues #4, #16, #20 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 4 VEGAS export | COMPLETE | Real VEGAS Pro 21 acceptance / issue #5 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 5 final renders | COMPLETE | Final-render stability/media tests / issue #6 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 6 settings/diagnostics | COMPLETE | Settings/restore regressions / issue #7 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 7 Windows EXE | COMPLETE | Local installer and portable / issue #8 | See PROGRESS.md and ISSUE_ACCEPTANCE_AUDIT.md for accepted supported scope |
| 8 social publishing | CANCELLED | Owner decision 2026-10-11 | Retired scope; no future IG/YT integration |

**Definition of done for each phase:** feature implemented + regression checks + behavior observed in running app + docs updated. Do not mark "complete" simply because code was written.
