# PrecutTool – Product & Technical Specification

**Status:** Design / implementation brief, 2026-10-09  
**Repository:** `denkz0ne/PrecutTool`  
**Product name:** **PrecutTool**, not "BlockFront Precut".  
**First supported detection profile:** BlockFront (Minecraft WWII FPS).  
**Primary editor:** VEGAS Pro (Windows, including versions 20+), **but app itself must remain editor-agnostic where feasible**.

> This is a feature contract for an existing locally running project, **not an implementation report**. The existing source tree and old project format have **not been audited from this repository** (repository was created empty). The coding agent MUST audit the running local Precut application and its artifacts first. Preserve working features. Record every uncertainty in a decision log; do not guess undocumented existing behavior.

## 1. Product intent & non-negotiable rules

PrecutTool converts long gaming recordings into a searchable review queue of relevant, accurately timed highlight clips; users refine, name, tag and select clips and export them into VEGAS Pro. Subsequently the app recognizes VEGAS final renders as project deliverables.

1. **No data loss.** Never discard existing project entries, source file links, clip trims, tags, manually edited event markers, selected/candidate states, export history, settings or prior output files. Backup & migration first.
2. **No feature regression.** Conduct a feature inventory of the existing app and retain everything not expressly retired. Preserve the current functioning VEGAS export path while improving it.
3. **Manual scan, automatic detection.** User explicitly triggers folder scan. On discovery of a genuinely new eligible video, enqueue detection without extra clicks. Scan ≠ automatic folder watcher; optional watcher may be added in Settings, **off by default**.
4. **Incremental, responsive.** After first detected video, user can review it while later videos continue scanning/detecting in the background.
5. **Automatic evidence never overwrites human edits silently.** Event re-detection must be reviewable. Precise merge/conflict behavior is TBD by the user; until confirmed use safe proposed defaults described below.
6. **Detection data and clips are distinct.** Store original event timestamps independently of clip boundaries. The detector returns timestamped events; a clip composer groups events into non-overlapping ranges.
7. **A single bot kill or assist is NOT a highlight event.** Co-occurring real player events survive (do not drop the entire frame because "assist" or "bot kill" text is also present).
8. **No assumptions about footage.** Validate detector against actual user-provided BlockFront examples and current implementation; add fixtures where permitted.
9. **Project files and final render assets must be identifiable, accessible and backed up.** All paths must remain user-adjustable. No cloud dependence for core workflow.
10. **Desktop first.** Ship a Windows EXE GUI, not a browser tab. Do not change the product name back to BlockFront Precut.

## 2. Golden user journey

### 2.1 Create and configure project

- `New project` → enter descriptive project name (editable later), pick one or more input/source folders, optionally associate a VEGAS project file `.veg`, a Vegas project/output folder and metadata (game/profile, notes).
- Configure optional source-folder recursion, file-type filter and folder exclusions.
- Save without immediately scanning. Provide clear `Scan folders` action.
- Show project dashboard counts, processing progress, inputs, last scan, count of files awaiting review, selected clips, used clips, final renders.
- Support re-opening old projects and resume where user left off.

### 2.2 Scan and analyze

- `Scan folders` discovers video assets, adds **new** ones idempotently and enqueues event detection.
- `Scanning`, `Queued`, `Detecting`, `Ready for review`, `Detection failed` states are visible (these are **processing states**, separate from **editorial states** below).
- When one video is analyzed, it becomes available for review immediately. UI must never block until all files finish.
- Repeated scans must not duplicate videos, clips, events or queued jobs.
- On changed files, detect modification by path + size/mtime and optionally hash; offer re-probe/re-detect with human-data-safe policy. Avoid expensive full-video hashing on every scan.
- File not yet completely written → wait for stable size/mtime, display pending/locked instead of reading partial video.
- Surface errors per file with retry; one broken video must not stop remaining queue.
- A scan may discover final VEGAS renders, but must route them to Final Renders rather than input detection (section 8).

### 2.3 Review a video

- One coherent review workspace: video player with timeline; event markers; clip ranges; list of candidate clips; editable in/out and event times; clip name; user tags; confidence/evidence; status Candidate / Selected / Used and optional rejection.
- Video states:
  - **NEW** = newly scanned and not substantively reviewed.
  - **DRAFT** = review underway, or previously DONE video reopened via `UnDONE`.
  - **DONE** = user explicitly finished reviewing this source video.
- `DONE` is a deliberate action, never inferred from number of clips. Provide `UnDONE`; it must change video to **DRAFT**, **not NEW**.
- Source video may be marked DONE even if every generated clip was rejected or no relevant event exists.
- Show processing status independently: e.g. `DRAFT · Detection ready`, `DONE · 3 selected`.
- Allow navigation next/previous video, keyboard shortcuts, auto-save without forcing a context switch.
- User may edit clip in/out, split, merge, rename, assign tags and highlight events; do not couple these edits destructively to detector reruns.
- Make it simple to switch video and immediately continue where last review stopped.

