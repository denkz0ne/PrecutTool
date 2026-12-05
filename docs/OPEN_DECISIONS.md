# Open decisions & technical verification ledger

This file lists **unresolved** decisions, not assumptions to be implemented as settled requirements. Agent must update with tested results and ask the user only when a meaningful decision cannot be deferred.

| ID | Topic | Current safe direction | Resolution owner |
| --- | --- | --- | --- |
| D-01 | `Redetect` handling of manually edited events/clips | Implemented safe default: redetection stores a separate pending proposal with baseline/proposed event and clip data; current events/clips remain untouched. Since 0.5.3, explicit acceptance appends only missing events and draft clips without replacing current clips or manual edits; the same pending proposal cannot be accepted twice. | User, after proposal preview |
| D-02 | Existing detector architecture and actual video HUD observations | Audit source and collect permissioned test clips; preserve old detector until replacement is better. | Agent |
| D-03 | Default pre/post event padding | Preserve existing values unless user changes them; spec's 5s/4s is illustrative, not authorized migration. | Agent then user |
| D-04 | Dedup vs true successive kills | Synthetic tests now prove distinct nearby timestamped observations survive. The detector no longer collapses events by proximity alone; recording-based OCR repeat/animation behavior still needs validation before choosing a stronger dedupe identity. | Agent, with representative recordings |
| D-05 | Which existing states/tags/hotkeys must be preserved | Approved redesign preservation map is recorded in the 2026-10-10 UI implementation plan. All existing project, review, match, proposal, export and settings actions remain available; synthetic workflow and restart acceptance covers the redesigned presentation. | Agent |
| D-06 | Direct VEGAS project timeline/marker implementation | **Acceptance complete.** Current bridge exports each occurrence as a VEGAS project marker and retains clip regions. Local Pro 21 save/reopen tests verified marker positions. For 0.5.0, a synthetic 120 FPS/480-frame source was saved and reopened at both 30 FPS (`0.25×`, 16.000s timeline) and 60 FPS (`0.5×`, 8.000s timeline); bridge readback confirms rate and duration. | Agent |
| D-07 | VEGAS name conventions, project naming defaults | User-adjustable templates; select initial defaults based on current exporter. | Agent then user |
| D-08 | Export output media policy | Prefer non-destructive references/current working behavior; expose alternative only if supported. | Agent |
| D-09 | Final render identification when mixed with raw MP4 media | Implemented initial safe workflow: scan only linked VEGAS/render folders after file stability, exclude registered raw inputs, persist candidates, and require user confirmation before classifying a render as final. Packaged 0.2.0 explicit Refresh found two arbitrarily named synthetic renders after stabilization, omitted a registered raw MP4 in the same folder, played a render in the project UI and retained both candidates after app restart. Raw source relink requires a missing original path and exact content hash/size match; packaged relink smoke verified clip range/status/tags survive app exit. Final-render move/relink, folder reveal and thumbnail caching remain outside this acceptance smoke. | Agent |
| D-10 | More event classes (streak, multikill, grenade) | Profile extensibility; do not promise full detector support without fixtures. | User later |
| D-11 | Electron versus Tauri | Electron selected for the first Windows shell. Local smoke verified the embedded app window and bundled authenticated backend; media/VEGAS acceptance still gates release. | Agent |
| D-12 | Packaging format and auto-updates | NSIS installer and portable EXE both build with distinct filenames. Isolated clean-profile first-run and 0.1.0→0.2.0 upgrade preservation pass. Auto-updates and code signing remain future work; uninstall behavior and full P7 acceptance remain open. | Agent |
| D-13 | Publication to Instagram/YouTube | **CANCELLED by the owner on 2026-10-11.** Includes local preparation, captions/covers, scheduler exports and any future IG/YT integration. Publishing UI, shortcuts and API routes are retired; historical `publish_draft:*` settings remain stored without migration or erasure. Final-render discovery, confirmation, thumbnails and playback remain supported. | Owner decision 2026-10-11 |
| D-14 | Associated multiple `.veg` files | Data model should allow future support; review exact desired grouping after first prototype. | Agent then user |
| D-15 | BlockFront match-to-video association and clip naming | Implemented in 0.5.0 source: cache matches idempotently; compare UTC intervals; only suggest automatic association from trusted embedded recording time and one unique match; preserve a confirmed match snapshot if API history expires; allow manual correction and clearing. A confirmed map is available as `{map}` in the configurable pattern for newly detected clip names. The player UUID is configured by the owner in Settings; a live account-specific sync is not verified until then. | Complete; issue #11 tracks original request |
| D-16 | PrecutTool product license and distribution | **Resolved for personal use:** owner chose a private repository, no PrecutTool product license, and local EXE only; the app will not be distributed. Third-party license notices cover bundled components only. Reopen this decision before any future distribution. | Owner |

## UX questions to validate from a working prototype

- Should Reviewed DONE videos be hidden by default or visible as a collapsed group?
- When starting Review, prefer next NEW automatically, or resume last DRAFT? Proposed: resume last active, option to jump to next new.
- Should clip `Candidate`/`Selected` selection be a status field or a separate sort/grouping filter? Spec uses existing statuses and separate batch export checkboxes.
- What if a source video's original file is moved? Proposed: `Relink` and project-level folder remapping.
- How much confidence/recognition debug should appear in normal Review? Proposed: basic confidence chip only, full detector evidence under Diagnostics.

No change to legacy data and no destructive choice should be made from these open questions.

