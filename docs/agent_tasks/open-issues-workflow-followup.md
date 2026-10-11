> Historical plan: publishing item 4 is CANCELLED by owner 2026-10-11 and removed in 0.9.0. Current scope is in IMPLEMENTATION_PLAN.md.

# Open issue reconciliation and remaining workflow controls

Owner authorized processing open issues through the local release, with recommended decisions automatically accepted. Keep the approved desktop composition/responsive element scale.

Preservation checklist: owner media/DB/VEGAS untouched; no schemas rewritten; app_settings additive keys only; existing clips/manual edits and proposal acceptance unchanged; queue one worker and cancellation unchanged; export-time width/height/FPS and all-source-frame handling retained; marker occurrences and Used/history policy unchanged; native controls and existing 63 shortcuts retained.

1. Audit each issue against current implementation, baseline evidence and current CI. Close only accepted stages with evidence, clarify residual requirements explicitly.
2. Expose actual BlockFront score sampling/ROI/OCR thresholds, supported classes/confidence and new editable clip pre/post padding using defaults 10s/3s. Persist global and project overrides and indicate inheritance. Snapshot at detector job start; no reanalysis on save. One actual queue worker remains fixed.
3. Add thumbnail identification to Export without altering checkbox semantics; store named reusable width/height/FPS presets. Expose project filename templates and custom marker labels through existing manifest/bridge label support. Preserve unique output naming, preflight snapshot checks and source FPS.
4. Add project-local final-render publishing drafts: title/caption/hashtags/platform/cover time/output variant note; editable/save/copy and downloadable preparation JSON. No API posting integration or credential storage.
5. Build local EXE 0.7.0, inspect isolated synthetic profile, run the existing integration gate and merge. Update issue evidence and docs.

Unsupported candidate-matrix parameters stay unavailable and are described as managed in VEGAS. No arbitrary watcher, hardware workers, final encoder, API scheduler or dedupe tuning is invented.