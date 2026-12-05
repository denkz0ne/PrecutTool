# Implementation progress
Status as of **2026-10-10**. Approved desktop workflow redesign is implemented in local 0.6.0, with source integration tracked in PR #15.
| Phase | Status | Evidence | Next action |
| --- | --- | --- | --- |
| 0. Audit and source migration | **COMPLETE** | `docs/BASELINE_AUDIT.md`; source hash manifest; migrated app HTTP 200/media 206; VEGAS 21 snapshot reported Complete | Baseline preserved; no app-data migration applied to the original installation |
| 1. Detector event accuracy and merging | **COMPLETE** | Synthetic and local real-footage acceptance: kill/assist/bot coexistence and Bot Kill-only suppression; distinct kills at 4.0/19.0/76.5s; known example emits Kill + Headshot + First Blood at 86.5s and Death at 93.0s. Three kills remain separate where windows do not overlap. In real VEGAS Pro 21 the saved/reopened project verified Kill, Headshot and First Blood at timeline 10.000s and Death at 16.500s, matching source 86.5s/93.0s. Real footage and `.veg` files remain local scratch only; original source database hash was unchanged. | Complete |
| 2. Incremental scan/auto detection/redetect | **COMPLETE** | Manual scan queues new videos idempotently; changing files are deferred; redetection saves a persistent proposal without touching current data; pending/interrupted jobs recover from SQLite. Authenticated pause/resume preserves waiting jobs and lets the active video finish. Packaged 0.2.0 pause/resume passed; worker tests confirm first-result review while next video analyzes, queued cancellation/retry exactly once, and failure persistence/retry. Packaged 0.3.0 restores persisted detection errors, returns them in the API, displays them as escaped UI tooltips, clears them on retry and downloads redacted diagnostics. New packaged redetect acceptance compares current/proposed events and clips, confirms the retained selected clip and preserve-edits message, confirms apply remains unavailable, and verifies unchanged DB data plus pending proposal after app exit. Full suite: 118 tests + 159 subtests. | Complete |
| 3. UI/Review workflow redesign | **COMPLETE — LOCAL 0.6.0** | Approved Review v2 and Project/Export/Settings implemented. Packaged 1600×950 and compact/tall/wide captures and comparison: `docs/ui-redesign/acceptance-0.6.0/README.md`. Actual operations verify 3-video context, clip edits/tags/state/bounds, match changes, proposals/new markers, DONE→UnDONE/DRAFT, responsive scale 0.8–1.5 without page zoom, 5,000-row virtualization and real app restart. Native source-port changes use stable profile context with graceful flush. | Source CI/merge gate tracked in [PR #15](https://github.com/denkz0ne/PrecutTool/pull/15), then close issue #4 |
| 4. VEGAS export and marker fidelity | **COMPLETE** | Previous real VEGAS Pro 21 marker roundtrips and export history remain verified. For 0.5.0, a synthetic 120 FPS/480-frame source was exported and reopened in VEGAS Pro 21 at 30 FPS (`PlaybackRate=0.25`, saved timeline length 16.000s) and 60 FPS (`PlaybackRate=0.5`, length 8.000s). The bridge readback now checks saved playback rate and timeline duration as well as markers. | Complete |
| 5. Final render discovery + playback | **COMPLETE** | Packaged 0.3.0 UI acceptance: opening the project page automatically scanned and rescanned after the stability interval; two arbitrarily named synthetic renders appeared as playable candidates, remained after app restart, and a registered source MP4 remained in the video library while excluded from Final Renders. Exact SHA-256/size source relinking preserves clip data; packaged Review UI smoke verified path and selected clip range/status/tag after app exit. This satisfies Gate P5. | Optional follow-up polish: render move/relink, folder reveal and thumbnail caching |
| 6. Settings, statistics and diagnostics | **COMPLETE** | Global/project/batch VEGAS settings persist; startup restores the last active project. SQLite schema versions reject newer databases before DDL; 0.5.0 adds an additive v2 match archive migration. Offline restore validates an isolated backup copy, preserves current app_settings, snapshots the active DB, atomically swaps, quarantines WAL/SHM sidecars, startup-checks integrity, and rolls back on failure. Packaged restore/cache safety acceptance passed. Current Python suite: 154 passed, 161 subtests; desktop suite: 19 passed. `npm audit --omit=dev` reports 0 vulnerabilities. | Complete |
| 7. Windows standalone EXE | **COMPLETE — LOCAL ONLY 0.6.0** | NSIS: 280,182,839 bytes, SHA-256 `DECFC91B9FBF857ACB40E2CE444FA844E74260D915221B027A3CBC39E89F866E`; portable: 279,962,838 bytes, SHA-256 `987E97FEB4B8B5F29057621EB78418DD67F3C478F1F51D5B95526E69AEE56912`. Both unsigned. Packaged native UI/restart acceptance passed; HTML/CSS/JS bytes match source. Synthetic 120 FPS→30 FPS export at 0.25× saved/reopened in real VEGAS Pro 21 with marker fidelity; Used/history survived packaged restart. No binary upload or GitHub release. | Local installer/portable EXE only |
| 8. BlockFront match pairing and configurable clip naming | **IMPLEMENTED — LOCAL 0.5.2** | Added the BlockFront API client, cached match archive, UTC interval pairing, uncertainty-aware suggestions/manual choice, persistent confirmed match snapshot, settings for UUID/padding/template, and clip-name placeholders including `{map}`. Detector fixes treat embedded/NVIDIA filename timestamps as video end times, use a five-second tolerance on both boundaries, upgrade already-indexed NVIDIA records on app startup, backfill missing metadata during import/restore, and save current settings before “Sync matches” reads the UUID. Synthetic regression case parses NVIDIA local time and proves an indexed video gets an API match candidate after application startup. Full verification: `py -3.12 -m pytest -q` (164 passed, 161 subtests); `npm run test:desktop` (19 passed). | Complete; enter UUID once, then Sync matches saves it automatically |
Historical 0.5.2 milestone: Local PrecutTool 0.5.2 release artifacts are built under ignored `dist/`; source PR #12 was merged at `b32f9e2`, and PR #13 was merged at `7f15e53`. Windows CI run #38 passed after rerunning a transient Windows SQLite file-lock failure in an existing queue test. Source PR #10 remains merged at `bc8d93c`; issue #11 closed with that earlier feature merge. No GitHub release or binary upload was made. The repository remains private and the Windows EXE stays local. The full UI redesign is intentionally separate in [issue #4](https://github.com/denkz0ne/PrecutTool/issues/4), which specifies a compact, flat, modern Windows 11-inspired native desktop design. Both binaries are unsigned. Runtime dependency audit reports 0 vulnerabilities; the full development dependency audit has 8 moderate build-only transitive findings, including `sprintf-js` with no patched release listed.
Agent: modify these statuses only after demonstrable code and test evidence. Track branches/PRs, blockers, dated links, migration reports and screenshots in this file.

Verification note: one initial packaged smoke used the default Windows profile because APPDATA did not redirect Electron. That brief startup wrote runtime.yaml under the default precuttool-desktop profile and opened its configured database; I stopped only the test-installed app processes and did not inspect or intentionally edit that database. I cannot claim that startup made no database-side effects. Subsequent acceptance uses the explicit PRECUTTOOL_USER_DATA override and synthetic profiles.

## 0.5.3 detector proposal acceptance fix

The user's selected recording showed `Detection complete … 4 events, 2 proposal` but no clips. Root cause: videos with existing event rows are redetected into a proposal by design, and the proposal panel accidentally used the CSS class that hides status text, so the proposal could neither be reviewed nor accepted from the UI. The Inspector now visibly reports proposed event/clip counts and offers an explicit “Create proposed draft clips” action. Accepting appends only missing events and clip ranges, preserves all current clips/manual edits, and marks a proposal applied so the same proposal cannot be accepted twice. Regression coverage: `tests/test_detection_proposals.py`; review template assertions updated. `py -3.12 -m pytest -q`: 165 passed, 161 subtests; `npm run test:desktop`: 19 passed. The local 0.5.3 installer and portable EXE built successfully. Packaged-server smoke served the updated Inspector and accepted a synthetic pending proposal via HTTP, returning one added event and one draft clip; synthetic profile only. Installer (280,144,044 bytes, SHA-256 `1A24D64654EEFF47F3182A22F1F6F9CEC1FF39349AC9CC95E9B400B15D8CF25A`); portable EXE (279,914,243 bytes, SHA-256 `5A8348D7508A7FE5E2583CAA384451C2A7F278ECED62F917C64B66A35DA16A49`). Hash manifest: ignored `dist/SHA256SUMS-0.5.3.txt`. Existing installed app was not replaced, and the user's video/database were not modified.

## 0.6.0 desktop redesign milestone

Evidence and reference comparison are in `docs/ui-redesign/acceptance-0.6.0/README.md`. Python: 168 passed + 161 subtests; desktop: 19 passed; browser and packaged native acceptance passed. The new UI keeps existing source/detector/export behavior and adds a stable-profile UI context key without DDL/schema migration. Source event markers refetch after proposal acceptance; batch rate summaries update immediately. A fresh code review and follow-up found no remaining Important/Critical issues after fixes. A real VEGAS Pro 21 export used a synthetic 120 FPS source, 30 FPS project and 0.25× playback, with a kill at source 13s mapped to timeline 28s for an in-point of 6s. Saved history and Used were verified after app restart. Existing owner videos/databases/VEGAS projects were not used for acceptance.

CI now also generates synthetic movies and checks the UI. The initial run passed Python/desktop and failed at UI bootstrap on the hosted runner. Synthetic generation now uses the bundled deterministic software OpenH264 encoder, verifies actual frame counts and distinct videos, and records bootstrap diagnostics/server logs. Source integration and final CI result are tracked by PR #15. No product encoding or detection algorithm changed for this fixture adjustment.

CI bootstrap compatibility: the hosted runner installed a newer Starlette whose TemplateResponse signature rejected the old positional call. The real entry point now uses explicit request/name/context keywords; a real HTML-entry regression covers it. Pinned desktop runtime and current CI dependencies share this call. The UI fixture uses verified software OpenH264 movies so every test source has its expected frames.

## 0.6.1 — issue #16 follow-up

Preservation checklist: existing clips, tags, bounds and states; independent export selection; safe redetection proposals; project filter/context; source-frame timeline; all-source-frame VEGAS export; native editing and window commands. No owner database or schema migration was performed.

Root cause: renderVirtualRows restored focus using focus(), which scrolled the focused row back into view. focus({preventScroll:true}) retains focus without fighting wheel scrolling. Library clip rows now have matching 82px geometry at UI scale 1 and include a cached event-frame preview, clip name, type summary, tags/state/time/duration. The dense table below the timeline retains its thumbnail-free 30px rows.

Batch detection uses independent source checkboxes and existing per-video queued endpoints; unique project video IDs deduplicate clip selections. All targets refer to the active project, regardless of search filter. Missing sources are excluded. Errors/already-queued counts are visible and retries remain available. Existing events/manual edits still produce pending proposals.

Keyboard settings have 63 configurable application actions, conflict and reserved-key validation, disabled unassigned commands, reset defaults and persistent app_settings storage. Native menu scale actions remain available, renderer bindings control keyboard scale; browser zoom is prevented. Binding scope is workspace-specific except navigation/global actions; text/control guards prevent accidental edits. Arrow hold retains original seek semantics.

Observed on isolated synthetic profile via actual UI: clip thumbnails/types/tags shown; selected clip library scrolled to scrollTop 742 (maximum 742) without snapping; source selection changed button to Detect selected (1); saved Play binding B survived reload. Detect all queued three source videos, queue pause worked; Detect selected subsequently queued one unique video. Browser console contained no captured errors. No additional automated tests were added or invoked in this change; the pre-existing CI workflow remains the repository gate.

Build note: npm build:win attempted to recreate the shared venv while the diagnostic server was using it, causing permission denied. Reused the existing pinned build environment with scripts/build_server.py, then package the unchanged bundled FFmpeg with electron-builder. Local version 0.6.1; no GitHub binary release.

## 0.7.0 — Open issue reconciliation

The owner authorized processing remaining issues through the local release. Issues #1, #3, #6 and #8 were reconciled/closed with baseline, packaged acceptance and successful 0.6.1 CI evidence. Remaining feature work addresses #2, #5, #7 and #9. Preservation/design inventory: docs/agent_tasks/open-issues-workflow-followup.md.

Detector preferences are validated, inherit config → global → project, and are snapshotted at job start. Actual score-HUD sampling/ROI/OCR thresholds/read interval, detector confidence, supported event classes, pre/post clip padding and overlap epsilon are connected to the existing worker. Defaults retain 10s/3s padding and current sampling/thresholds. No owner data or schema migration was performed. Project profiles live in existing settings_json, so ordinary settings edits preserve them and project backup/restore carries them.

Export adds small clip previews/tags, named reusable canvas/FPS presets, global/project filename pattern, optional executable preference and exact marker labels. The original type remains in JSON/TSV; an optional seventh MARKER column carries literal labels, while legacy six-column rows retain automatic labels. Unique numbered .veg naming, preflight snapshots and Used/history semantics are retained.

Local publishing preparation belongs only to confirmed final renders: title, caption, hashtags, platform, cover time and planned variant notes, draft/ready state, copy, JSON and JPEG downloads. Metadata binds to project/path/size/mtime identity and is excluded from a different restored/replaced render. Nothing posts to accounts or creates encoding variants automatically.

Observed isolated UI workflow: global pre-padding 12s, project 8s persisted after reload; empty post-padding inherited 3s. Ordinary project Save retained the detector override. An unsaved 9s value survived category switches. Named Portrait 30 preset produced 1080×1920/30 FPS live export summary. Confirmed render draft saved and reopened with title/caption/tags/cover 15s/ready state; JSON downloaded and reported uploaded=false. Automatic final-render refresh formerly saved project form fields; that write is removed and explicit source-folder scope is preserved.

Real VEGAS Pro 21: synthetic 120 FPS source, source range 6–16s, two kills at 13/13.5s and headshot at 14s. Saved/reopened 30 FPS project verified markers at 28/30/32s, 0.25× playback and 40s timeline duration. Global custom Frag labels passed first; project literal lowercase kill labels passed second with the new optional marker-label field. Both .veg targets were new numbered files; original videos/owner databases/.veg files were not modified. Export history reported succeeded and Used only after the bridge readback succeeded.

VFR diagnostic fixture: a two-second 320×180 source with 60 FPS then 30 FPS sections had source PTS steps 0.017s then 0.033s. FFmpeg score-HUD sampling emitted media times [0,0.5,1,1.5] at 2 samples/s; the clock is derived from resampled media time rather than original frame ordinal or the container's nominal 60 FPS field. Event timestamp granularity follows configured sampling FPS. Existing classifier/merger/bridge correctness fixtures cover legitimate Kill+HS alongside Bot/Assist, independent repeated occurrences, overlap merging and marker persistence. No additional automated test files were added; the existing source CI remains the integration gate.

Local build target: 0.7.0 installer + portable; private repository, no GitHub binaries. The build uses the existing pinned venv to avoid attempting to replace a running interpreter.

0.7.0 final polish: inherited ROI/event choices update the preview immediately; named presets support slash-containing names; ten newly introduced workflow/publishing commands are available as unassigned configurable shortcuts (73 commands total).

CI installation correction: broad text replacement during the 0.7.0 version bump had also changed transitive source-map metadata without its matching integrity hash. Restored all dependency entries from the verified main lockfile and updated only the root application version. Shipped app code and runtime dependencies are unchanged by this correction.

Owner requested fresh verification of every issue. Added eight workflow and four durable-export regressions, including actual VFR media generation/PTS checks. Full Python: 180 passed + 161 subtests; desktop: 19 passed. Issue audit: docs/ISSUE_ACCEPTANCE_AUDIT.md. The audit found that successful exports removed prepared media while .veg still referenced it; persistent numbered media folders now retain the sources, reject collisions/staging escapes, and are excluded from source/final scans. Preflight public settings remain compatible, with advanced export defaults separate. Local match start/end display now completes issue #11 presentation.

Packaged 0.7.0 baseline native acceptance passed, including real close/relaunch, editing, project/video/playhead context, 5000-row virtualization and responsive scale. A subsequent advanced→basic Settings switch exposed a visibility-attribute regression; removed the redundant hidden flag and added the exact switch into browser/native acceptance. The same entry now checks all 73 command controls.

## 0.7.1 — Manual range and late reward repair

Read-only local recording verification: six atomic events at 22.5, 86 and 91 seconds, composed into two clips retaining four late markers. Originals and owner database unchanged. Regressions cover suffix rejection, cooldown loss and spelling duplicates. Browser acceptance verifies reverse interval drag, cancel, numeric boundaries and saved new clip preservation. Full existing UI acceptance passes. Context-menu and review-state UX plans remain open as #19 and #20.

0.7.1 verification: 185 Python tests + 161 subtests and 19 desktop checks passed. Real packaged EXE passed the dedicated range acceptance and the full desktop UI suite, including actual close/relaunch, scale/ratios and 5,000-row virtualization. Local installer and portable builds completed.

Independent review resolved: notification identity retains counts/context plus classified event types; excluded rewards reset comparison. Draft range invalidates on project/source changes and preserves metadata across refresh. Regressions cover each case.

## 0.8.0 — Approved Lightroom-style review and global Space

Issue #20 direction updated from user feedback. Implemented a persistent icon/text flag strip between video and timeline: Pick/Reject/Clear/Maybe, previous/next and reviewed-video action. Removed competing inspector status controls. State-only API preserves ranges/title/tags/notes, successful export_count remains visible independently of decision, and rejected clips are excluded from default Export lists.

Global Space works with row/button/checkbox focus and across workspaces, without selection. Ctrl/Shift+Space toggles focused batch selection; text inputs and shortcut capture remain native. Holding Space does not retoggle. Default X/C trim bindings retained; 74 configurable commands.

Verification: 192 Python tests +161 subtests; 19 desktop checks; packaged full UI/scale/ratio/5000-row/restart suite, dedicated manual-range suite, and flags/global-keyboard suite with actual close/relaunch passed. Schema2→3 snapshot/reconnect tested on synthetic data, original owner profile untouched. Independent review completed after retry. Fixed late metadata-save and export-completion decision overrides, and native Space activation with disabled/rebound playback. Four parameterized API regressions preserve decisions and immutable manifests; reviewer confirmed no remaining substantive issues.

Final UI race gate: an intentionally held older highlight response reproduced UI Selected while the database was Draft. Confirmed-decision revisions now merge only newer local decisions into older responses, preserving source identity and continuing other data updates. Forced stale-response test passes; independent reviewer confirmed the revision logic.

2026-10-11 shipping check: packaged full UI, range, flags/restart suites passed. CI exposed a preflight assertion that supplied timeout as the JavaScript argument rather than Playwright options, leaving its default30s. Corrected the argument position, bounded real-media preparation at180s and fail early on explicit preparation errors; no preflight mocking.

CI full workspace and range gates now pass. The remaining keyboard test changed only an in-memory binding while a metadata reload restored persisted settings. Switched the test to real persisted settings updates and completion of prior metadata writes, matching the user workflow; no playback behavior relaxed.

## 0.9.0 — Complete approved contextual workflow; publishing cancelled

Issue #19 implements a shared accessible controller with right click, Shift+F10/Menu key and ellipses for all supported record types. Opening never seeks/selects/drags; commands target clicked records. Native text editing remains intact. Menus scale, clamp and scroll, expose unavailable reasons, restore focus and retain global Space playback. Clip duplication, event-padded drafts, confirmation before record deletion, counted batch actions and registered-ID Explorer IPC preserve source media/manual edits.

Owner cancelled all IG/YT publication and preparation. Removed UI/dialog, five shortcuts, routes/helpers and future integrations from active plans. Historical stored drafts remain untouched; final-render playback/thumbnails/confirmation remain supported. Core plan status table reconciled with issue acceptance audit.

Fresh source verification: 197 Python tests +161 subtests, 20 desktop checks; full UI/scale/ratio/5000-row suite, manual range, flag/global-Space and dedicated context acceptance passed. Independent review resolved observer idempotence, captured timeline boundaries, legacy marker deduplication, pending-response array replacement and conflicting menu/strip flags. Delayed request regression verifies disabled strip controls and retained unsaved metadata. Native/local artifacts and GitHub CI are final release gates.

0.9.0 native gate: packaged EXE passed full workspace/restart acceptance, manual range, flags/global Space/restart and dedicated context menus. Real preload/main IPC resolves a registered synthetic source, verified with Explorer's invocation captured in the main process to avoid opening an unnecessary window. A test interception initially bypassed desktop authentication; replaced it with a delayed real in-page response so production authentication stays intact. Owner app/profile remain untouched. Local installer and portable built successfully; unsigned per existing local distribution choice.

Final command audit corrected project settings to open its inspector explicitly, exposes actual pause/resume queue commands, and invokes database backup directly. Context acceptance now verifies the visible project settings inspector.

CI passed full workspace/range/flags but exposed context test initialization depending on a previous selected project. The context test now explicitly opens fixture project 1 after global data loads, with diagnostic screenshot/state on failure; packaged context acceptance passes. Production code/binaries unchanged.

## 0.10.0 — Owner-requested preview gestures and timeline navigation (2026-10-13)

Left preview click toggles play/pause; holding pauses immediately and steps forward after500ms, then every500ms. Right click steps back immediately and repeats every500ms. Preview receives focus; its context actions remain available through ellipsis/keyboard. Q/W or configured frame bindings step immediately and repeat every100ms independent of OS key repeat. Source-FPS frame alignment retains120/60/30 precision, including fractional playback positions. Release, Escape, cancellation, focus loss, source/workspace changes and menu opening stop timers. Text fields/capture/dialogs/menus remain native and protected.

Wheel zoom anchors pointer time; right-aligned +/-/Fit controls are above an adaptive upper ruler. Horizontal viewport preserves full-duration trim/range/event geometry. Cursor following is disabled during handle/clip/range dragging. Source changes reset Fit; UI scale changes elements/text. Subsecond sources now map their complete duration to full width. Three configurable zoom commands bring the total to72. No schema/data/source/VEGAS migration.

Source evidence: new navigation test passes click/hold/repeat/release/cancel/blur/Escape/workspace/source changes, custom binding,120/60/30 boundaries, fractional frame alignment, native text/focus, zoom anchoring at0.8/1/1.5 scale, zoomed draft drag/handle scroll guard, upper ruler/Fit and subsecond mapping. Full existing UI/scale/ratio/5000-row, range, flags/Space and context suites passed;197 Python tests +161 subtests and20 desktop checks passed. Independent read-only review found no remaining substantive issue after menu/handle safeguards. Native package and CI are final gates.

0.10.0 packaged acceptance: full UI/scale/ratio/5000-row/restart, range, flags/Space/restart, context and new navigation suites passed in the real isolated EXE. Initial new-test probes ran before startup globals/context restoration or waited for buffered data before demanding a frame from a metadata-idle video. The test now waits for complete bootstrap, seeks an actual frame after metadata, and still requires decoded data before gestures; source and packaged navigation gates pass. Added failure diagnostics/screenshots. Original owner app, database, recordings and VEGAS files remain untouched. Installer and portable built successfully.

Final zoom regression reproduced pointer anchoring overridden by cursor-follow during normal playback. Zoom now captures the current time and cursor following applies to paused navigation, retaining the chosen view during playback. Real-media regression passes. CI timed-hold assertion encountered additional key-down time from command-bridge latency; held-input tests now use Playwright's controlled clock installed before page code, with exact100/500ms callbacks and resumed real time for playback/media/zoom. Each selected source is decoded through actual seeks before interactions, with no media/preflight mocking.

## 0.11.0 — Navigation settings, lower pane and optional combat prototype (2026-10-14)

Implemented #26 with normalized global preferences, strict bounds, explicit Save/Reset and repeat cancellation. Implemented #27 with a dedicated synchronized bottom scroll row, pre-layout measured filmstrip +10% default height invariant under zoom, upper and independent inner splitters, persistence and viewport/UI-scale clamping. Reviewed and corrected settings category actions, pointer capture, relative DB resolution, expanded-strip clamp, source-specific event/history selection, request race guards and rejected-overlay hiding.

Owner follow-ups: `{victim}` naming placeholder is optional and empty when unknown; only accepted current unambiguous manual identity is available through explicit Apply naming pattern, never automatic rename. New VEGAS exports omit exact Kill/Death markers (case insensitive), keeping app observations, other markers and clip regions. Existing .veg outputs are untouched.

#28 remains OPEN: this version delivers a clearly labeled experimental manual-seed local reverse/forward template tracker with independent jobs, cancellation/interruption/retry, source/event/settings fingerprints, stale indication, accepted corrections and bounded source-frame cache. A real synthetic 120fps2.5s301-frame decode/tracking cache is verified with128MiB default. SAM2, automatic target classification, killfeed victim association and automatic shot/aim/first-appearance timing require representative gameplay evaluation and are not claimed implemented. Unavailable reaction metrics remain null/empty; no random or zero placeholder. Manual intervals are labeled as manual and rejected/stale evidence is not displayed as a usable metric.

#29 unified export dialog is owner-requested future-only, excluded from current release. No Rust migration or IG/YT work.

Prepackage checks:238 Python tests +161 subtests,20 desktop tests, source full desktop/scale/ratio/5000rows/restart, range, flags/globalSpace, context, navigation and new panel/opt-in combat/settings checks passed. Final native package and exact-head CI remain release gates. All profiles/media in acceptance are synthetic; original owner installation/database/media unchanged.

0.11.0 final native acceptance: all seven suites passed against the freshly built real EXE in one isolated synthetic profile: full workspace/scale/ratio/5000-row/restart, range, flags/Space, context, navigation, panel layout/preferences persistence, and opt-in combat job/corrections. Source and packaged combat/panel asset SHA256 match. Real VEGAS Pro21 saved and reopened a new synthetic120fps source export at30fps: only Headshot marker remained, Kill/Death absent, one region retained, rate0.25 and length16s confirmed. No original .veg overwritten. Installer/portable built; exact-head GitHub checks and merge remain final delivery gates.

CI compatibility correction: the first exact-head GitHub run installed FastAPI0.143/Starlette1.8, which removed the old application shutdown registration API. Combat cleanup now uses a public APIRouter lifespan composed with the existing application lifespan. A regression verifies shutdown and preserves parent lifecycle. The retired-publishing route assertion uses public OpenAPI paths because latest FastAPI represents included routers without a flat .path. Both the current CI dependency versions and pinned local/build environment pass239 Python tests+161subtests. Final binaries are rebuilt after this correction; first-generation0.11.0 artifact hashes are superseded.


## Issue 28 automatic analysis follow-up (in progress)

Added explicit isolated SAM2 setup, runtime protocol/cancellation, automatic candidate tracking, reverse/forward evidence, calibrated HUD analysis, native-frame refinement, optional pixel-font evidence, batch/after-basic scheduling and proposal review integration. This was subsequently retired by the owner.

Actual standalone installation passed GPU image inference after supplying matching standard-library sources required by TorchScript. A real end-to-end encounter completed, conservatively leaving identity and response intervals unknown. Native 120 FPS refinement initially dropped jittered timestamps; it now retains every original frame and carries a verified object mask into each detail pass. Regression coverage protects against attaching reacquired masks or earlier disconnected visibility to a later target. The exact-shot diagnostic is positive; full real identity/interval and packaged release gates remain pending. No new release or issue closure is claimed.

## 0.12.0 — Local experimental combat-analysis build (2026-10-14)

The optional SAM2 workflow, configurable target-candidate threshold, source-time mask refinement, calibrated killfeed/font evidence, review/correction flow and explicit isolated model setup are included in the local Windows build. The packaged backend smoke check (`PrecutToolServer.exe --help`) and packaged combat UI acceptance passed against a copied synthetic profile. The initial package smoke found that partial `bf_highlight` data shadowed the frozen package; the build now includes the complete source package and the corrected server launches. Source checks: 326 Python tests +161 subtests,20 desktop tests, both source browser combat workflows. Installer: `dist/PrecutTool-0.12.0-Setup-x64.exe`, 280,621,251 bytes, SHA-256 `3B3438F87273B94530863DD81B8F2718CBD27174F06EE951D3B11B264F430F08`. Portable: `dist/PrecutTool-0.12.0-Portable-x64.exe`, 280,401,254 bytes, SHA-256 `04B946483181C54532B8FB8D5FDAC755A2564419086B6A629D090015A234E3AD`. The release EXE was rebuilt from the merged source commit including virtual-row focus restoration. The packaged server smoke and packaged context-menu acceptance both passed on a copied synthetic profile. CI passed on PR #31 (run 38589571921). Both unsigned and local only; no GitHub binary release.

Real-footage gate remains open: on the tested encounter, shot cues were observed, but SAM2 masks disagreed across the scope transition, so target association, victim name and response/kill timings correctly stayed empty. Increasing the diagnostic post-window hit the five-minute analysis cap before a second pass completed. Issue #28 remains open until positive real-footage association is demonstrated; #29 remains deferred as requested. No owner DB, recordings or VEGAS files were modified.

## 0.12.1 — Local Blocklytics API patch (2026-10-22)

Packaged the configurable Blocklytics API base URL and locally stored bearer API key from commit `69f5259` for Windows x64. Installer: `dist/PrecutTool-0.12.1-Setup-x64.exe`, 280,629,776 bytes, SHA-256 `2B798187A67B61DDF347071C01C442771B933E9DBDA540079EC7DA627BF4484F`. Portable: `dist/PrecutTool-0.12.1-Portable-x64.exe`, 280,409,746 bytes, SHA-256 `9D23375FC42522E88CA86BC467F4EB14F4A00BD6AAF6BCF26D1B886129A5957C`. Both are unsigned and remain local; checksum manifest is `dist/SHA256SUMS-0.12.1.txt`. The bundled backend `--help` smoke check succeeded and the packaged app opened against `work/ui-profile`. The full UI acceptance script is stale for this profile: it expected six event markers, while the packaged app correctly loaded seven clips/markers. No live match sync was attempted because no API key was supplied. PR #33 remains open; hosted CI still fails in the unrelated pinned FFmpeg download step before tests. No GitHub release or binary upload was created.

## BlockFront match API migration (in progress)

Updated match sync from the retired `blockfrontapi.vuis.dev` list route to Blocklytics `GET /v1/players/{uuid}/matches`, consuming the camelCase `{data, meta.pagination}` response and every `nextOffset` page. The client uses a configurable API base URL and the required `Authorization: Bearer` API key. The key is persisted locally, masked in Settings, redacted from settings responses, and never included in request errors; redirects are refused so credentials cannot be forwarded to a different host. Blank key input retains the saved key; an explicit checkbox clears it. New API `mode` and `team` map onto the existing `game` and `player_team` storage fields while `mode` is also retained. Existing match IDs, database layout, archive and confirmed association snapshots remain compatible; failed sync leaves the previous archive intact. Nullable match time/duration are preserved as unknown and are excluded from automatic time matching; the picker and interval summary now label missing time instead of showing `Invalid Date` or a fabricated zero-length interval. Schema and pagination contract were checked against the official API docs/OpenAPI; live endpoint success still requires the owner's API key. CI remains blocked before tests by the existing unavailable FFmpeg download in the workflow.

## Review responsiveness and repeated HUD rewards

- Track reward types independently across OCR observations, limit OCR and decoder threads, and refresh detection indicators without rebuilding the clip editor on each poll.
- Delete video is visible beside Add clip and at the end of the video menu. Review hides the source immediately and restores it if deletion fails.

## 0.12.2 — Review clip library

- Review Clips combines text, tag and state filters. Individual, range and filtered selection feed the existing batch review and export actions. Source detection selection is available in Videos.
- The Windows installer leaves FFmpeg and FFprobe external. PrecutTool can use an existing configured pair or find both tools on PATH, and offers setup when they are missing.

## 0.12.3 — SAM2 progress

- The inspector shows queue state, analysis stage and elapsed time. SAM2 progress is approximate. Remaining time uses previous comparable analyses from the same source.

## 0.12.4 — BlockFront Stats match source

- Import recent matches on demand from the public player page and its UTC match details. Records without verified duration remain available for manual association. The global switch disables match queries and hides the dedicated review and export controls.

## 0.13.0 - Incremental scan and detection queue

The desktop scans the restored project once per launch. Known paths bypass probing and hashing. Existing content returned by the database never counts as a new import. The detection manager supports selective and bulk cancellation without deleting source media or saved events.

### Network folder scan and Review timecode

The desktop inventories supported paths before opening new media. Known paths are skipped. Duplicate content can be recognized by filesystem identity or by SHA-256, with verified duplicate paths cached until their file metadata changes. New videos retain SHA-256 for exact relinking. Each import commits its queued detection job before the worker is notified.

The Review toolbar shows source-relative frame timecode driven by the playhead and displayed frames. Integer rates above 100 FPS use three frame digits, and 29.97/59.94 FPS use drop-frame numbering.

Preview zoom uses a clipped display transform. The drawn rectangle follows the pointer; the applied crop fits that rectangle at the source aspect ratio up to 8×, and pan stays inside the frame. Right-click and source changes restore the full view. Mouse stepping in the picture is replaced by these gestures; keyboard and transport frame controls remain available.

## Layout, MCP and performance foundation (#40–#42)

The [verification record](EPICS_40_42_BASELINE.md) covers the initial VEGAS API audit, normalized layout geometry and tests, an isolated MCP SDK transport probe, and synthetic CPU/D3D11VA decode measurements. Native VEGAS roundtrip, MCP application integration, and end-to-end OCR benchmark parity are still open.

The optional development MCP endpoint now mounts on the existing review backend at `/agent/mcp`. Its initial tools list projects and clips and report detection queue status using the same readers as the desktop API. A separate token enables it on loopback. Windows CI checks routing, authentication and live data against an isolated SQLite fixture.

The Layouts dialog can edit and preview source and output rectangles from a Review frame. SQLite stores immutable preset revisions and the active revision, with stale-write protection and archive support. Assembly-to-VEGAS export remains separate from preset editing.

The diagnostic `benchmark SOURCE` CLI runs the existing OCR and highlight assembly over an isolated excerpt. It validates D3D11VA decode, checks event and highlight parity, and compares repeatable results against the tuned CPU path. It emits a recommendation without changing production settings or writing project data.

## Issues #40–#42: December assembly checkpoint

Work on #40 is still in draft PR #43. The Assembly workspace stores ordered clip and layout revision references, supports keyboard and pointer reorder, trims the original Review clip with an expected-bounds check, and renders a composed sample frame using resolved geometry. Canvas dimensions are saved with the draft; changing aspect requires a matching layout. The assembly preflight hashes the ordered manifest, geometry and source file stat data; changed inputs require a new preflight. The native bridge receives source crop and destination geometry, emits grouped editable Vegas events/tracks, and checks saved timing, layer geometry and markers on reopen. The legacy export remains a separate entry point. The Layout Editor has locked output sizing through its percent input, four selectable source aspect locks, and bounded undo/redo.

Validation so far: the native assembly C# script compiled with .NET Framework 4 csc against the installed VEGAS Pro 21 ScriptPortal.Vegas.dll. A Python smoke exercise emitted layer rows and an explicitly enabled Kill marker. Assembly Python and JavaScript syntax checks passed. Starting the installed VEGAS executable against a synthetic source from this environment produced no .veg, screenshot or result file; native save, reopen and rendered placement remain unverified. No existing project or recordings were modified. Exact-head full Windows CI is required; new pushes cancel superseded runs.

Remaining release gates: native assembly render parity and save/reopen, the rest of the documented #40 checklist, MCP workflow and permission coverage (#41), automatic machine/GPU calibration and MCP control plus physical workload validation (#42). No issue has been closed or merged and no final installer has been published.

### Local MCP and calibrated processing checkpoint

The disabled-by-default desktop MCP setting controls a loopback endpoint. Credentials are stored with Electron safeStorage on Windows. The desktop can rotate the token, change editor/image/developer grants, and copy a Streamable HTTP URL and Authorization header; settings apply on restart. The reader can list projects, sources, clips, events, layout revisions and assembly drafts. Explicit editor access adds Review trim/flags, queue/cancel, validated layout edits and revisioned assembly writes. Preview access adds bounded source JPEGs. Developer access adds redacted diagnostics and per-workload processing overrides, limited to measured, equivalent candidates; overrides do not change benchmark evidence.

Performance settings show installed display adapter names and driver versions. The opt-in GPU preference lets the queue run a bounded calibration on an eligible local excerpt when the queue is empty, with repeat measurement and detector event/clip parity. A matching verified recommendation is applied at the next job start; the detector retries the entire failed hardware scan on CPU. CPU/GPU recommendations, revisioned overrides, and driver/FFmpeg/workload invalidation are covered by isolated profile regressions. Real six-second H.264 synthetic decode at 1080p60 using FFmpeg 9.0.2 measured medians 0.168 s (CPU 8 threads), 0.992 s (D3D11VA index 0), 2.979 s (D3D11VA index 1). Both GPU paths decoded the expected frame count but did not match raw CPU pixel hashes. This decode-only sample is not evidence that either GPU is faster or that actual gameplay matches the CPU detector.

Remaining work includes validating the full detector and packaged desktop on representative media/hardware, the remaining #41 workflow and high-risk operation plan coverage, and a real #40 VEGAS save/reopen with visual parity. The foundation was merged through PR #43. No final release or installer published.

### Project paths and basic detection

- #28 and #29 were cancelled. Removed advanced combat analysis from Review, Settings, backend routes, model setup and packaging. Older profiles retain their saved media, events, clips, and export history.
- #36 uses the project work folder for relative outputs and shows saved absolute paths. Untouched legacy destinations are retained when project settings are saved.
- #37 remains open for owner verification on mapped and UNC SMB paths.

### Unified VEGAS export workspace

The Export view includes clip selection, layout playback, and an autosaved hard-cut sequence. Trim stays in Review. Returning to Export restores the selected clip, time, filters, and zoom. The native VEGAS bridge still builds the edit-ready project from the assembly manifest.

### Shared VEGAS assembly tracks and MCP project management

The owner opened an Assembly export in VEGAS Pro 21 and identified separate track stacks per clip. The bridge now shares lanes by layer depth relative to MAIN, uses a dedicated background lane, and stores each clip's placement at its start using held Track Motion keyframes. Save/reopen checks verify lane counts, per-event timing, crop, placement, opacity and FX. The revised export still needs native visual acceptance.

PR #46 added the MCP Management grant, source reassignment and hash-checked Relink while preserving source IDs. See [MCP application operations](MCP_APPLICATION_OPERATIONS.md) for the scope and native host limitations.


## Update 2026-12-05 — Layout navigation and local MCP parity

PR #48 makes Layouts a first-class left-rail workspace. Switching to other workspaces hides the editor while preserving its draft and selection state. MCP now uses one authenticated full-control connection with no per-operation scopes. It dispatches every registered application API route through the same handlers as the UI, exposes diagnostics and application logs, and provides desktop-only restore, cache, reveal and restart operations through the authenticated host bridge.

Database access includes bounded read-only queries and backed-up writes against an explicitly selected local SQLite file. Atomic batches support up to 100 parameterized statements and roll back as a unit after SQL, integrity or foreign-key failures. Ordinary Precut records should still be changed through application operations so their derived state and notifications stay consistent.

PR #48 verification is in progress. Do not mark the remaining external acceptance as complete without evidence:
- #37 needs a real Windows rescan through a mapped SMB drive and UNC path. Automated tests cover path identity and cross-form rescans.
- #40 needs a save/reopen and visual review of the generated project in VEGAS Pro.
- #41's GUI/API parity is implemented in the MCP bridge. Real-client multimodal workflows and the broader project-merge planning/rollback scenarios still require separate acceptance.
- #42 requires measurements on a supported physical GPU. CI exercises CPU and mocked capability paths only.


## 0.13.4 — stable MCP endpoint and Electron startup repair

The 0.13.3 packaged Electron main process contained escaped template delimiters in five restore/path operations, causing a startup SyntaxError before the application window opened. The source now uses valid template literals, and CI parses the main process extracted from the built `app.asar`.

The local service now uses the established loopback port 58545 so existing Codex MCP connection settings remain valid after restarts and upgrades. If another process owns that port, startup reports the conflict instead of silently selecting a new address. The MCP bearer token remains encrypted in the existing user-data profile and only rotates through the explicit rotate action.

The mapped-drive/UNC identity implementation and regression tests for #37 are present. Real SMB share rescans still need verification. #40 remains open pending VEGAS save/reopen and visual review.

## 0.13.5 — VEGAS script-host compatibility

The owner’s VEGAS Pro 21 test export failed while compiling `BuildBlockFrontProject.cs` because the script host could not resolve `HashSet<T>`. Assembly track-slot duplicate detection now uses `List<int>`, which is available in the host’s default references. A regression test prevents reintroducing the unsupported type.