### 2.4 Export

- Dedicated `Export` workspace shows **clips across project videos**, not just current video.
- Rich dense selectable table/list: checkboxes for this **export batch**, small preview thumbnail, clip name, source video, start/end/duration, tags, event labels & precise markers, editorial status, review status, past export/use information.
- Filtering/search/sorting by game, project, video, tags, events, Candidate/Selected/Used, DONE/DRAFT/NEW, duration and date. Show Selected count, total duration, invalid/ready count.
- Selection for an export batch is **not** the persistent `Selected` clip status. A user can choose an otherwise Candidate clip to include in this export without mutating its editorial classification until explicitly requested.
- Only successfully generated/exported clips get the `Used` status (as existing behavior). Never mark on checkbox selection, before export, on cancellation or after a failed export. Persist export job manifest/history.
- Allow user to manually change `Used` → `Selected` (or `Candidate`) afterward. The use **history** remains immutable/auditable; the current editorial status remains user-controllable.
- Avoid duplicate timeline inserts when rerunning the same export unless user explicitly wants another batch.
- Validate output and show `Open in VEGAS`, `Open folder`, `Reveal output`, `Export again`, `Inspect log` actions as feasible.

### 2.5 Finished VEGAS renders

- `Final Renders` block is **only on the project page**, not mixed into raw inputs or editor clip lists; visible and prominent when outputs exist (otherwise optional compact empty state).
- A project can have **multiple final renders**. List latest first or as featured card(s), separately highlighted from source video files.
- Scan linked `.veg` project directory and configurable render/output directories. Detect an arbitrary filename; **do not require a naming convention**.
- Exclude recognized renders from normal source scan, event analysis and clip harvesting.
- Each final item: filename/title, thumbnail, duration, dimensions, codec, size, created/modified, path, detected date and confirmation status.
- Click → preview in an expandable large/semi-fullscreen player within app, scrubbing and sound; allow close to return to project without losing state.
- Actions: play, reveal folder, copy file path, copy through OS when possible.
- Project shows completion badge only when at least one **confirmed, complete playable render** is associated; statuses should convey `No final render`, `Final render(s) available`, with detailed processing/ambiguity/errors independent.
- **Do not assume every MP4 in the VEGAS folder is a final output.** See section 8 for folder classification / ambiguous media.

## 3. Detection requirements

### 3.1 Relevant event taxonomy (initial profile)

| Canonical event | Display label | Action | Remarks |
| --- | --- | --- | --- |
| `kill` | Kill | Emit | True opponent kill, not substring inside Bot Kill |
| `headshot` | Headshot / HS | Emit | Can be on same real kill timestamp; keep both labels |
| `no_scope` | No-scope | Emit | Support OCR spelling variations; separate from "scope" text |
| `death` | Death | Emit | Player death |
| `first_blood` | First Blood | Emit | Can coincide with kill; both events stored |
| `bot_kill` | Bot Kill | **Ignore** | No independently created clip |
| `assist` | Assist | **Ignore** | No independently created clip |
| `unknown` | Unknown | Do not auto-claim event | Flag for review / diagnostics when appropriate |

Future detectors may add `multikill`, `streak`, `grenade_kill`, `melee`, etc., through a versioned profile/configuration. Do not assume those are presently supported. Existing detector types must not be removed if not listed above: map them or preserve as legacy custom types.

**Critical coexistence rule:**
- If `Bot Kill`, `Assist` and a genuine `Kill` occur in the same time window/frame, **output Kill**. Bot Kill and Assist are ignored, but **must not suppress** the true Kill.
- If only Bot Kill + Assist occur, **output no relevant event**.
- If `Headshot` and `Kill` indicate the same single kill, retain both label occurrences, one canonical kill candidate and one headshot marker; do not create two nearly identical clips.
- If two separate legitimate kills happen near each other, **retain BOTH precise timestamps**, even when they are composed into one output clip.

### 3.2 Detector stages (separate concerns)

