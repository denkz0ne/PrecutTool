# Open decisions & technical verification ledger

This file lists **unresolved** decisions, not assumptions to be implemented as settled requirements. Agent must update with tested results and ask the user only when a meaningful decision cannot be deferred.

| ID | Topic | Current safe direction | Resolution owner |
| --- | --- | --- | --- |
| D-01 | `Redetect` handling of manually edited events/clips | Implemented safe default: redetection stores a separate pending proposal with baseline/proposed event and clip data; current events/clips remain untouched. Applying a proposal stays disabled until the user chooses the conflict policy after reviewing the UI. | User, after proposal preview |
| D-02 | Existing detector architecture and actual video HUD observations | Audit source and collect permissioned test clips; preserve old detector until replacement is better. | Agent |
| D-03 | Default pre/post event padding | Preserve existing values unless user changes them; spec's 5s/4s is illustrative, not authorized migration. | Agent then user |
| D-04 | Dedup vs true successive kills | Synthetic tests now prove distinct nearby timestamped observations survive. The detector no longer collapses events by proximity alone; recording-based OCR repeat/animation behavior still needs validation before choosing a stronger dedupe identity. | Agent, with representative recordings |
| D-05 | Which existing states/tags/hotkeys must be preserved | Audit local app and document full compatibility map. | Agent |
| D-06 | Direct VEGAS project timeline/marker implementation | **Acceptance complete.** Current bridge exports each occurrence as a VEGAS project marker and retains clip regions. Local Pro 21 save/reopen tests verified three synthetic markers, then a real gameplay clip with Kill + Headshot + First Blood at source 86.5s and Death at 93.0s (VEGAS timeline 10.000s and 16.500s). Fresh 0.3.0 packaged UI acceptance used two isolated synthetic videos in real VEGAS Pro 21: the first clip's two kills and headshot persisted at timeline 1.500s, 1.750s and 2.000s; the second clip's Death persisted at 6.000s. The bridge reopened each saved project before reporting success and logged all four verified positions. Cross-video batch save/repeat produced distinct non-overwriting `_export_1.veg` and `_export_2.veg` files, durable successful history, successful-only Used status, and a manual Used→Selected rollback through the UI. | Agent |
| D-07 | VEGAS name conventions, project naming defaults | User-adjustable templates; select initial defaults based on current exporter. | Agent then user |
| D-08 | Export output media policy | Prefer non-destructive references/current working behavior; expose alternative only if supported. | Agent |
| D-09 | Final render identification when mixed with raw MP4 media | Implemented initial safe workflow: scan only linked VEGAS/render folders after file stability, exclude registered raw inputs, persist candidates, and require user confirmation before classifying a render as final. Packaged 0.2.0 explicit Refresh found two arbitrarily named synthetic renders after stabilization, omitted a registered raw MP4 in the same folder, played a render in the project UI and retained both candidates after app restart. Raw source relink requires a missing original path and exact content hash/size match; packaged relink smoke verified clip range/status/tags survive app exit. Final-render move/relink, folder reveal and thumbnail caching remain outside this acceptance smoke. | Agent |
| D-10 | More event classes (streak, multikill, grenade) | Profile extensibility; do not promise full detector support without fixtures. | User later |
| D-11 | Electron versus Tauri | Electron selected for the first Windows shell. Local smoke verified the embedded app window and bundled authenticated backend; media/VEGAS acceptance still gates release. | Agent |
| D-12 | Packaging format and auto-updates | NSIS installer and portable EXE both build with distinct filenames. Isolated clean-profile first-run and 0.1.0→0.2.0 upgrade preservation pass. Auto-updates and code signing remain future work; uninstall behavior and full P7 acceptance remain open. | Agent |
| D-13 | Publication to Instagram/YouTube | Future milestone, not part of first EXE release. Prepare metadata pipeline but no unverified automatic uploads. | User later |
| D-14 | Associated multiple `.veg` files | Data model should allow future support; review exact desired grouping after first prototype. | Agent then user |
| D-15 | BlockFront match-to-video association (issue #11) | Schedule after P7 release. Cache matches idempotently; compare in UTC; never silently assign when recording time is uncertain or multiple matches overlap; preserve confirmed metadata when API history expires. User issue permits configurable padding, while timestamp confidence thresholds and default padding remain to be chosen during that phase. | Agent after P7, then user for defaults |
| D-16 | PrecutTool product license and distribution | **Resolved for personal use:** owner chose a private repository, no PrecutTool product license, and local EXE only; the app will not be distributed. Third-party license notices cover bundled components only. Reopen this decision before any future distribution. | Owner |

## UX questions to validate from a working prototype

- Should Reviewed DONE videos be hidden by default or visible as a collapsed group?
- When starting Review, prefer next NEW automatically, or resume last DRAFT? Proposed: resume last active, option to jump to next new.
- Should clip `Candidate`/`Selected` selection be a status field or a separate sort/grouping filter? Spec uses existing statuses and separate batch export checkboxes.
- What if a source video's original file is moved? Proposed: `Relink` and project-level folder remapping.
- How much confidence/recognition debug should appear in normal Review? Proposed: basic confidence chip only, full detector evidence under Diagnostics.

No change to legacy data and no destructive choice should be made from these open questions.

- **2026-10-10 — Local restore preference behavior:** database restore imports project records and project-level settings from the selected backup while preserving current global app_settings (including last active project selection) from a verified current snapshot. This implements the previously authorized preservation scope. No open decision remains.
