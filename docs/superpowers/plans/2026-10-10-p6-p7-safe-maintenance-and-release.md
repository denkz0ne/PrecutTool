# P6 Data Safety, Usability, and P7 Windows Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the remaining P6 gates and ship a verified local-only Windows 0.4.0 installer and portable EXE without losing the owner's data.

**Architecture:** Keep Chromium cache clearing in a narrowly allowlisted Electron main-process helper. Implement SQLite restore as an offline Python maintenance operation coordinated by the existing authenticated Electron sidecar; validate and migrate an isolated source copy, preserve a verified rollback snapshot, atomically replace, and restart-check before success. Finish P6 with a compact overlay-drawer layout, shortcut help/focus safety, and virtualized media/clip lists, then build and validate the local Windows artifacts.

**Tech Stack:** Python 3.12, SQLite, FastAPI/Uvicorn, Electron 44, Node.js built-in test runner, pytest, Windows PowerShell, VEGAS Pro 21.

**Spec:** `docs/superpowers/specs/2026-10-10-safe-cache-and-database-restore-design.md`

## Global Constraints

- The repository stays private; no PrecutTool product license is added and no application binaries are uploaded to GitHub.
- The Windows minimum supported window remains 960 × 640 CSS pixels.
- Cache deletion is restricted to `Cache`, `Code Cache`, `GPUCache`, `GrShaderCache`, `ShaderCache`, and `GPUPersistentCache` directly beneath Electron `userData`.
- Never modify source recordings, `.veg` files, exports, `pipeline.yaml`, Local Storage, or existing backups during cache clear or restore.
- Restore actions run only on isolated synthetic profiles for acceptance; no owner's active database or original media/projects are used.
- Database restore must reject newer unsupported schema versions, migrate only a temporary copy of an older supported backup, and preserve a verified pre-restore snapshot for rollback.
- No release assets or public GitHub release are created; local outputs stay under ignored `dist/` with a SHA-256 manifest.

## Review Focus

- A symlink/reparse point or path traversal must never let cache cleanup leave the Electron profile; test an escape target and assert its sentinel survives.
- A source backup equal to the active DB, invalid SQLite file, unknown schema, or future schema must fail before the active DB changes; assert active row counts and hash are unchanged.
- A failed DB replacement or failed first restart must restore the verified pre-restore snapshot and leave recoverable files if rollback itself fails.
- A database in WAL mode must not have committed state lost or replay stale sidecars over restored state; test source and destination WAL cases.
- Keyboard focus in an interactive control must preserve native activation and text editing; test shortcuts with body focus and every excluded control type.

---

### Task 0: Record the baseline preservation checklist

**Files:**
- Create: `docs/P6_P7_PRESERVATION_CHECKLIST.md`
- Reference: `docs/BASELINE_AUDIT.md`, `docs/PROGRESS.md`

- [x] **Step 1: Write a checklist** of preserved current behavior: project/video/event/clip/settings rows, active-project restore, detection queue/errors, media/export references, export history and markers, cache data exclusions, existing backup retention, and 0.3.0 upgrade preservation.
- [x] **Step 2: Cross-check each entry** against baseline audit and current acceptance evidence; label any item not previously exercised as a required synthetic-profile acceptance check.
- [x] **Step 3: Commit** `docs: record P6 and P7 preservation checklist` before product code changes.

### Task 1: Version and validate database schemas

**Files:**
- Modify: `src/bf_highlight/db.py`
- Create: `tests/test_schema_version.py`

**Interfaces:**
- Add `SCHEMA_VERSION: int` and set `PRAGMA user_version` only after successful migrations.
- `migrate(conn)` upgrades version 0 (legacy current schemas) to the current version and rejects newer versions before applying schema changes.

- [x] **Step 1: Write failing tests** for a new DB receiving current `user_version`, existing unversioned schema migrating without losing projects/videos/clips/settings, and a future version being rejected without schema mutation.
- [x] **Step 2: Run** `py -3.12 -m pytest tests/test_schema_version.py -q`; confirm failures are due to absent versioning/future-version rejection.
- [x] **Step 3: Implement version checks and the initial version-0-to-current migration** in `src/bf_highlight/db.py`; preserve additive migration behavior.
- [x] **Step 4: Run** the focused test and `py -3.12 -m pytest tests/test_migration.py tests/test_settings.py -q`; all pass.
- [x] **Step 5: Update `docs/PROGRESS.md` with the migration and regression evidence, then commit** `feat(db): record and validate SQLite schema version`.

