# Changelog

## Unreleased

- Reuse shared MAIN, background and overlay tracks in VEGAS Assembly exports. Preserve clip-specific placement with held Track Motion keyframes and event opacity.
- Add MCP source reassignment, Relink and a project-management grant for validated desktop operations.

## 0.13.2 — 2026-12-05

- Combine VEGAS export and assembly into one workspace with a filterable clip library, composed playback, a zoomable hard-cut timeline and automatically saved project settings.

- Update the Windows app icon to the BlockFront clapperboard design.
- Run a read-only secret scan in GitHub CI.

- Remove the experimental combat-analysis and SAM2 components, their settings, UI, setup scripts and bundled payloads; basic Kill, Death, Headshot and other event detection remains.
- Replace the small layout dialog with a full workspace editor. Source/output aspect locking, 100% output size, orientation swap, alignment, optional snapping and local frame preview are available; dragging redraws locally without a preview request per pointer event.
- Add footer shortcuts to the existing saved interface-scale setting.


- Add a layout preset editor with independent source and output rectangles, live geometry preview from a Review frame, versioned storage and archiving.
- Add an isolated detector calibration command with CPU/GPU comparison and event/clip parity checks.

- Add an optional local MCP development endpoint for project and clip reads and detection queue status.

- Add developer probes for FFmpeg decode performance and local MCP transport, and unit-tested layout coordinate mapping for future preview and export work.

- Resolve relative export, VEGAS JSON, linked project and render paths from the project work folder, with saved absolute destinations visible in Project settings. Preserve unchanged legacy destinations.

- Desktop folder scans inventory paths first, reuse verified duplicate paths while their file metadata matches, and queue event detection as each new video is registered. SHA-256 is streamed directly from new source files and retained for exact relinking.
- Review shows the source playhead timecode in the top toolbar with frame numbering at the source rate.
- Drag a rectangle in the video preview for up to 8× zoom, drag again to pan, or right-click to restore the full view. Clip ranges and exports use the original source.

## 0.12.4 — 2026-11-09 (local only)

- Use the public vuis.dev BlockFront Stats player match page and exact UTC timestamps from its match details.
- Add a global match analysis switch that hides associations and blocks sync while disabled.

## 0.12.3 — 2026-11-09 (local only)

- Show SAM2 analysis stages, approximate progress, elapsed time and a remaining-time estimate when comparable runs are available.

## 0.12.2 — 2026-11-09 (local only)

- Windows packages use existing FFmpeg and FFprobe or offer setup at launch. Advanced SAM2 stays an optional installation.
- Review Clips combines text search, exact tag and state filters, and selection of individual clips, a Shift range, or the filtered results.

- Review keeps clip editing available during detection, filters repeated HUD rewards and removes videos from the list immediately after confirming the Recycle Bin action.

## 0.12.1 — 2026-10-22 (local only)

- Added configurable Blocklytics API base URL and bearer API key for match synchronization.
- Kept API credentials local, redacted them from settings responses, preserved saved keys when the password field is blank, and added an explicit clear-key action.
- No GitHub release or application binaries are published; this patch is packaged for local Windows use.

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

## 0.7.0 — Remaining workflow issues

- Add validated global/project detector profiles: score sampling and ROI preview, OCR change thresholds/read interval, detector confidence, enabled event classes, clip pre/post padding and overlap tolerance. Preserve legacy 10s/3s defaults and snapshot settings for each queued job.
- Add named reusable width/height/FPS export presets, filename templates, installed VEGAS executable preference and literal per-event marker labels. Project overrides inherit global defaults; old manifests retain their existing format.
- Add event-frame thumbnails and tags to the multi-video Export table while preserving independent export checkboxes and durable history.
- Add local publication drafts for confirmed final renders, caption/hashtags copy, cover-frame selection/JPEG download and preparation JSON export. Output variants are preparation notes; encoding remains in VEGAS, account posting is a later integration.
- Preserve detector/export project profiles during ordinary project saves and backup/restore. Bind publishing drafts to render identity so restored/replaced records cannot inherit another render's metadata.
- Remove implicit project saving during automatic final-render refresh; scans use saved project folders unless editing visible project settings. Align library keyboard navigation with scaled thumbnail-row geometry.

