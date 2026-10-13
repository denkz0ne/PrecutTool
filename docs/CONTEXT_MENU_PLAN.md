# Context actions and review state UX

## Context menus — implemented in 0.9.0

Scope decision 2026-10-11: all YouTube/Instagram publishing, local publication preparation and future social/scheduler integrations are **CANCELLED by the owner**. No publishing actions or shortcuts belong in context menus. Final-render discovery, confirmation, preview and thumbnails remain supported.

Use one shared accessible menu controller: right click, Shift+F10, keyboard Menu key, and the visible ellipsis open the same commands. Position at the pointer or focused element, clamp to the window, respect UI scale, dismiss with Escape/outside click and restore focus. Arrow keys navigate; unavailable actions have a short reason. Native text editing menus remain available inside inputs. Right click opens commands without starting a drag or changing playback; commands target the clicked element, while bulk actions explicitly display the selection count.

| Element | Primary commands | Secondary commands |
| --- | --- | --- |
| Source video | Open/review, Detect or Redetect, mark reviewed/unreviewed | Select for batch, relink missing source, match association, source information, reveal in Explorer |
| Clip in library/table/timeline | Play, edit boundaries, choose/undo selection for export | Draft/candidate state, duplicate, tags, export to VEGAS, export history, delete record with confirmation |
| Timeline background | Seek here, start/end new range, create clip from range | Captured range boundaries; wheel zoom and +/-/Fit implemented in0.10.0 |
| Event marker | Seek event, inspect event/tags, create padded clip | Unique event occurrences retained; optional correction/include/exclude/undo is outside accepted release scope |
| Preview | Play/pause, frame step, fullscreen, mute | Add range start/end at cursor; native media menu replaced only with equivalent actions |
| Project | Open, scan folders, detection queue | Project settings, backup, archive; delete empty project with clear scope |
| Final render | Preview, reveal, confirm/reject candidate | Copy file path; publishing and local preparation CANCELLED by the owner on 2026-10-11 |

Delivery order: (1) shared menu and parity for already supported commands, (2) clip/video/timeline menus, (3) batch operations and export/project/final menus, Timeline zoom was approved and implemented in0.10.0. Manual event correction/undo remains an exploratory follow-up outside accepted release scope. Avoid menus becoming the sole access to essential actions. No original media deletion from a clip menu.

Acceptance: mouse and keyboard parity, short menu groups, contextual selection semantics, mixed selections, missing media/running jobs, no unwanted seek/drag, no clipping at window edges or scales 0.8–1.5, preservation of text context menus and manual edits.

## Unified state workflow — approved implementation for #20

The user chose Lightroom-inspired flags in a permanent strip between the video and timeline, with mouse and configurable shortcuts. Pick (P) maps to selected, crossed flag Reject (Shift+X; X remains clip start) maps to rejected, Clear (U) maps to draft/unflagged, and Maybe (M) retains candidate. Previous/Next are explicit, without automatic advance. Video reviewed/undo-reviewed is in the same strip and remains separate from clip decisions. The inspector holds metadata editing rather than competing status buttons.

Used records remain supported and reversible. A picked icon plus a separate export history indicator represents legacy Used; successful export_count is independent of current flag. Rejected clips are omitted from the default Export list. Review choices and transient detection/export selection remain distinct.

Space plays/pauses the current preview globally outside text entry, including focused buttons and list rows; it never activates a row or checkbox. Ctrl+Space or Shift+Space toggles the focused list selection (sources for detection; clips for export); focused checkboxes operate their own existing selection. Those gestures do not change playback. Shortcut capture and text entry retain native typing. Holding Space does not toggle repeatedly.

Schema 3 preserves rejected flags, snapshots existing databases before upgrade, and makes older apps refuse the new schema rather than discard decisions. Original owner data is untouched during development; restore the pre-upgrade snapshot for a downgrade. Legacy rejected values from older schemas retain their previous normalization into draft.

Acceptance: one obvious action strip, durable reversible flags, keyboard/mouse parity, no metadata/range changes when flagging, distinct source review vs clip decision vs export history, global Space without accidental selection, responsive composition and scaling, actual packaged restart and existing full UI regression suite.

## 0.10.0 preview gesture override

Owner requests right click/hold directly on the source preview for backward frame stepping, replacing that surface's right-click menu. Visible ellipsis and Shift+F10/Menu retain preview actions. Other context surfaces preserve their prior right-click behavior.
