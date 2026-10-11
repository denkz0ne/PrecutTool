# Issue acceptance audit — 0.9.0

Owner requested checking every issue, including closed milestones. Implementation is audited against the issue body and current code; original baseline/native evidence is retained instead of repeating migrations against owner data. Final integration, CI and local artifact evidence are tracked in PR #18.

| Issue | Outcome | Evidence / scope |
|---|---|---|
| #1 P0 legacy audit/migration | Implemented and accepted | BASELINE_AUDIT.md, source preservation inventory; subsequent packaged/VEGAS acceptance and current regression suites. No owner migrations repeated. |
| #2 P1 event occurrences/merging | Implemented and accepted | Classifier/merger fixtures; actual synthetic VFR clock fixture now in regression suite; two kills + HS keep three markers; real Pro 21 readback at 28/30/32s. Timestamp granularity follows chosen sampling FPS. |
| #3 P2 scan/safe redetection | Implemented and accepted | Idempotent scan/file stability, durable queue/retry/error state, proposal acceptance preserving current edits, pause/cancel/recovery tests; batch source detection in 0.6.1. |
| #4 P3 desktop workflow redesign | Implemented and accepted | Approved reference comparison and packaged native acceptance under ui-redesign/acceptance-0.6.0; current responsive/large-library/context UI gate. Central Review table remains thumbnail-free. |
| #5 P4 multi-video export/markers | Implemented; 0.7.0 completes missing controls and durability | Independent checkboxes, filters/history/reversible Used; thumbnails/tags, presets, naming, executable and literal labels. Prepared media now persists in a numbered _media folder beside .veg and is excluded from source/final scans. |
| #6 P5 final renders | Implemented and accepted | Prior two-render stability/arbitrary-name/playback/restart proof; current confirmed-render thumbnails/playback and managed-asset exclusion. Render move/relink is optional polish. |
| #7 P6 settings/diagnostics | Implemented within supported integration capabilities | Validated global/project profiles, inheritance/reset/persistence, actual detector controls and ROI preview, presets/marker labels, search and 69 keyboard commands; existing statistics/diagnostics/backup/restore safety. Unsupported candidate-matrix features are explicitly managed in VEGAS. |
| #8 P7 desktop EXE | Implemented and accepted | Bundled Electron/Python/OCR/FFmpeg, secure lifecycle/IPC, installer/portable; isolated packaged UI/restart gate and real VEGAS save/readback. Private, local-only, unsigned binaries. |
| #9 P8 publishing preparation | CANCELLED by owner 2026-10-11 | Removed local preparation UI, five shortcut commands and API routes. Historical stored metadata remains preserved; no YouTube/Instagram integration or scheduling remains in the active plan. |
| #11 API match pairing | Implemented and accepted | Configurable UUID, recent-match cache/upsert without deleting archive, on-detection/manual sync, UTC interval matching/tolerance, trustworthy filename/embedded timestamps, manual corrections; compact local start/end display added during this audit. |
| #16 follow-up library/detection/hotkeys | Implemented and accepted | Focus restored without scroll; event-frame clip previews/types/tags/state; unique source batch selection; 63 original commands + 10 new workflow commands. Scaled keyboard row geometry corrected in 0.7.0. |

## Historical 0.7.0 automated verification

- Full Python suite: 180 passed, 161 subtests passed.
- Desktop suite: 19 passed.
- New workflow regression cases cover scope inheritance/reset, ordinary project-save preservation, validation, slash-containing presets, confirmed-render metadata/identity, exact marker labels, padding bounds and actual VFR decoding.
- Durable export regression covers survival after preflight cleanup, scanner exclusion, no overwrite of existing asset folders, and rejection of sources outside owned staging media.
- Preflight retains the existing public settings contract; extra export defaults are returned separately. A broad version-bump replacement in the lockfile was caught and corrected; all dependency entries match verified main.

## Integration limits

The broad spec's candidate matrix does not imply implemented final encoding, audio normalization, GPU worker scheduling, arbitrary append into an existing .veg, or authenticated social posting. The app exposes actual supported settings and identifies those remaining external operations as managed in VEGAS; social publishing is cancelled. OCR cannot provide unlimited recognition beyond its configured sampling/observation quality.

Original recordings, owner database and original VEGAS files were not modified by this audit. Acceptance footage/profiles are isolated and synthetic; repo evidence contains no owner media or account details.
## Fresh 0.9.0 verification

197 Python tests +161 subtests; 20 desktop checks; source and packaged full UI, range, flags/global Space/restart and context suites passed. Current supported keyboard commands: 69. Issue #20 flags/Space and #21 manual ranges/late-event detection were accepted before #19.

## 0.9.0 remaining scope

Issue #19 completes shared contextual actions for all supported records. Right click preserves selection/playhead; visible ellipses, Shift+F10/Menu key, keyboard navigation, viewport bounds and global Space share behavior. Registered-ID-only Explorer IPC, clip duplication and event-padded drafts preserve media, edits and event markers. Optional zoom/event CRUD/undo remain exploratory, outside accepted release scope.

Issue #9 is cancelled rather than deferred. The active interface/API and five shortcuts are removed, historical settings retained. All eight original core phases are accepted; native/source verification and final CI/release evidence follow in PROGRESS.md.
