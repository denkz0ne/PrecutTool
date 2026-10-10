# Approved UI redesign reference — issue #4

Owner approved the visual direction on 2026-10-10: the design respects the workflow and looks good. The owner then requested a more compact Review, fewer thumbnails, a clearer clip list under the timeline, and preservation of the current timeline mechanics. This document captures that approval and refinement for implementation.

## Authoritative references

| Workspace | Approved visual reference | Priority |
| --- | --- | --- |
| Review | [Review v2](review-v2.png) | Latest refinement; use this for implementation |
| Project | [Project v1](project-v1.png) | Approved overall direction |
| Export | [Export v1](export-v1.png) | Approved overall direction |
| Settings | [Settings v1](settings-v1.png) | Approved overall direction |
| Review history | [Review v1](review-v1.png) | Earlier baseline; superseded by v2 where different |

![Approved compact Review](review-v2.png)

These are generated design references with synthetic data. They define the visual layout, density, hierarchy and workflow. Actual application behavior, data, states and supported capabilities remain governed by the existing app and `docs/PRECUTTOOL_SPEC.md`. Illustrative content in an image must not introduce new behavior.

## Visual contract

- Produce a purpose-built Windows desktop editing tool with a modern Windows 11-inspired, flat, compact, readable style.
- Use dark neutral surfaces, restrained blue accents, thin separators, modest corner radii, clear typography and small consistent controls.
- Follow the reference composition and spacing closely. Do not substitute another layout or revert to oversized website cards and long forms.
- Keep a native window title bar, slim command toolbar, persistent Projects / Review / Export / Settings navigation, clear active-project context and a thin bottom status/progress bar.
- Standardize navigation width, typography, icons and control sizes across all four workspaces; the separate generated images contain minor variations that must be unified in the implementation.
- Panels should resize sensibly. At compact widths retain the existing context, actions and readability rather than shrink text until unreadable.
- Use application screenshots at comparable dimensions for visual comparison with the references before calling the redesign complete.

## Review layout — use v2

Keep the layout order: navigation rail → source library → central player and timeline → clip inspector. The player remains dominant. Source search, filters, Videos / Clips views and selected source remain visible and persistent. The clip list sits immediately under the source timeline.

### Timeline: preserve mechanics and logic

- Keep the existing timeline mechanics, source-time meaning and all existing seek/edit/keyboard interactions. This redesign changes presentation, not editing semantics.
- Keep the source-frame thumbnail strip, readable time ruler and source duration as shown in the approved reference.
- Retain each individual event marker at its correct source timestamp, including repeated event types inside a merged clip. Kill / Headshot / Death use distinguishable colors and text/tooltip labels.
- Display the selected clip as a blue interval with two distinct draggable start/end handles.
- Keep the playhead separate from the clip endpoints; seeking must not silently move clip boundaries, and editing boundaries must retain established behavior.
- Selection between the timeline, clip table, playback and inspector must stay synchronized.
- Preserve current zoom, scrubbing, range editing, marker and keyboard behavior wherever supported. Do not replace the source timeline with stacked editing tracks or reinterpret the source clock.
- Retain manually edited bounds and persistent project/video/clip/playhead context. Visual changes must not trigger redetection or alter event/clip data.

### Clip list below timeline

- Implement the dense, clear table in Review v2; use approximately 28–32 CSS px rows and a slim header at normal UI scale.
- Show at least five rows at the reference desktop size, allowing the pane to scroll and resize for larger lists.
- No thumbnails in this table and no separate card per clip.
- Columns: small Play action, Name, Events, Start, End, Duration, State, and a subtle overflow action.
- Align numeric columns with tabular numerals and consistent precision/time format.
- Use small event chips and state badges. A compact summary may group repeated types (for example Kill ×2), but the underlying occurrences and timestamps must remain intact and accessible.
- Highlight the selected row with a subtle blue background/edge; use thin separators and readable neutral rows for the rest.
- Preserve filters, existing sort behavior, selection, keyboard use and virtualization.

### Compact inspector and thumbnail policy

