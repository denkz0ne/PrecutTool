# Navigation and combat implementation plan

> For agentic workers: use superpowers:subagent-driven-development for independent subsystems, then request whole-branch review and verify before completion.

Goal: implement #26/#27 and advanced on-demand analysis #28 to its verified acceptance scope; ship local Windows binaries.
Architecture: independent additive navigation preferences and lower pane geometry; separate combat job module and UI integration.
Tech Stack: existing Python/FastAPI/SQLite/OpenCV and Electron/JS/CSS.
Spec: docs/superpowers/specs/2026-10-13-navigation-combat-design.md and GitHub #26-28.

## Global constraints

No owner data/recording/VEGAS mutation. Basic scan defaults unchanged; advanced disabled. Keep schema3 via additive app_settings. Private repo, local binaries. Accepted corrections survive rerun.

## Review focus

- Settings changes during repeat: cancel timers before applying.
- Small windows/high scale: reserve scrollbar and clamp split, no collapsed video or timeline.
- Occluded target: tracker loss means unknown, never trusted appearance.
- Multiple targets/feed rows: abstain rather than guess identity.
- Source changed or event replaced: mark stale, retain manual result.

## Tasks

- [x] Navigation implementer: tests/test_navigation_preferences.py and tests/ui_navigation.cjs regression additions; navigation_preferences.py validated persisted settings/router plus navigation-tools.js and new navigation-settings.js. Expose attach_navigation_routes(app, config), normalized global preferences/defaults/schema. Test numeric/boolean validation, timing/defaults/cancellation and persistence. Do not change app.py/template/db.py (root integrates).
- [x] Root layout: tests/ui_panel_layout.cjs red geometry/splitter checks, panel-layout.js and desktop.css, integrate scripts and navigation router in app.py. Bottom timeline scroll synchronized with hidden original viewport; accessible persisted split, 110% thumbnail baseline and zoom-stable geometry.
- [x] Combat implementer (prototype only; full #28 remains open): tests/test_combat_analysis.py red tests; combat_analysis.py and combat_tracking.py attach_combat_routes(app, config), persisted settings/jobs/results and actual bounded local tracker/OCR, cancellation/recovery/manual corrections. No edits to app.py/template/db.py; document unavailable/unverified capability.
- [x] Root combat UI (prototype/manual evidence only): settings/manual seed/queue/metrics/corrections/actions through separate combat-tools.js. Add regression workflow test and real local evaluation as available. Review spec against delivered functions; keep incomplete issue open honestly.
- [ ] Verify Python, desktop, browser/source and packaged EXE acceptance. Review branch, fix findings, version/release notes, GitHub CI, merge approved PR, close only proven issues and local installer/portable/hash delivery.