### Task 2: Implement offline database restore and rollback

**Files:**
- Create: `src/bf_highlight/restore.py`
- Modify: `src/bf_highlight/cli.py`
- Test: `tests/test_restore.py`

**Interfaces:**
- `validate_restore_source(source_path: Path, active_path: Path) -> Path` returns an isolated, verified, migrated temporary DB; it never writes to `source_path` or `active_path`.
- `restore_database(active_path: Path, source_path: Path, backup_directory: Path) -> RestoreResult` records the snapshot and sidecar quarantine paths for caller-controlled startup rollback and preserves `app_settings` rows from the active snapshot while restoring project-level settings from the selected source.
- `rollback_database(active_path: Path, snapshot_path: Path, quarantined_sidecars: Sequence[Path]) -> Sequence[Path]` atomically restores the snapshot and keeps sidecars detached for recovery.
- `finalize_restore(active_path: Path, quarantined_sidecars: Sequence[Path]) -> None` deletes only generated, in-profile WAL/SHM quarantines after startup health succeeds.
- CLI adds `restore-db`, `rollback-db`, and `finalize-db-restore` maintenance commands with machine-readable JSON success output and nonzero failure exit codes.

- [x] **Step 1: Write failing tests** for valid restore preserving project/video/clip/settings rows, source immutability, invalid/non-PrecutTool/newer-schema rejection, source-equals-active rejection, verified snapshot creation, atomic replace failure, sidecar quarantine, rollback, and rollback failure retaining all artifacts.
- [x] **Step 2: Run** `py -3.12 -m pytest tests/test_restore.py -q`; confirm feature-specific failures.
- [x] **Step 3: Implement** read-only inspection plus backup-API copy to a same-directory temporary DB, migration/verification only on that copy, online snapshot of active DB, atomic replacement, and reversible sidecar quarantine.
- [x] **Step 4: Run** restore and existing backup/migration tests; all pass and every failure leaves active/source DB bytes or row contents unchanged except after successful restore.
- [x] **Step 5: Update `docs/PROGRESS.md` with restore helper coverage, then commit** `feat(db): add verified offline restore and rollback`.

### Task 3: Coordinate restore through the desktop shell

**Files:**
- Modify: `src/bf_highlight/cli.py`, `src/bf_highlight/review/app.py`
- Modify: `electron/main.cjs`, `electron/preload.cjs`
- Modify: `tests/test_settings.py`, `tests/electron_migration.test.cjs`
- Test: `tests/test_restore.py`

**Interfaces:**
- Add authenticated `GET /api/system/restore-preflight` returning only `{ready: boolean, reasons: string[]}`; it is ready only when detection/export work is idle and active DB connections can drain.
- Add authenticated `POST /api/system/shutdown-for-restore`; after its response, Uvicorn closes cleanly and exits.
- Preload exposes only `restoreDatabase(): Promise<RestoreUiResult>`; Electron main owns the file picker/confirmation, calls preflight, shuts down and waits for the sidecar, runs the offline CLI, restarts/checks the sidecar, and invokes rollback/restart on failure.
- Restore remains disabled/rejected while jobs are active; cancelled dialogs do nothing.

- [x] **Step 1: Write failing tests** for authenticated preflight, active-job blocking, graceful shutdown signaling, narrow preload API surface, restore cancellation, and restart-failure rollback orchestration.
- [x] **Step 2: Run** focused suites; feature tests were observed failing before route, UI, IPC, and coordinator implementation.
- [x] **Step 3: Implement** the preflight/shutdown contract and main-process orchestration without an unauthenticated path-based restore endpoint.
- [x] **Step 4: Run** full `py -3.12 -m pytest -q` (137 passed, 159 subtests passed), restore/settings/template focused suites, Node coordination tests (7 passed), and JS syntax checks.
- [x] **Step 5: Update `docs/PROGRESS.md` and `docs/OPEN_DECISIONS.md`, then commit** `feat(desktop): add safe restore and cache maintenance`.