- Use the slim Clip inspector from v2, with the selected name shown once in its editable field.
- Remove the duplicate selected-clip thumbnail/header preview.
- Match information is a compact text block with map/game/result, timestamp source and a small Change action. It has no thumbnail and no large match card.
- Keep DRAFT / SELECTED and other existing supported states/actions, small event/tag controls, Start and End on one row, Duration nearby, a short Notes field and a normal-height Save clip button.
- Use consistent tight spacing (roughly 8–12 CSS px) and eliminate redundant labels or large empty boxes.
- Keep modest thumbnails in the source library and the source timeline, where they help navigation. Other workspaces use thumbnails only where identification/playback benefits, such as final renders.

## Project workspace

Use Project v1: project list and active-project context, slim Scan folders / Open review / Export selected toolbar, compact progress/statistics, source folders, review progress with Continue review, final renders and recent activity. Final renders belong only to the individual Project page. Keep candidate confirmation and actual playback/reveal behavior; never send renders through source detection.

## Export workspace

Use Export v1: discoverable cross-video clip selection, compact filters, dense selectable table, export options/preflight at right, durable export history below. Preserve existing export status/history, duplicate-export handling and VEGAS behavior. Do not invent automatic replacement or used-state changes from illustrative mockup text.

## Settings workspace

Use Settings v1: task categories at left, compact aligned controls, clear save/status feedback, BlockFront sync, timestamp tolerance, naming placeholders and preview, VEGAS defaults, playback/appearance and backup/diagnostic functions. Preserve all existing options and global/project scope. Avoid one endlessly scrolling web form.

## Correct illustrative discrepancies during implementation

- Do not implement the 98% match-confidence value from Review v1; use the actual timestamp source, uniqueness/ambiguity and sync status. Review v2 deliberately removes the percentage.
- Source FPS is descriptive metadata unless the current app explicitly supports editing it; the mockup dropdown appearance does not authorize changing source FPS.
- Show slow motion consistent with the chosen project FPS: 120 → 30 = 0.25×, 120 → 60 = 0.5×. The Export v1 image contains illustrative inconsistent values; preserve the verified all-source-frames logic.
- Use actual supported states and actions, real progress and data-derived counts. Generated dates, names, percentages and sample totals are not implementation requirements.

## Acceptance checklist

- [x] Packaged desktop UI closely matches Review v2 and the approved Project / Export / Settings references, with consistent shared controls.
- [x] Source library, player, timeline, clip table and inspector form one coherent Review workspace.
- [x] Timeline source-time semantics, individual markers, independent playhead and draggable clip bounds retain existing behavior.
- [x] Compact clip table shows five or more rows at the reference size, with aligned times, concise event/state summaries and no thumbnails.
- [x] Match and duplicate selected-clip thumbnails are absent; the inspector follows v2 density and hierarchy.
- [x] Review three or more videos without losing project/filter/video/clip/playhead context; verify selection synchronizes across panes.
- [x] DONE → UnDONE/DRAFT, edited bounds, tags, titles, match corrections and export history retain their existing semantics and survive restart.
- [x] Show Project, Review, Export and Settings in the packaged app at desktop and compact sizes using synthetic data, including empty/loading/error/large-library states.
- [x] Existing regression and relevant UI checks pass; include before/after visual comparisons in issue #4.
- [x] Keep issue #4 open until the full visual and workflow acceptance is demonstrated; incremental styling alone does not satisfy it.

## Additional owner requirement — responsive interface scale

The owner requires adaptation to window width, height and aspect ratio. Settings scale must size text, controls and spacing independently of viewport/media sizing; whole-page zoom is not acceptable. Compact drawers, scrolling tables and pane resizing retain accessible operations at 0.8–1.5 scale. Native Ctrl +/− and Ctrl 0 use this same preference.

## Implementation evidence

The approved redesign is implemented in local 0.6.0. See [packaged screenshots, visual comparison and workflow acceptance](acceptance-0.6.0/README.md). Source CI/merge is tracked in [PR #15](https://github.com/denkz0ne/PrecutTool/pull/15); issue #4 is closed only after that final gate.

## Owner follow-up after 0.6.0 — issue #16

Clip library entries now include small event-frame thumbnails with name, types, tags, state and timings. This refines the library policy; the table below the timeline remains thumbnail-free. Batch source detection has independent checkboxes. Keyboard settings expose configurable core and secondary commands, while Windows editing and window commands stay native.
