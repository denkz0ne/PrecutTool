# Match Linking and Clip Naming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Archive recent BlockFront matches locally, pair them safely with recordings, and generate new detector clip titles from a configurable Settings pattern.

**Architecture:** Add an isolated HTTP client/matcher, additive SQLite records for match archive and confirmed video association, and extend the existing global settings and review UI. Detection syncs before analysis but catches API errors; the naming formatter is deterministic and only applies during creation of new auto clips.

**Tech Stack:** Python, FastAPI, SQLite, existing HTML/JavaScript review UI, Python unittest.

**Spec:** `docs/superpowers/specs/2026-10-10-match-linking-and-clip-naming-design.md`

## Global Constraints

- Preserve project data, manually edited clip titles, tags, trims and detector proposals.
- Timestamps are stored and compared in UTC; local timezone is for display.
- Never modify, move, rename or re-encode source recordings or VEGAS project files.
- API errors and empty responses preserve the match archive and cannot break event detection or export.
- Keep the repository private and ship local EXE only.

## Review Focus

- API empty/error/malformed responses cannot erase match history — client and persistence tests.
- DST/timezone edges cannot shift candidate matches — UTC parsing/matching tests.
- Multiple candidates or weak recording times cannot silently assign maps — matching and API tests.
- Unknown template tokens and Windows reserved characters cannot produce invalid settings/titles — validation/format tests.
- Redetection cannot overwrite user-edited clip names — persistence tests.

---

### Task 1: Match API client and pure time matcher

**Files:** Create `src/bf_highlight/blockfront_matches.py`; Test `tests/test_blockfront_matches.py`.

- [ ] Test UTC parsing, match interval derivation, overlap padding, confidence gating, and malformed/empty responses.
- [ ] Run focused tests and confirm expected failures.
- [ ] Implement bounded HTTP GET, response validation, UTC parsing, and candidate ranking without DB/UI coupling.
- [ ] Run focused tests.

### Task 2: SQLite archive and additive migration

**Files:** Modify `src/bf_highlight/db.py`; Test `tests/test_match_storage.py`.

- [ ] Test idempotent upsert, preserving archive on empty/error inputs, confirmed association snapshots, and schema migration from v1.
- [ ] Run focused tests and confirm expected failures.
- [ ] Add match archive/sync state/video association tables and helpers; increment schema version safely.
- [ ] Run storage and migration tests.

### Task 3: Configurable, safe title templates

**Files:** Create `src/bf_highlight/clip_naming.py`; Modify `src/bf_highlight/db.py`; Test `tests/test_clip_naming.py` and `tests/test_settings.py`.

- [ ] Test defaults, placeholder whitelist, unknown/malformed tokens, Windows-safe output, empty values and bounded title length.
- [ ] Run focused tests and confirm expected failures.
- [ ] Add settings validation and deterministic formatter.
- [ ] Run focused settings and formatter tests.

### Task 4: Detection sync and association API

**Files:** Modify `src/bf_highlight/review/app.py`; tests `tests/test_match_api.py` and `tests/test_cli_detection.py`.

- [ ] Test manual sync, detection-start sync, local cache preservation on API failure, candidate endpoint and manual confirmation/correction.
- [ ] Run focused tests and confirm expected failures.
- [ ] Wire client, persistence, detection queue, and video association endpoints; API failure becomes visible sync status but detection proceeds.
- [ ] Run focused API and existing detection tests.

### Task 5: New detector clip naming

**Files:** Modify `src/bf_highlight/review/app.py` and detection persistence helper in `src/bf_highlight/db.py`; Test `tests/test_clip_naming.py` and `tests/test_manual_detection.py`.

- [ ] Test that generated clips use configured metadata and redetection preserves manual names and clip edits.
- [ ] Run focused tests and confirm expected failures.
- [ ] Apply pattern only to newly created auto detector clips; never rename existing clips on sync/template edits.
- [ ] Run focused tests and detection regression tests.

### Task 6: Settings and pairing UI

**Files:** Modify `src/bf_highlight/review/templates/index.html`; add/modify `tests/test_settings.py` and a UI behavior test if available.

- [ ] Verify UI shows pattern syntax/sample, UUID and padding, sync status/manual action, candidate metadata in local timezone, and manual select/clear.
- [ ] Implement UI wiring through existing APIs; escape all API-provided content.
- [ ] Run UI checks and open the app in its isolated synthetic profile.

### Task 7: Docs, verification, local release

**Files:** Modify `README.md`, `CHANGELOG.md`, `docs/PROGRESS.md`, `docs/OPEN_DECISIONS.md`.

- [ ] Run complete automated regression suite, packaging build and isolated EXE smoke tests only with explicit `PRECUTTOOL_USER_DATA` and synthetic data.
- [ ] Validate API failure path and local match display using synthetic fixtures; do not access the user’s real recordings/database.
- [ ] Update release notes and progress with exact evidence/limitations.
- [ ] Commit, push to private repo, verify CI and prepare local-only release artifacts; don't publish binaries/GitHub release.