- **2026-10-10 — Local restore preference behavior:** database restore imports project records and project-level settings from the selected backup while preserving current global app_settings (including last active project selection) from a verified current snapshot. This implements the previously authorized preservation scope. No open decision remains.

- **2026-10-10 — Interface scale:** owner explicitly requires responsive width/height/aspect-ratio layouts and element/text scaling rather than zooming the whole page. Implement relative CSS units, fixed viewport dimensions and the same saved scale preference for native menu/keyboard actions. No open decision remains.

Owner follow-up (issue #16): clip thumbnails are requested in the library Clips view; the source-timeline table remains thumbnail-free. Detection selection is independent of playback/export selection; default core keyboard mappings are retained and secondary commands start unassigned.

2026-10-10 — Remaining issue choices: retain one actual OCR worker, expose supported settings only, use explicit Save and config/global/project inheritance. The earlier local publishing preparation and optional IG/YT account integration decision was superseded: both are CANCELLED by the owner on 2026-10-11, with no future social integration planned. Exact custom marker labels use an optional manifest column while source event types stay unchanged.

## 0.7.1 follow-up plans

- #19: contextual right-click actions, keyboard parity, bulk selection semantics, scale/viewport-safe placement.
- #20: unified review action strip; resolve persisted Skip semantics and Used/history compatibility before state migration.
- OCR gap controls retries of unreadable observations only; changed notifications are read immediately. Canonical notification text plus classified types suppress spelling variations while preserving changed counts/context and resetting after excluded observations.

## 0.8.0 resolved direction for #20

User chose Lightroom-style flags between preview and timeline. Rejection is a durable explicit state; schema3 backup precedes upgrade and older versions reject new databases. Restore the pre-upgrade snapshot before downgrade. Used remains compatible/reversible, with successful export history counted independently. Source review is separate. Space is global by default outside text entry; Ctrl/Shift+Space selects within lists. No auto-advance; #19 context menus remain a separate open task.

## 0.9.0 resolved remaining direction

Issue #19's supported contextual workflow is implemented. Optional zoom and event correction/undo were exploratory follow-ups outside accepted release scope, with no inactive placeholder commands. All IG/YT publishing/preparation/future integrations are CANCELLED by owner; historical metadata is preserved. The active command set has 69 configurable shortcuts.

## 0.10.0 owner navigation direction

Owner requests activate timeline zoom from the earlier exploratory list. Left short click toggles playback; mouse hold500ms, right backward, Q/W repeat100ms. Right click on the source preview now steps backward; ellipsis and keyboard retain preview context actions. Zoom anchors pointer time and Fit resets entire source; a new source resets Fit. Holds pause playback and never resume on release. Timings are fixed owner-requested defaults; frame bindings and three zoom shortcuts are configurable.

## 0.11.0 owner decisions (2026-10-14)

#26/#27 use additive preferences with existing schema3. Kill/Death occurrence markers are retired from new VEGAS export by direct owner request; existing D-06 historical marker validation remains evidence, not a requirement to re-enable them. Other occurrence marker types and clip regions remain.

#28 advanced combat analysis and #29 unified export are cancelled. Basic event detection and the existing VEGAS export remain supported.

## BlockFront match API update (2026-10-20)

The match provider is Blocklytics `GET /v1/players/{uuid}/matches`; use its paginated camelCase response and preserve null match timing as unknown. Settings expose the API base URL and API key; requests send `Authorization: Bearer`, settings responses redact the key, and explicit UI action is required to clear a saved key. Mode remains available through the existing `game` UI/storage field. No schema or history migration is intended. Official schema was checked; a live response still needs the owner's API key.

## BlockFront reward validation

- Synthetic OCR sequences cover repeated and partially visible notifications. Accuracy and review responsiveness on representative gameplay still need measurement.

## Vuis BlockFront Stats source

The public player and match-detail pages expose a UTC end time but no verified duration in the inspected responses. These matches support manual association. Automatic matching still requires a verified match interval from the local archive. The official BlockFront API documents duration and requires a separate API key.

## Layout, MCP and performance (#40–#42)

The [baseline record](EPICS_40_42_BASELINE.md) tracks the native capability and performance decisions still gated on evidence. Validate VEGAS placement and FX on save/reopen, MCP lifetime and permission checks with a real client, and automatic CPU/GPU selection on representative detection workloads.

The first MCP integration uses authenticated Streamable HTTP on the existing loopback review port. It is an opt-in development endpoint. Desktop settings, stable discovery, SDK packaging, action permissions and write operations still need implementation.

Layout presets use revision snapshots in the existing SQLite settings store. Layout geometry is resolved server-side for the editor. Native VEGAS assembly export and a verified mapping for blur remain pending. The diagnostic benchmark compares hardware against the tuned CPU baseline. Automatic machine-local profile storage and execution still require integration.


## MCP full-control update — 2026-12-05

PR #48 supersedes the earlier development-only MCP status above. The app now exposes one authenticated full-control loopback connection with no operation scopes, reuses all registered application API handlers, includes desktop host operations, and supports database inspection and backed-up atomic writes to an explicitly selected local SQLite file. The published tool catalog and docs/MCP_API.md describe the available calls.

Remaining evidence is environmental: a real MCP client session with image-consuming support, native VEGAS save/reopen, real mapped-drive/UNC SMB rescans, and hardware performance measurements on a supported physical GPU. Those checks must not be reported as CI-verified.

