# Implementation progress

Status as of **2026-10-09**. The legacy app source has been audited and copied as a recoverable baseline; feature work is in progress on `chore/import-legacy-source`.

| Phase | Status | Evidence | Next action |
| --- | --- | --- | --- |
| 0. Audit and source migration | **COMPLETE** | `docs/BASELINE_AUDIT.md`; source hash manifest; migrated app HTTP 200/media 206; VEGAS 21 snapshot reported Complete | Baseline preserved; no app-data migration applied to the original installation |
| 1. Detector event accuracy and merging | **IN PROGRESS** | Synthetic regression coverage plus one local 95s gameplay recording: correctly separated Kill and Headshot at 86.5s; unrecognized “Match Karma” OCR retained as diagnostic-only; debug output and scratch-DB run completed | Validate true adjacent kills/bot+assist co-occurrence and confirm event markers through VEGAS export |
| 2. Incremental scan/auto detection/redetect | **IN PROGRESS** | Manual scan queues new videos idempotently; changing files are deferred; redetection saves a persistent proposal without touching current data; pending/interrupted jobs recover from SQLite; 60 tests + 104 subtests pass | Changed-file review, pause/retry state UX and full visual/runtime review of queue + proposal diff |
| 3. UI/Review workflow redesign | **IN PROGRESS** | DONE→UnDONE now reopens as DRAFT; isolated browser smoke verified a side-by-side current/proposed event/clip summary and preserved-current-data message | Full video queue/inspector workflow, keyboard edit persistence and missing-media recovery |
| 4. VEGAS export and marker fidelity | **IN PROGRESS** | 59 tests + 104 subtests pass; local VEGAS Pro 21 saved and reopened a scratch project containing coincident Kill + Headshot markers at 5.000s; official API confirms marker implementation | Three distinct markers (two kills + headshot) and shifted clip source-in acceptance test not yet verified; repeat export guard and batch export history remain |
| 5. Final render discovery + playback | **IN PROGRESS** | 65 tests + 124 subtests pass. Added linked VEGAS/render folders, stability-check candidates, source exclusion, explicit confirm/reject and SQLite persistence. Isolated runtime discovered two arbitrary-name synthetic renders, decoded video metadata, served HTTP range requests, and reopened the list after app restart | Verify move/missing recovery, folder reveal, thumbnail caching and playback on representative user outputs |
| 6. Settings, statistics and diagnostics | **IN PROGRESS** | Added persisted global toggles for manual-scan auto-detection, render stability/depth, playback volume and UI scale; added safe database/runtime capability diagnostics page; settings API validates input and survives DB reopen | Project/export inheritance, statistics, diagnostics bundle/log handling, cache and backup tools, layout/hotkey/performance coverage |
| 7. Windows standalone EXE | **NOT STARTED** | Spec only | Wrapper decision, packaging, clean-machine smoke tests |
| 8. Social publishing | **FUTURE** | Concept only | User approval and platform decision |

Release is **not ready**: P1–P4 remain incomplete, P5–P7 have not started, and the required packaged Windows app plus end-to-end VEGAS/render validation do not yet exist.

Agent: modify these statuses only after demonstrable code and test evidence. Track branches/PRs, blockers, dated links, migration reports and screenshots in this file.