1. **Probe footage**: media metadata (duration, FPS, VFR, dimensions, rotation, audio/video streams, timestamps), profile detection/selection. Prefer time in source media rather than assuming constant 60 FPS.
2. **Read HUD regions**: configurable ROIs per profile/resolution/UI scale with preprocessing and OCR/template matching; avoid hardcoding a single monitor/crop.
3. **Extract raw observations**: observed text/visual class, frame/media timestamp, ROI, confidence, sample/frame ID.
4. **Classify atomically**: normalize spelling, distinguish bot kills/assists from actual player kills, multi-label genuine events (avoid simplistic substring or whole-frame suppression).
5. **Temporal stabilization**: collapse adjacent frames showing the **same** HUD notification into a single event occurrence with accurate onset/best anchor. A persistent Kill banner displayed for 1s must not generate 30 duplicate kills.
6. **Independent occurrence detection**: distinguish two consecutive messages of same type; avoid losing a second kill merely because HUD still includes the first.
7. **Clip window composition**: map each occurrence to a configurable `[timestamp - pre_roll, timestamp + post_roll]` range; merge intersecting/touching ranges transitively into one clip. **Do not discard occurrences on merge.**
8. **Persistence**: save raw observations if diagnostics enabled, normalized events, intervals/clips, confidence, profile/rule/engine version; expose inspection overlays/metadata.
9. **Review**: proposed clip ranges editable and independent from raw events; event markers preserved even if clip trim is changed.

The agent must first inspect current detection method rather than assuming OCR. If heuristics improve reliability, compare and retain a fallback. Add fixtures from real footage when available, not fictitious accuracy claims.

### 3.3 Exact overlap/merge behavior

Let relevant event occurrences be `e[i] = {id, type, t, confidence, source}` in seconds on the original video timeline. Recommended defaults for now: `pre_roll=5s`, `post_roll=4s` (both adjustable, **must be compared against existing behavior before changing defaults**).

- Window for occurrence `i`: `W_i = [max(0, t_i-pre_roll), min(video_duration, t_i+post_roll)]`.
- Sort by window start, then end and unique occurrence ID.
- Merge overlapping/touching windows (`next.start <= current.end + merge_epsilon`) into a single interval. Default `merge_epsilon=0` unless legacy behavior differs; make configurable.
- Merge is **transitive**: W1 overlaps W2; W2 overlaps W3; combined ONE output clip even if W1 does not intersect W3.
- Group carries **all constituent events** with individual absolute source timestamps, relative clip offsets and event labels, not just min/max.
- Clip labels/tags may be union of event types plus custom user tags. The clip title is human editable; do not rename a manually renamed clip on new detections.
- Recompute relative time markers as `marker.relative_t = event.absolute_t - clip.start`.
- If user trims the clip so a marker is outside `[0, duration]`, show clear warning and do not silently move/drop the underlying event.
- The algorithm's output clip must lie within source video range, including near zero/end.
- Long chain of dense overlapping events remains one merged clip; display length prominently and offer manual split. Do **not** arbitrarily split on `max_duration` without user consent.

**Example A:**
- Assist `00:10.000`, Bot Kill `00:10.100`, true Kill `00:10.250`, Headshot `00:10.270`.
- Output: one proposed clip containing `Kill @ 10.250`, `Headshot @ 10.270`. No assist/bot_kill label.

**Example B:**
- Kill `01:02.200`, Kill `01:08.000` with 5s pre / 4s post.
- Their windows overlap; output one clip `00:57.200–01:12.000` with **two** Kill markers at `01:02.200` and `01:08.000` absolute (or `00:05.000` and `00:10.800` relative).

**Example C:**
- Kill + first blood on same moment, death 3s later: depending on windows, one merged clip with `Kill`, `First Blood`, `Death` at their own timestamps.

### 3.4 Detection precision & inspection

- Save the true timestamp resolution achievable from extraction; display at least `mm:ss.mmm` (or HH:MM:SS.mmm) in Review; for VEGAS export also frame-aligned markers with frame-rate/timebase awareness.
- Support seek-to-event, step frame, add/delete/manual event and adjust event timestamp independently.
- Visually differentiate confidence (`high`, `uncertain`) without treating uncertain positives as facts.
- Enable optional OCR region debug preview, last matched template/text, processing warnings and detector performance metrics under diagnostics, **not as clutter in normal Review UI**.
- Deduplicate observations only when they represent the *same on-screen notification*, not merely the same class within an arbitrary large time window.
- Handle variable FPS/timebases, letterbox, display scaling, fade animations, changed HUD styles, multiple event overlays and false friends (`bot kill` contains `kill`).
- Keep profiles versioned and editable via settings. Profile-specific ROI/rules are configurable; regular users should not need to touch them.

### 3.5 Redetect button

- Replace `Detect events` on an already known video with **`Redetect`**. For a not-yet-analyzed or failed video, action may read `Detect` / `Retry detection` based on context.
- `Redetect` behavior is **pending user refinement**: record as explicit open decision.
- Safe interim implementation: rerun detector to an **isolated proposal/revision**, diff it against current events/clips and let user review/accept. Never overwrite manually edited times/tags/status or exported-used status silently.
- For never-edited automatic-only data, replacing detector-generated suggestions after explicit approval is acceptable. For edited/used records, maintain stable IDs / lineage and preserve edits.
- Display `detector revision`, `last run`, `manual changes`, count of added/removed/changed suggestions. Provide rollback / previous snapshot if practical.
- Batch redetect must remain explicit, gated and cancellable; automatic scan MUST only auto-detect genuinely new videos by default.

