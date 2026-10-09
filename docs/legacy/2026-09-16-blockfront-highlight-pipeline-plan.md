# BlockFront Highlight Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a first local BlockFront highlight pipeline with scan, detect, review, and VEGAS export stages.

**Architecture:** Python owns ingestion, detection, persistence, review, and approved JSON export. VEGAS Pro receives a clean JSON bridge file and a C# script using the official `ScriptPortal.Vegas` object model.

**Tech Stack:** Python 3.12, FFmpeg/ffprobe, OpenCV, NumPy, PyYAML, SQLite, Jinja2, FastAPI/Uvicorn, VEGAS C# scripting.

**Spec:** `docs/superpowers/specs/2026-09-16-blockfront-highlight-pipeline-design.md`

## Global Constraints

- Never delete, move, overwrite, or re-encode source videos.
- Keep OCR optional and gated behind visual change detection.
- Store intermediate data in SQLite and JSON.
- Do not render from the pipeline.
- Keep VEGAS isolated behind approved JSON and `scripts/BuildBlockFrontProject.cs`.

---

### Task 1: Project Skeleton And Configuration

**Files:**
- Create: `pyproject.toml`, `requirements.txt`, `.gitignore`, `README.md`
- Create: `config/pipeline.yaml`
- Create: `src/bf_highlight/config.py`

**Interfaces:**
- Produces: `load_config(path: str | Path | None) -> dict`, `project_path(config: dict, value: str) -> Path`

- [x] Create package metadata and dependency list.
- [x] Add default paths for local FFmpeg/ffprobe and SQLite/JSON outputs.
- [x] Add ROI and threshold defaults that are explicitly calibration targets.

### Task 2: Ingest And Persistence

**Files:**
- Create: `src/bf_highlight/ffmpeg.py`
- Create: `src/bf_highlight/ingest.py`
- Create: `src/bf_highlight/db.py`

**Interfaces:**
- Consumes: configured `ffprobe`
- Produces: `media_info(...)`, `connect(...)`, `upsert_video(...)`, `replace_events(...)`, `replace_highlights(...)`

- [x] Probe duration, FPS, resolution, codec, audio info.
- [x] Hash each source file and avoid duplicate path rows.
- [x] Create SQLite schema for videos, events, and highlights.

### Task 3: Fast Detection And Highlight Proposal

**Files:**
- Create: `src/bf_highlight/detection.py`
- Create: `src/bf_highlight/engagement.py`
- Create: `src/bf_highlight/export.py`

**Interfaces:**
- Consumes: video DB rows and ROI config
- Produces: event rows, highlight rows, master JSON, approved VEGAS JSON

- [x] Sample frames at configured FPS.
- [x] Analyze killfeed, hitmarker, and motion signals.
- [x] Merge near events and estimate start/end with configurable backtrack and post-roll.

### Task 4: CLI And Review UI

**Files:**
- Create: `src/bf_highlight/cli.py`
- Create: `src/bf_highlight/review/app.py`
- Create: `src/bf_highlight/review/templates/index.html`

**Interfaces:**
- Produces: `bf-highlight scan`, `detect`, `review`, `vegas`

- [x] Add CLI commands for each phase.
- [x] Add local review UI with playback, approve/reject, previous/next, and start/end edits.
- [x] Persist review edits immediately to SQLite and JSON.

### Task 5: VEGAS Bridge

**Files:**
- Create: `scripts/BuildBlockFrontProject.cs`

**Interfaces:**
- Consumes: `data/vegas_approved_highlights.json`
- Produces: `.veg` project through VEGAS Pro scripting

- [x] Add one video track and one audio track.
- [x] Add media from original source paths.
- [x] Place approved clips back-to-back.
- [x] Set take offsets to source in times.
- [x] Add regions and kill markers.
- [x] Save the project without rendering.

### Task 6: Verification

**Files:**
- Create: `tests/test_engagement.py`
- Create: `tests/test_export.py`

**Interfaces:**
- Consumes: pure Python functions and temporary SQLite DBs

- [x] Run Python compile check.
- [x] Run unit tests.
- [x] Run one-video scan against real BlockFront source folder.
- [x] Run one-video detect against the representative 2026-09-14 AV1 source.
- [ ] Export approved JSON after manually approving at least one highlight.
- [ ] Run VEGAS bridge manually inside VEGAS Pro and verify source in/out and audio sync.
