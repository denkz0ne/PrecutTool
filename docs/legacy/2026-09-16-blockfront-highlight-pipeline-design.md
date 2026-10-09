# BlockFront Highlight Pipeline Design

## Goal

Build a local-only BlockFront highlight pipeline that scans original gameplay recordings, proposes kill-centered highlights, lets the user approve or adjust them, and prepares a clean VEGAS Pro project with source events placed back-to-back on the timeline.

## Constraints

- Do not delete, move, overwrite, or re-encode source recordings.
- Do not use paid APIs, cloud AI, credits, or token-based services.
- Store intermediate outputs in SQLite and JSON after every phase.
- Keep ROI and thresholds outside source code in `config/pipeline.yaml`.
- Use FFmpeg/ffprobe for metadata and media probing.
- Use OpenCV/NumPy for fast local visual analysis.
- Use OCR only as an optional secondary signal after a visual change.
- Use the official VEGAS Pro `ScriptPortal.Vegas` C# scripting API.
- Do not render from the pipeline.

## Architecture

The first version has these phases: ingest, fast scan, event detection, engagement estimate, event merge, review, and VEGAS project generation. The analytic core is pure Python and has no dependency on VEGAS. VEGAS receives only an approved JSON export containing source file paths, source in/out times, timeline placement, category, and kill marker positions.

## Data Flow

`scan` writes source metadata to SQLite and `data/highlights.json`. `detect` samples each indexed source at 5-10 fps, computes ROI deltas, creates event rows, estimates highlight bounds, merges close events, and rewrites the JSON master. `review` serves the original video file locally and writes every approve/reject/start/end change immediately. `vegas` exports approved clips to `data/vegas_approved_highlights.json` and leaves `scripts/BuildBlockFrontProject.cs` ready for VEGAS Pro.

## Verification Strategy

The first real checks should be: one video with one detected highlight, one video with multiple highlights, multiple source videos, a very short clip, a longer hunt-style clip, approved JSON order, and a manual VEGAS script run that proves source in/out and audio sync.