## 4. States and persistence

**Video editorial state:** `NEW | DRAFT | DONE`.  
**Video processing state:** `DISCOVERED | QUEUED | ANALYZING | READY | FAILED | MISSING | CHANGED` (expand as appropriate).  
**Clip editorial state:** preserve existing `Candidate | Selected | Used`, optionally `Unreviewed | Rejected` after compatibility audit.  
**Export selection:** transient checkbox state for one export job, **NOT clip editorial state**.  
**Export run state:** `PENDING | GENERATING | SUCCEEDED | FAILED | CANCELLED`.  
**Final render status:** `DISCOVERED | STABILIZING | VALIDATED | INVALID | MISSING`.

Use explicit fields, never multiplex all concepts into one status string.

### 4.1 Recommended records

- `Project`: stable UUID, name, description, created/updated timestamps, profile, source folder array, excluded folder rules, VEGAS project/file locations, render paths, project-level overrides, last-opened page.
- `MediaAsset`: stable UUID, projectId, normalized path, file identity, fingerprint, duration, dimensions, streams, media FPS/timebase, editorial state, processing state, scanner version.
- `DetectorRun`: runId, mediaId, engine/profile/rules versions, config snapshot, status, started/ended, errors, raw-output reference; immutable history.
- `EventOccurrence`: eventId, mediaId, detectorRunId or manual origin, eventType, source timestamp as precise numeric/timebase, confidence, ROI/evidence, suppression reason if filtered, manual override flag.
- `Clip`: clipId, mediaId, start/end, original detected interval/lineage, title, tags, editorial status, manual edit timestamps, review notes, archived/deleted flag rather than destructive deletion.
- `ClipEvent` join: many-to-many mapping with optional ordering and user event override.
- `ExportBatch`: batchId, chosen clip IDs, requested options snapshot, output paths, format, validation result, timestamp, error/warnings, created VEGAS project identifiers, status.
- `ExportedClip`: batchId, clipId, exportedIn/out, marker offsets, file/output identifiers and success status.
- `FinalRender`: renderId, projectId, file path/fingerprint, verified duration/codec/preview, file stability, source VEGAS file association, detectedAt, status.
- `Settings`: versioned global preferences, per-project overrides, chosen VEGAS profile/settings, hotkeys, UX, engine, diagnostics.

Use current storage engine if fit (SQLite would be reasonable for an Electron/Python local app, but do **not** migrate technology gratuitously). Include backups, schema migration tests, referential consistency and atomic writes.

### 4.2 Stable identity & migration

- Do not use filename alone as media ID; different files can share basename.
- Normalize Windows paths with case-insensitive compare, preserve original/display path, handle Unicode, moved disks and missing media via relink.
- Source relocation via folder remap should preserve clip/event/project identity and time markers.
- If app renames from BlockFront Precut to PrecutTool, detect previous config/data locations and provide one-time reversible migration with backup. Do not delete legacy data.
- Every export/detection operation should have auditable revision/job metadata.

## 5. UI/UX complete redesign (without sacrificing features)

### 5.1 App shell

Suggested **left sidebar**:
- **Projects** – browse/create/recent projects.
- **Review** – per-video source review, queue and timeline.
- **Export** – cross-video clips for current project and export batches.
- **Settings** – globally scoped settings, profile settings, diagnostics/statistics.
- Optional `Help/About` accessible via Settings/footer.

`Final Renders` are **on individual Project page**; **not a global sidebar tab** (user requirement).

Persistent top/breadcrumb section shows active project name, status, background scan/detection progress, latest job errors, `Open project folder`, keyboard shortcuts.

### 5.2 Project page proposed regions

1. Header: project name (editable), profile, source folders summary, last scanned time, `Scan folders` prominent, menu for edits/open/relink.
2. Compact KPI strip: total videos, NEW, DRAFT, DONE, event count, candidates/selected/used, total available highlight duration.
3. **Final Renders** featured area when present: first/last output thumbnails, title, created/duration, `Play` / `Show all`; multiple outputs in horizontal cards or focused table; prominently distinct from raw videos.
4. Source videos list: thumbnail, duration, file, processing/review status badges (subtle), event/clip counts, selected count, last updated, quick `Review`, optional `Redetect`.
5. Lower collapsible section: VEGAS associated `.veg` files, recent exports, resource paths, task activity.
6. All views handle empty/zero/error states correctly.

### 5.3 Review workspace proposed layout

