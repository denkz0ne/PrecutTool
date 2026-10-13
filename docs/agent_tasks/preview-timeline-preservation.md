# Preview gestures and timeline zoom preservation

Owner requested click/hold preview navigation and Q/W repeat, wheel zoom, adaptive upper ruler and right-aligned + / - / Fit. Prior owner authorization approves recommended implementation choices without repeated confirmation.

- Preserve source-FPS frame precision, 120fps source media, existing ranges/flags/export history, saved and unsaved metadata, detector proposals and original footage/VEGAS files. No data/schema migration.
- Left short click toggles playback; left hold steps forward after 500ms and every 500ms. Right click steps back immediately and repeats every 500ms. Holds pause playback, release never toggles playback; cancel/source/workspace/focus changes stop timers. Preview right button overrides its former context menu; ellipsis/keyboard menu remain available.
- Q/W (or configured frame-command bindings) step immediately and repeat every 100ms independent of OS key repeat. Text fields, dialogs and shortcut capture retain native behavior; Escape/menu/source/workspace changes stop holds.
- Timeline zoom changes viewport geometry only. Existing full-duration percentage/time/drag conversions use the actual zoomed width. Wheel anchors time under pointer; buttons anchor visible cursor or center; Fit shows whole source. Horizontal scroll/pan is available. Ruler adapts to scale/zoom and appears above frames. Source change resets Fit. UI scale changes elements/text, never browser zoom.
- Verify short/held/released/cancelled input, reversed direction, configured bindings, FPS120/60/30, bounds, unchanged data, wheel anchoring, ruler density, zoomed drag/range and scale/ratios. Isolated synthetic fixtures only; local EXE and source integration after evidence.