- Acceptance audit fixes durable prepared-media references after export, scanner exclusions for generated assets, backward-compatible preflight settings, and visible local match start/end times. See docs/ISSUE_ACCEPTANCE_AUDIT.md for every issue's scope/evidence.

## 0.7.1 — 2026-10-10

- Explicit new clip range selection: Add clip / N starts a draft interval; drag in either direction, edit numeric boundaries or use X/C; Create clip saves, Cancel/Escape preserves existing clips.
- New reward changes bypass the OCR retry cooldown. Recognize observed Headshot OCR suffixes and suppress spelling-only duplicates within one notification.
- Separate plans for contextual right-click actions and unified review-state UX (issues #19/#20).

## 0.8.0 — 2026-10-11

- Lightroom-inspired Pick / Reject / Clear / Maybe flags in one strip between preview and timeline, with Previous/Next and separate video Reviewed/Undo. Inspector metadata stays intact; flags also identify library/table rows.
- Global Space playback outside text entry, without native row/checkbox activation. Ctrl+Space or Shift+Space toggles focused detection/export selection; text input and shortcut capture retain normal typing.
- P picks, Shift+X rejects, U clears and M marks Maybe; original X/C clip boundaries remain available. Rapid play/pause handles expected interrupted playback promises.
- Persistent rejected decisions, default export exclusion and separate successful export counts. Schema 3 automatically snapshots existing databases before upgrade and protects them from older-app normalization.

- Independent review safeguards: late metadata autosaves cannot overwrite flags; choices made during an active export survive completion without changing its frozen manifest/history. Plain Space suppresses native activation even with playback rebound or disabled.

## 0.9.0 — 2026-10-11

- Shared accessible context menus for sources, clips, timeline, events, preview, projects and final renders. Right click, ellipses and keyboard share target-specific commands, disabled reasons and viewport-safe scrolling.
- Preserve global Space playback, native text editing and unsaved metadata. Counted batch commands and a shared pending guard prevent conflicting review writes.
- Duplicate clips without copying export decisions; create event-padded drafts retaining unique markers. File reveal resolves registered library IDs through narrow desktop IPC.
- Cancel and remove all Instagram/YouTube publishing preparation, APIs and five shortcuts. Historical draft metadata remains preserved.

## 0.10.0 — 2026-10-13

- Preview click/hold: left Play/Pause or forward frames every500ms; right previous frame and backward repeat every500ms. Pause immediately when holding a playing preview.
- Q/W and configured frame shortcuts: single source frame on press and repeat every100ms; safe cancellation and text/menu protection.
- Pointer-anchored wheel zoom, right-aligned +/-/Fit, adaptive upper time ruler and horizontal timeline viewport. Preserve clip/event/range accuracy at every zoom and UI scale.
- Correct subsecond timeline extent and fractional source-frame stepping; keep original120fps media and export behavior intact.

## 0.11.0 — 2026-10-14

- Persisted Preview & timeline settings: mouse/key repeat timing, click/right-click behavior, wheel sensitivity/direction, zoom factor/ruler spacing and paused cursor following. Explicit group Save/Reset; source FPS preserved.
- Dedicated bottom timeline scrollbar below clip table, 10% taller default filmstrip independent of zoom, accessible persistent lower panel splitter and independent inner divider; clamped layout across window/UI scale changes.
- New VEGAS exports omit exact Kill/Death occurrence markers, preserving app events, other marker types and clip regions. Existing VEGAS files untouched.
- Optional experimental manual target backtracking, separate bounded local queue, review/corrections and empty unavailable reaction times. No automatic enemy identity/action detection or model downloads. Full issue #28 remains open pending gameplay validation and remaining automation.
- `{victim}` naming field accepts only unambiguous manually confirmed current victim evidence; explicit Apply naming pattern action does not automatically rename edited clips.
- Future unified export dialog #29 remains planned only, excluded from this release.