### Task 4: Clear only confirmed Chromium cache

**Files:**
- Create: `electron/maintenance.cjs`
- Modify: `electron/main.cjs`, `electron/preload.cjs`, `src/bf_highlight/review/templates/index.html`
- Test: `tests/electron_maintenance.test.cjs`, `tests/test_review_template.py`

**Interfaces:**
- `clearChromiumCache(profilePath: string, clearSessionCache: () => Promise<void>): Promise<{cleared: string[], failed: string[]}>` targets only the six exact direct-child names in the spec.
- Preload exposes `clearTemporaryCache(): Promise<CacheClearResult>`; main displays a confirmation and calls Electron's session cache clear plus the allowlisted filesystem helper.

- [x] **Step 1: Write failing tests** for each allowlisted directory, absent directories, blocked deletion, symlink escape, and sentinel preservation in database/config/Local Storage/backups/media/`.veg` siblings.
- [x] **Step 2: Run** `node --test tests/electron_maintenance.test.cjs`; missing helper failed before implementation.
- [x] **Step 3: Implement** exact child-path checks, symlink rejection, per-target result reporting, and confirmed Settings UI action.
- [x] **Step 4: Run** Electron maintenance tests (3 passed), desktop preload tests, and focused template tests (3 passed).
- [x] **Step 5: Update `docs/PROGRESS.md`, then commit** `feat(desktop): add safe restore and cache maintenance`.

### Task 5: Make the minimum supported window usable

**Files:**
- Modify: `src/bf_highlight/review/templates/index.html`
- Test: `tests/test_review_template.py`

**Interfaces:**
- Add compact-mode classes for the Media and Inspector drawers; at ≤1278 CSS px, keep only the 68 px rail and flexible work area in the grid, show at most one overlay drawer, and preserve Project/Settings modes.
- Keep current four-column layout above 1278 CSS px and Electron minimum at 960 × 640.

- [x] **Step 1: Write template assertions** for compact breakpoint and mutually exclusive drawers.
- [x] **Step 2: Run** focused template suite; the new assertions pass.
- [x] **Step 3: Implement** compact CSS, accessible rail toggles, Escape closure, and preserved Project/Settings views.
- [x] **Step 4: Run** packaged visual acceptance at 960 × 640, 1278 × 800, and 1440 × 920; document/body widths matched each viewport with no horizontal overflow, and the compact drawers switched exclusively.
- [x] **Step 5: Update `docs/PROGRESS.md`, then commit** `fix(ui): compact layout and virtualize review lists`.

### Task 6: Document and protect keyboard shortcuts

**Files:**
- Modify: `src/bf_highlight/review/templates/index.html`
- Test: `tests/test_review_template.py`

**Interfaces:**
- Keep existing shortcuts; show a concise, reachable shortcut reference in Settings/Help.
- Global handling ignores `INPUT`, `SELECT`, `TEXTAREA`, contenteditable, `BUTTON`, and `A` targets while preserving control-native Enter/Space behavior.

- [x] **Step 1: Add coverage** for shortcut help, button/link/text focus exclusion, and modifier guards.
- [x] **Step 2: Run** focused template tests successfully.
- [x] **Step 3: Implement** shortcut help and target/modifier guards without changing shortcut meanings.
- [x] **Step 4: Run** packaged UI keyboard acceptance covering playback, frame/second seeking, boundary edits, clip creation, selection, save, delete, excluded controls, and modified keys. Synthetic key mapping exercised every documented shortcut without mutating media or project records; native control activation remained unprevented.
- [x] **Step 5: Update `docs/PROGRESS.md`, then commit** `fix(ui): compact layout and virtualize review lists`.

### Task 7: Virtualize long video and clip lists

**Files:**
- Create: `src/bf_highlight/review/static/list_virtualizer.js`
- Modify: `src/bf_highlight/review/templates/index.html`
- Test: `tests/test_list_virtualizer.cjs`, `tests/test_review_template.py`