- Left narrow source-video queue with filters NEW / DRAFT / DONE, processing queue, name search; progress through project.
- Center dominant player with 16:9 preview and proper aspect scaling, seek ± frame, transport controls, event/clip timeline and marker overlays.
- Right inspector: selected clip name, labels, editable In/Out, duration, tags, Candidate/Selected/Used, confidence, event occurrence time list, save status.
- Bottom (or hideable lower panel): clip cards/list for current video, miniature thumbnails, ordered events and timestamps; clicking selects and seeks.
- Sticky actions `Mark DONE` / `UnDONE` and `Next video` prominently visible; undo for accidental edits; autosave status.
- Minimize tabs and modal dialogs for routine edits. Do not duplicate controls everywhere; primary next action is always visually clear.
- Distinguish video completion from clip editorial status visually (no misleading single "Done" ambiguity).

### 5.4 Export workspace proposed layout

- Filter bar + search + saved view choices (e.g. Selected not used, all DONE, only HS).
- Dense data grid with multiselect checkboxes and sticky header, **small thumbnail**, source video, clip title, event markers (e.g. `Kill ×2 · HS`), tags, in/out/duration, status, last exported.
- Row action `Preview`, `Edit`, `Open source`; batch selection `Select filtered`, `Clear`, `Invert`.
- Persistent selection summary and export action bar; clear warnings for duplicate exports or missing media; option for selected-only defaults.
- Export progress/result dialog with durable history; do not hide errors.

### 5.5 General UX standards

- Desktop responsive layout (minimum supported window defined after evaluating existing UI) and resizable panes/persistent dimensions.
- Dark theme matching gaming/video production context; readable contrast, scalable typography; not neon-overloaded.
- Keyboard operation/shortcuts; accessible focus states; hover tooltips; double-click behavior documented.
- Virtualize lists for many files; memoized/async thumbnails; debounce search; do not load all videos into memory.
- Non-blocking background workers; queue status/cancel/pause; action remains usable during scan.
- Short direct error text with actionable retry/relink; all operations visible and reversible when possible.
- Remember last project, workspace, review video, playhead position, selected clip and current filters.
- Optional multi-monitor friendly behavior and Windows DPI scaling.

## 6. VEGAS Pro integration & export configuration

### 6.1 Audit before choosing interchange format

Current VEGAS export **already works** and must be preserved. Agent must document current actual format/logic and run one roundtrip test in the locally installed VEGAS Pro before changing. Possible implementations include:
- existing interchange/EDL mechanism **if verified** to support media timing and markers;
- VEGAS scripting automation running **inside VEGAS Pro** (may permit programmatic timeline assembly/region/marker creation, version-dependent);
- intermediary manifest + helper script launched via VEGAS when required.
Do **NOT** claim to directly write native `.veg` format from scratch or invent unsupported EDL marker syntax. **Marker fidelity, precise clip trims and original media linking are acceptance criteria**; use verified API/format and fallback if necessary.

### 6.2 Desired per-event export

- Export selected clips, preserving source path, trim in/out, chosen sequence order, title and tags, plus **individual event time markers**.
- VEGAS needs readable labels such as `Kill`, `Headshot`, `No-scope`, `Death`, `First Blood`, optionally `Kill #2`; each marker at the **correct moment on the assembled editor timeline**, not just absolute source time.
- Derive marker timeline position from placed clip start and source event offset, while honoring speed/retiming if already supported. Clamp/warn for out-of-bounds and timing rounding.
- Overlapping detector windows merged into one clip still export *multiple markers* in that one VEGAS segment.
- Support clip/region labeling so editor displays what is in footage; whether VEGAS `Marker`, `Region`, clip label/take name or a combination is optimal must be validated locally.
- Export may produce or augment a VEGAS timeline/project according to chosen mode: `new project`, `append to existing` (if verified safe), and `interchange only` as fallback. Never overwrite source `.veg` without backup/confirmation.

### 6.3 VEGAS export Settings – complete candidate matrix

Settings are split into **Global defaults → Project overrides → Export-time overrides**, with indication of inheritance and `Reset to default`. Items may be hidden/disabled when unsupported by verified export backend.

**General:** preferred VEGAS installation/version/executable location; export backend/mode; export preset profile; output directory; output file base name/project name (templates), collision handling (ask / increment / timestamp), charset, path style, open Vegas after export, show results folder, output backup.

**Project identity:** default Vegas project name template, title metadata, `Use PrecutTool project name` toggle, date and batch number tokens, linked `.veg` selection, open existing Vegas project vs new, versioning, association of final render folders.

