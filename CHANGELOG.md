# Changelog

## 0.6.0 — 2026-10-10

- Implemented the approved compact desktop redesign: persistent Projects / Review / Export / Settings workspaces, neutral flat surfaces, slim commands and a persistent status bar.
- Review now has source thumbnails, individual source-event markers, a dense clip table below the timeline and a compact text-only match/clip inspector. Existing source-time editing, event timestamps and detector proposals are retained.
- Added persistent per-project/per-video review context, resizable panes, cross-video export filters/selection and a dense durable export history. Settings are grouped by task and retain unsaved values across categories.
- Interface scale changes fonts, controls and spacing through relative units instead of page zoom. Layout responds to width, height and aspect ratio; compact drawers retain access to sources and options. Native Ctrl +/− and Ctrl 0 use the same saved scale preference.
- Added synthetic browser/desktop acceptance for edits, marker/range fidelity, restart context, six window/scale combinations, empty/error states and a 5,000-row library.

## 0.5.3 — 2026-10-10

- Made pending redetection results visible in the clip Inspector; the previous proposal element inherited a visually hidden status-text style.
- Added an explicit action to accept a proposal by adding its missing events and draft clips while preserving existing clips and manual edits.
- Prevented applying the same pending proposal twice and avoided duplicate events or identical clip ranges.

## 0.5.2 — 2026-10-10

- Read NVIDIA DVR capture date and time from names such as `Minecraft 2026.10.08 - 20.30.49.46.DVR.mp4` when embedded metadata is absent.
- Treat the NVIDIA filename time as the local recording-end time and use it for trusted match suggestions.
- Upgrade already indexed filesystem-only NVIDIA timestamps when the review app starts; show the detected timestamp source in the match panel.

## 0.5.1 — 2026-10-10

- Fixed API match detection for recordings whose embedded timestamp marks the end of the video.
- Added a five-second boundary tolerance before and after a match to account for capture/API timing differences.
- Backfilled missing recording timestamps from embedded video metadata when importing or restoring older databases.
- Made “Sync matches” save the current Settings fields, including the player UUID, before requesting match history.

## 0.5.0 — 2026-10-10

- Added BlockFront match history sync and confidence-aware video-to-match suggestions using UTC recording timestamps.
- Added manual match selection and persistent match metadata for map-aware clip names.
- Added configurable clip naming patterns with map, game, event, tags, result, video, date, time, and clip number fields.
- Added high-frame-rate slow motion to VEGAS exports while preserving every source frame for 30 and 60 FPS projects.
- Added saved-project verification for VEGAS playback rates and timeline clip lengths.
- Kept the app private and the Windows EXE local; no GitHub release artifacts are produced.

## 0.4.0 — 2026-10-10

- Added versioned SQLite schemas and verified offline database restore with rollback after a failed startup.
- Added authenticated restore preflight and graceful backend shutdown.
- Added confirmed Chromium cache cleanup limited to six cache folders and Electron session cache.
- Added compact overlay drawers for windows at or below 1,278 CSS pixels.
- Documented shortcuts and paused global shortcuts when interactive controls have focus.
- Virtualized video and clip lists while preserving filters, selected state, and export marks.
- Kept Windows EXE packaging local; no GitHub release artifacts are produced.

## 0.6.1 — Review library follow-up

- Prevent focus restoration from pulling the virtual library back while scrolling.
- Add event-frame thumbnails and clip-centric event/tag/state/time properties in the library Clips view; keep the timeline clip table compact and thumbnail-free.
- Add independent detection checkboxes and Detect all / Detect selected; clips from the same source deduplicate to one queued video. Existing detector/proposal preservation remains unchanged.
- Add persisted editable bindings for core and secondary playback/editing/navigation/detection/project/export/maintenance actions, disabled defaults for newly introduced commands, conflict validation and reset. Windows editing/window shortcuts stay reserved.