**Interfaces:**
- Export a pure `visibleRange({count, scrollTop, viewportHeight, rowHeight, overscan}) -> {start, end, topSpacer, bottomSpacer}` helper from the virtualizer module.
- Media and Clips renderers mount at most 80 row elements, preserve filtered order, stable selection/export-mark state, and scroll anchoring.

- [x] **Step 1: Write Node tests** for first/last range, empty lists, partial rows, overscan, and large counts; add template integration assertions.
- [x] **Step 2: Run** `node --test tests/test_list_virtualizer.cjs`; the pure helper and integration tests pass.
- [x] **Step 3: Implement** pure range calculation and spacer-backed rendering with selection/export state outside recycled DOM rows.
- [x] **Step 4: Run** packaged acceptance with 1,000 synthetic videos and 5,000 clips. At 1440 × 920 the UI mounted 25 video rows and 21 library-clip rows; scroll offsets remained 12,000 px, first indexes advanced to 138/154, and scroll-to-render took 22.1/12 ms in this run. Arrow navigation advanced from row 154 to 155; Ctrl-click export marks and active selection survived filtering. Inspector mounted five rows for the active video.
- [x] **Step 5: Update `docs/PROGRESS.md`, then commit** `fix(ui): compact layout and virtualize review lists`.

### Task 8: Complete P6 and P7 release acceptance

**Files:**
- Modify: `docs/PROGRESS.md`, `docs/OPEN_DECISIONS.md`, `package.json`
- Create/update: `CHANGELOG.md`, ignored `dist/PrecutTool-0.4.0-*`, ignored `dist/SHA256SUMS-0.4.0.txt`

- [x] **Step 1: Run full backend, desktop, and security checks**: `py -3.12 -m pytest` (141 passed, 159 subtests), `npm run test:desktop` (19 passed), and `npm audit --omit=dev` (0 vulnerabilities).
- [x] **Step 2: Verify GitHub PR CI** on final source commit `f3b347e`; run [38032254204](https://github.com/denkz0ne/PrecutTool/actions/runs/38032254204) passed.
- [x] **Step 3: Build local Windows NSIS and portable artifacts** with `npm run build:win`; binaries remain ignored under `dist/` and were not uploaded.
- [x] **Step 4: Acceptance-test isolated profiles** for synthetic database restore/rollback, cache-delete escape/sentinel tests, idle restore blocking, responsive widths, large virtualized lists, Project/Settings navigation, keyboard behavior, fresh NSIS install/uninstall, 0.3.0→0.4.0 NSIS upgrade/schema migration, portable startup, profile preservation, and third-party notices packaging. Existing 0.3.0 VEGAS batch/marker acceptance remains valid because export and marker generation code was unchanged; no user media or `.veg` files were opened.
- [x] **Step 5: Generate and verify SHA-256 manifest** for both local artifacts; both signatures report `NotSigned`.
- [x] **Step 6: Update progress, open decisions and changelog** with exact evidence, limitations, and local-only release status.
- [x] **Step 7: Commit and push source/docs only**, verify PR checks and clean tree, then report local artifact paths, sizes, hashes, and acceptance evidence. Never merge or publish binaries without a separate user instruction.

## Self-review

- **Spec coverage:** Baseline preservation is Task 0; cache targets/safety/result UI are Task 4; restore schema/copy/snapshot/replace/rollback and coordination are Tasks 1–3; compact layout is Task 5; shortcuts are Task 6; virtualization/count/interaction is Task 7; packaged install/upgrade, local-only outputs and progress evidence are Task 8.
- **Step scan:** Each task follows red → verify red → minimal implementation → focused/full verification → commit. Interfaces are named at the first point they are used.
- **Type consistency:** Restore APIs use `Path`, return `RestoreResult`, and rollback consumes the recorded `snapshot_path` and `quarantined_sidecars`; renderer-to-main methods return result objects only.
- **Review focus:** WAL state and future schema are Task 1/2; rollback startup failure is Task 3; filesystem escape is Task 4; focus-native activation is Task 6.
- **Proportion:** Eight tasks separate data integrity, IPC, cache behavior, UI, and release gates so each can be reviewed and tested independently.