**Timeline:** project frame rate (auto-source / 25/30/50/60/59.94 / custom if supported), resolution/size (source/1080p/1440p/4K/custom), pixel aspect, progressive/interlace, project audio rate/channels, video tracks, audio tracks, target first track, insertion cursor location, separate track per source video (optional), gap between clips (frames/ms), chronological vs manual/export-selection ordering, grouped by source, include source audio, mute source audio option, append strategy, naming and markers.

**Clips:** source media link (non-destructive preferred) vs physically transcoded subclips, in/out/frame alignment policy, optional pre/post handles on export, minimum length warning, duplicate export warnings, missing media handling, prevent relink ambiguity, add text labels or region names when backend supports, whether to include Candidate and Used in filter, used-status policy.

**Markers:** enable/disable; per-type event label mappings (`kill`→`Kill`, `headshot`→`HS`, etc.); include timestamp/index in marker text; color if VEGAS API supports; event marker vs region, segment start marker and clip title region, marker offset +/− ms (for calibration), collision policy when multiple events share a frame (preserve multiple in metadata and adapt VEGAS representation), source vs assembled timeline; exclude bot_kill/assist permanently by profile rule.

**Audio:** source audio inclusion, channel handling, per-source normalization **only if existing export supports it** (avoid mutating audio in the prep tool), separate audio track preference, media sample rate behavior.

**Assets/metadata:** include clip titles, tags, thumbnails, source filename, detector confidence, review notes, optional JSON/CSV manifest, export log, NLE-compatible helper/script, relative/absolute path mode if verified, export package/archive.

**Automation:** after export open VEGAS yes/no, focus new timeline, confirm before overwriting, default status transition to Used after success, batch naming template, prompt on missing media, retry failed jobs, preview before executing.

**Validation:** VEGAS version compatibility, timebase, actual media relink path, duplicate media, non-existent output folder, insufficient disk space, unsupported marker representation.

> Important: VEGAS **project settings** are not the same as Vegas *final render encoding*. Offer parameters the integration can actually apply. If output renderer configuration cannot be reliably set via current API, label it `managed in VEGAS` and never imply it was applied.

### 6.4 Export acceptance

- A video with 2 overlapping kills + HS generates **one clip on VEGAS timeline with 3 correct event markers**.
- Changing source clip In/Out correctly shifts exported marker relative timeline coordinates.
- Repeated export to an existing timeline does not silently duplicate previously inserted clips.
- With VEGAS not installed or path unknown, user sees explicit preflight error and can still use interchange/manifests supported by current architecture.
- Failed/cancelled export does not set `Used`.
- Successful export changes current status to `Used`, but manual `Used → Selected` remains supported without deleting history.

## 7. Application Settings design

Place global settings in left sidebar **Settings** page; use clear grouped sections, in-page search, defaults and project override badges.

**General & workspace**
- Theme, UI scale, language readiness, keyboard shortcuts, thumbnails cache, preview player preferences, volume, last project reopening, notifications, autosave interval, default project name template, recent projects limit.
- Default project roots, source video roots, scratch/cache/output/temp directories; project default folders; folder scan recursion and exclusions; file extensions; stability wait time for new files.
- Export/import settings, configurable naming conventions, restore defaults with explicit confirmation.

**Detection**
- Default profile (`BlockFront` first), profile selection per project, per-class enable/disable, sensitivity/confidence threshold, OCR/ROI profiles, pre/post-roll, clip overlap epsilon, minimum event separation/dedup, sampling strategy, frame timebase, GPU/CPU worker count, concurrency, queue priority, redetect proposal handling; preview sample & test profile.
- Default: automated detection on **new videos discovered during manual scan ON**.
- Optional auto watch/scanning OFF by default.
- Exclusion of assist and bot kill default ON; keep ignored observations in optional debug log.
- Advanced controls should have warnings and `Reset profile defaults`; never expose unvalidated values as magic fixes.

**VEGAS Export**
- All section 6.3 options, separated in tabs General / Timeline / Markers / Clips / Audio / Automation / Advanced.
- One-click `Test VEGAS integration` with capability report, output folder access and frame rate / marker support.
- `Export presets`: named reusable custom export profiles, per-project override and chosen default.

**Final renders**
- Render search locations (Vegas file parent directory by default), recursion limit, output extension filters, render stabilization interval, thumbnails/probe behavior, project ownership resolution and whether to watch output paths.
- Instagram/YouTube publishing and local publication preparation are **CANCELLED by the owner on 2026-10-11**. There is no future IG/YT, scheduler, caption/cover or social metadata integration planned. Historical `publish_draft:*` settings remain stored without migration or erasure; they have no active UI or API.

**Statistics**
- Per project / aggregate: scanned media count/duration, events by type, ignored bot kills and assists (optional debug counters only), created clips, candidate/selected/used totals, reviewed video counts, cumulative selected duration, export runs/success/fail, finals discovered, detection throughput / average per video. No false precision.
- For usability, show user-facing productivity stats; move technical perf metrics to Diagnostics.

