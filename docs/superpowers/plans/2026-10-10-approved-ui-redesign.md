# Approved desktop workflow redesign implementation plan

**Goal:** Implement issue #4 against the approved Review v2, Project, Export and Settings references.
**Architecture:** Retain the current review/editor/export operations, and add a desktop workspace layer with dedicated styling and presentation. Cache source frame thumbnails outside Git; expose persisted source events for the timeline. Store workspace, per-video review context and pane sizes in the stable local profile; browser storage is a fallback. No database migration or detector change.
**Spec:** `docs/ui-redesign/README.md`, issue #4, `docs/PRECUTTOOL_SPEC.md` section 5.
**Execution:** Inline, following the existing authorized implementation and release workflow.

## Baseline preservation checklist

- Review: source/clip filters, virtualized libraries, select/play/seek, independent playhead, source clock, draggable ranges, frame and keyboard shortcuts, create/save/delete clips, tags and editorial states.
- Video: DONE/UnDONE to DRAFT, detect/redetect proposals, cancellation, missing-source relink, match selection/clearing and actual timestamp provenance.
- Projects: switch/create/archive/delete, folder browsing/manual scan, project path/settings overrides, statistics, detection queue pause, final render playback/confirmation/rejection.
- Export: cross-video marks, preflight errors/removing invalid rows, explicit export confirmation, existing unique VEGAS outputs/marker fidelity, only confirmed exports mark Used, durable history.
- Settings: every existing preference, UUID sync/save, naming preview, defaults/overrides, cache clearing, backup/restore/diagnostics/licenses and shortcuts.
- Preserve all persisted review data; operate acceptance only on synthetic media/profile.

## Tasks

- [x] Implement cached source JPEGs and current source-event API; verify non-destructive access, missing source and invalid frame requests.
- [x] Implement shared desktop navigation/status, resizable panes and Review v2 table/timeline/inspector. Preserve all editor operations and local review context across three sources and restart.
- [x] Implement Project dashboard, dedicated Export workspace with filters/table/options/history, categorized Settings using existing actions.
- [x] Run automated browser acceptance with synthetic data at desktop and compact widths, including empty/errors/large lists and persisted edits/context. Compare screenshots to approved references.
- [x] Run existing regression checks, build local installer/portable EXE, repeat packaged UI acceptance; document evidence, source PR/CI/merge and issue acceptance.

## Review focus

- A workspace switch or detection refresh must not reset the selected video, clip, filters or playhead.
- Thumbnail extraction cannot mutate source media or block detection; bad/missing media shows a useful fallback.
- Every repeated source event remains individually visible; range dragging never changes source timestamps.
- Export selection spans videos and remains distinct from clip editorial state; only successful VEGAS output changes Used.
- Settings category switches retain unsaved controls; compact panes and keyboard navigation keep every operation reachable.

## Implementation rulings and discovered regressions

- Ruling: use the existing authenticated service and app_settings key/value table for desktop UI context, with no DDL/schema migration. Electron picks a fresh localhost port on every start, so browser localStorage alone cannot provide restart persistence. LocalStorage remains a fallback; normal close/quit awaits the latest stable-profile context before stopping the service.
- Fresh branch review found same-source event cache staleness after proposal acceptance and stale export rate summary after batch FPS changes. Actual proposal acceptance now has a failing-to-passing browser regression, and source events refetch after data reload. Batch override edits refresh the summary immediately.
- Native acceptance exposed browser-origin isolation across restarts; service-restart context tests were added before implementation. Interface shortcuts are tested through Electron native input/menu paths because CDP keyboard injection bypasses native accelerators.
