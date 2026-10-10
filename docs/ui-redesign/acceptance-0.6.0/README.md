# PrecutTool 0.6.0 — approved desktop redesign acceptance

All captures below are from the **packaged Windows app**, with an explicit isolated synthetic profile. They contain generated test video and synthetic matches, not owner recordings or account details. Desktop captures are 1600×950 CSS pixels, comparable to the approved reference dimensions. Native window controls/menu are provided by Electron/Windows; captures show the window's client area.

## Reference comparison

| Workspace | Approved reference | Packaged implementation | Comparison |
| --- | --- | --- | --- |
| Review | [Review v2](../review-v2.png) | [Review](review-desktop.png) | Persistent rail, source thumbnails/search/filter, dominant player, source thumbnail strip and ruler, individual colored event markers, independent playhead, draggable blue interval, 30px clip rows with five rows visible, compact name/state/tag/bounds/notes inspector and text-only match. |
| Project | [Project v1](../project-v1.png) | [Project](project-desktop.png) | Consistent rail/project list, slim scan/review/export commands, actual counts, source folders, review progress, small final-render previews/play/confirmation and activity. Final renders remain project scoped. |
| Export | [Export v1](../export-v1.png) | [Export](export-desktop.png) | Dedicated cross-video selection workspace with dense filters/table, options/preflight at right and durable history below. Actual source/project rates are shown; no invented replacement action or percentages. |
| Settings | [Settings v1](../settings-v1.png) | [Settings](settings-desktop.png) | Task categories, compact aligned controls, saved feedback, naming tokens/preview, match sync/tolerance, VEGAS defaults and all maintenance/diagnostic/shortcut controls. |

The generated reference scenes differ from the deliberately neutral synthetic test video. Comparison concerns composition, hierarchy, density and behavior.

## Responsive and scale evidence

- [960×640 at scale 1](review-960x640-scale-1.png)
- [960×700 at scale 1.5](review-960x700-scale-1.5.png)
- [1000×1300 at scale 1.5](review-1000x1300-scale-1.5.png)
- [1920×720 at scale 1](review-1920x720-scale-1.png)
- Additional automated cases: 1100×760 at 0.8 and 1280×800 at 1.25.

CSS and Electron visual zoom stay at **1**. Scale sizes text/controls/spacing through relative units while layout responds to available width/height/aspect ratio. Compact drawers remain reachable; dense tables scroll; panes resize and retain sizes. Native input/menu scale actions use the saved preference.

## Workflow and state evidence

`tests/ui_redesign.cjs` exercised actual service operations: proposal acceptance and fresh markers on the same source; clip naming, tags/state and bounds; pointer dragging with overlapping clips; match correction; three-source playhead/selection resume; filter/project context; DONE→UnDONE/DRAFT; unsaved settings across categories; token insertion at cursor zero; immediate batch-rate summary; actual export preflight/cancel; empty/error states; 5,000 extra virtualized rows; and restart persistence. The packaged variant closes and starts a new Windows process, whose backend uses a different localhost port. Context is stored in the stable local profile and flushed before normal shutdown.

- [Large library](review-large-library.png)
- [Empty project](empty-project.png), [empty Review](empty-review.png)
- [Saved export after packaged restart](export-success-desktop.png)

Real **VEGAS Pro 21** export from the redesigned Export workspace saved a synthetic 120 FPS clip into a 1080×1920, 30 FPS project at **0.25×**. Its source-time kill marker at 13s appeared at timeline 28s for a clip starting at source 6s. The bridge verified saved playback rate/duration/markers. Only then did the clip become Used; Saved history and Used persisted after a real packaged app restart. The test's saved `.veg` and media remain local/ignored.

## Verification

- `py -3.12 -m pytest -q`: **168 passed, 161 subtests**.
- `npm run test:desktop`: **19 passed**; shipped dependency audit: **0 vulnerabilities**.
- `npm run test:ui`: synthetic browser workflow passed.
- `node tests/ui_redesign.cjs --exe dist/win-unpacked/PrecutTool.exe --profile <synthetic-profile>`: packaged native workflow and restart passed.
- `npm run build:win` plus final Electron packaging: installer and portable EXE built. Packaged HTML/CSS/JS were compared byte-for-byte with source. Binaries are unsigned and local only.
- Independent whole-branch review found stale proposal markers and batch summary; both were fixed with relevant regressions. Follow-up found no remaining Important/Critical issues.
- Source checks and synthetic screenshots are tracked by [PR #15](https://github.com/denkz0ne/PrecutTool/pull/15). CI must be green before merge/issue closure.

## Presentation decisions

All navigation/control sizes are standardized across the four references. Existing seconds-based bound inputs and supported statuses/actions are retained. Exact source FPS is descriptive. Per-clip thumbnails are removed from Review; thumbnails aid source/timeline navigation and final-render identification. Preflight remains a final explicit confirmation, and existing unique output/Used/history semantics are retained. No detector re-run or clip/event migration was performed for visual changes.

CI bootstrap compatibility: the hosted runner installed a newer Starlette whose TemplateResponse signature rejected the old positional call. The real entry point now uses explicit request/name/context keywords; a real HTML-entry regression covers it. Pinned desktop runtime and current CI dependencies share this call. The UI fixture uses verified software OpenH264 movies so every test source has its expected frames.