**Diagnostics**
- App, detector, FFmpeg/ffprobe and VEGAS integration versions; platform, data/cache paths, current queue and worker state, last errors; log level and retention; test renderer/engine; OCR/ROI debug; media probe info; detector run version comparison; DB migration status, disk/free space; export diagnostic bundle with secrets/path redaction; inspect error logs; safe cache clear; database integrity check / project backup+restore / repair missing media links.
- Never show dangerous reset actions without confirmation and backup.

**Maintenance / About**
- Version + build channel, update checker optional, migrations, changelog, bug report link (GitHub), licenses for bundled components, open data directory, reset user preferences (separate from project deletion).

## 8. Recognizing final renders without false positives

Primary association order:
1. **Explicit VEGAS project/export manifest relationship** created by PrecutTool: reliable expected output directory/project ID, if available.
2. User-linked `.veg` project parent directory and designated render subdirectories; candidate media files that are **not in registered raw source input set**.
3. User-specified per-project render directories and optional manual `Mark as final render` / `Not a final render` to resolve ambiguity.

Never assume filename or a global directory implies final render. A `.veg` file is not video; there can be many `.veg` and many outputs. When ambiguous, present `Potential final render` and ask one-click confirmation.

- On project open, scan completion, explicit `Refresh finals` and optionally file watcher, detect new complete render files.
- A render is ready only after file size and mtime stabilize across interval and media probe can open full file; do not show partial Vegas outputs as completed.
- Exclude known registered source files even if physically in same folder as Vegas outputs.
- Stable project-specific `FinalRender` association; prevent duplicate list items for repeated scan.
- Allow rename/move/relink and manual unmark; keep audit/metadata where sensible.
- New renders should appear in Project featured area automatically; support multiple outputs and revised renders.
- Generate thumbnails lazily, handle codecs/player errors gracefully and offer fallback to system default player.
- Source/thumbnail generation does not modify media originals. Local playback, reveal and file-path copying are supported final-render actions.

## 9. Desktop/EXE packaging

### 9.1 Decision after source audit

User wants a **standalone Windows desktop application**, not web UI in external browser. Prefer the least disruptive wrapper around existing tech.

**Primary candidate: Electron** for mature Windows support, file dialogs, embedded Chromium GUI, media preview, native menus and packaged EXE. If the current backend is Python, consider controlled bundled backend sidecar (e.g. PyInstaller) and FFmpeg/ffprobe dependencies. Alternative **Tauri + WebView2** if existing stack/packaging and media capabilities make it simpler, but evaluate impacts on video playback and Python integration first. A kiosk/browser-only wrapper that requires separate Chrome/browser window is insufficient.

Required:
- Start from `.exe` (installer and, if feasible, portable), no manual terminal commands, no manual backend launching, no localhost browser tab.
- Package app assets, background detector workers, media probing runtime, FFmpeg only if license and binary redistribution permit; include relevant license notices.
- App data in appropriate Windows per-user AppData path, media/project files remain user-controlled; cache separated from durable user data; backup/migration of old app storage before moving locations.
- Spawn/stop backend child processes correctly; app must not leave orphan workers or listening servers.
- If local API server unavoidable, bind **only 127.0.0.1**, dynamic/controlled port, request authentication, lifecycle and CSRF safeguards; prefer secure IPC where possible.
- Electron: enable `contextIsolation`, disable `nodeIntegration` in renderer, minimal audited preload IPC, no remote untrusted code, secure file-protocol/content handling and updates.
- Handle Windows firewall, AV false positives, long paths, Unicode filenames, high DPI, Windows 11 integration, GPU decode fallback and no elevated privileges where possible.
- Use reproducible clean builds, versioned releases and basic smoke test on machine *without dev toolchain*; check that thumbnails, video preview, event detector, SQLite/project persistence, VEGAS handoff and final render playback all work in packaged mode.
- Document first-launch migration and uninstall behavior (must not silently remove projects).
- No automated release publishing without explicit authorization. Code signing optional/should be planned.

### 9.2 Social publishing - CANCELLED

**CANCELLED by the owner on 2026-10-11:** all YouTube/Instagram publishing, local publication preparation, scheduler export and future social integrations. This is a retired scope, not a deferred milestone. Final-render discovery, confirmation, thumbnails and playback remain part of the core app. Retain historical `publish_draft:*` settings without erasure or migration, with no publishing UI, shortcuts or API routes.

## 10. Quality / safety / test contract

### 10.1 Automated tests

