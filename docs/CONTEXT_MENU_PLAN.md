# Context actions and review state UX

## Context menus (planned)

Use one shared accessible menu controller: right click, Shift+F10, keyboard Menu key, and the visible ellipsis open the same commands. Position at the pointer or focused element, clamp to the window, respect UI scale, dismiss with Escape/outside click and restore focus. Arrow keys navigate; unavailable actions have a short reason. Native text editing menus remain available inside inputs. Right click opens commands without starting a drag or changing playback; commands target the clicked element, while bulk actions explicitly display the selection count.

| Element | Primary commands | Secondary commands |
| --- | --- | --- |
| Source video | Open/review, Detect or Redetect, mark reviewed/unreviewed | Select for batch, relink missing source, match association, source information, reveal in Explorer |
| Clip in library/table/timeline | Play, edit boundaries, choose/undo selection for export | Draft/candidate state, duplicate, tags, export to VEGAS, export history, delete record with confirmation |
| Timeline background | Seek here, start/end new range, create clip from range | Source frame navigation, timeline zoom/fit if implemented |
| Event marker | Seek event, inspect event/tags, create padded clip | Include/exclude in a clip; manual correction with provenance and undo requires a backend design |
| Preview | Play/pause, frame step, fullscreen, mute | Add range start/end at cursor; native media menu replaced only with equivalent actions |
| Project | Open, scan folders, detection queue | Project settings, backup, archive/unarchive; delete with clear scope |
| Final render | Preview, reveal, publishing draft | Cover selection, copy caption/metadata; no implied external publishing |

Delivery order: (1) shared menu and parity for already supported commands, (2) clip/video/timeline menus, (3) batch operations and export/project/final menus, (4) new zoom, event-correction and undo functionality after its own design. Avoid menus becoming the sole access to essential actions. No original media deletion from a clip menu.

Acceptance: mouse and keyboard parity, short menu groups, contextual selection semantics, mixed selections, missing media/running jobs, no unwanted seek/drag, no clipping at window edges or scales 0.8–1.5, preservation of text context menus and manual edits.

## Unified state workflow (separate planned issue)

Problem: draft/candidate/selected/used and video DONE actions are scattered across the interface and their meanings are unclear.

Proposed layout: a stable Review action strip beside playback/timeline containing Keep for export, Skip for now, Previous/Next, and More. Keep toggles selection reversibly and can advance to the next clip through an explicit user preference. The inspector edits properties rather than hosting the primary review progression. Source completion stays in the source header with progress counts and a plain Reviewed label; never infer completion from exporting one clip.

Represent clip state using understandable labels: Unreviewed (draft), Maybe (candidate), Chosen for export (selected). Exported is history, not a mutually exclusive review decision; preserve existing used records during a future compatibility migration. Show current choice on each row with one consistent icon/control. Bulk selection, review choice and export selection must remain visibly distinct.

Stages: inventory every existing transition and undo/history rule; prototype the action strip with realistic long libraries and compact windows; compare keyboard, one-hand mouse and batch review; then implement without erasing state or export history. Resolve whether Skip is a separate persisted state or a filter before code changes. Keep statuses backward compatible until approved migration design is ready.

Acceptance: one obvious place for the next action, reversible choices, no hidden auto-advance, clear reviewed-source vs chosen-clip semantics, no unexpected status changes on save/export, effective keyboard bindings, compact responsive placement and discoverable progress.