- Classification: independent Kill with coincident Assist/Bot Kill; Bot Kill only; Assist only; Headshot+Kill; First Blood + Kill; Death.
- OCR/event observation de-dup over multiple consecutive frames; distinct nearby kill signals remain distinct.
- Merge: overlapping/touching clips; chain overlap; same timestamp multiple labels; clip clip bounds at start/end; out-of-bounds marker warning.
- Frame timing VFR vs CFR, fractional 29.97/59.94 FPS, exact marker placements, roundtrip to VEGAS.
- Scan idempotency; duplicate basenames; moved/remapped media; partial locked file; unsupported codec and per-file failure recovery.
- Video NEW→DRAFT→DONE→UnDONE→DRAFT; unaffected by background processing success/error.
- Event rerun after manual rename/trim/tag/status changes does not silently overwrite.
- Export multiselect vs persistent clip status; Used only after success; Used manually reversible; export history durable.
- VEGAS validation: markers for multiple occurrences in one clip, named and timed; clear warnings for unsupported features.
- Final discovery: arbitrary names, multiple renders, partial render, duplicates, false positive source MP4, moved render, wrong project/ambiguous case.
- Settings inheritance global/project/export, missing paths, corrupted settings, legacy migration rollback.
- Windows packaged build without dev runtimes, app relaunch, background worker shutdown.

### 10.2 Manual acceptance walkthrough

1. Create project `My Highlights`, link 2 raw source folders and one Vegas project folder. Verify no auto scan until click.
2. Click Scan. First new video appears Ready while next ones process. Review first without waiting.
3. Footage has Assist + Bot Kill + true Kill + Headshot at same time. Verify only real Kill and HS marker in proposed clip.
4. Two nearby kills overlap clip windows. Verify one clip, both individual exact markers.
5. Rename, retime, tag a clip, set `Candidate`/`Selected`, mark video DONE; click UnDONE and verify DRAFT.
6. Open Export; filter, view thumbnails, select arbitrary clips, export; validate in real VEGAS project. Success produces Used; manually reclassify to Selected; history remains.
7. Place two differently named Vegas renders in linked Vegas project folder. Project page finds both with previews, ignores in raw scan and provides semi-fullscreen playback.
8. Restart packaged PrecutTool EXE: project, clip edits, export history, settings and final renders survive. Browser is never opened as main UI.

### 10.3 Agent deliverables

- Baseline audit (existing structure, language/framework, detector, storage, export mechanism, known bugs, supported runtime).
- Migration/backup plan and explicit preservation/compatibility matrix.
- Small incremental PRs/commits by milestones (see IMPLEMENTATION_PLAN.md), tests & evidence.
- Updated product README, changelog, setup/build/run/release commands, diagnostic guide and original vs new UI screenshots (no sensitive data).
- Short demonstration showing detector event markers and corresponding VEGAS markers at correct frame.
- EXE artifacts for release when ready; keep build reproducible and document signing/licensing.
- An `OPEN_DECISIONS.md` log or section tracking unresolved behavior, especially redetect policy and custom Vegas interchange capabilities.

## 11. Explicit decisions still open for user / audit

1. **Redetect conflict policy** (user will clarify later). Proposal-only safe default; do not merge destructive changes until confirmed.
2. Final detector sample FPS/ROI preprocessing/label recognition depends on existing code and actual game footage.
3. Default pre/post-roll and merge epsilon: preserve current proven defaults until user explicitly approves changes.
4. VEGAS exact marker/project file import technique must be tested with installed version and current working exporter; do not assume direct native `.veg` writing.
5. Which extra event types beyond Kill/HS/No-scope/Death/First Blood will be first-class vs custom.
6. Final render association when Vegas project folder contains other unrelated MP4 sources: proposed ambiguity confirmation.
7. Packaging: Electron vs Tauri after local technical audit; Electron proposed primary.
8. Optional auto folder watch is not part of immediate core acceptance. All social publishing and preparation are CANCELLED by the owner on 2026-10-11.
9. Whether one project can associate multiple `.veg` editing projects; model should permit extensions without breaking records.
10. Whether output clips are media-trimmed files or non-destructive source references: honor existing backend and test both as supported.

## 12. Out of scope for first stable release

- All publishing and publication preparation for Instagram/YouTube, including any future account or scheduler integration (CANCELLED by the owner on 2026-10-11).
- Claims of frame-perfect detection without measured validation on representative recordings.
- Server/cloud multi-user collaboration.
- Changing gameplay/mod files or game anti-cheat.
- Unrequested deletion/migration of source videos.
- Changing existing data schema irreversibly or dropping functioning VEGAS support.

**Definition of success:** Scan once → new videos receive detection; user can efficiently review and correct events, merge into logical clips with timestamped markers; mark videos DONE, select and export VEGAS-ready clips with precisely labeled event markers; see validated final renders in the project; use all of this as a robust Windows EXE without losing previous projects or features.
