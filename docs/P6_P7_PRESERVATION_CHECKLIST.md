# P6/P7 Preservation Checklist

This checklist protects the imported application behavior and project data while completing P6/P7. Test only with generated/synthetic profiles; the original app, its DB, recordings, and `.veg` projects remain untouched.

## Existing project data

- [ ] SQLite project, video, event, clip, export history, final-render, and app-settings rows survive backup, restore, schema migration, startup, and 0.3.0→0.4.0 upgrade.
- [ ] Clip ranges, manual names/tags/notes, review status, candidate/selected/used status, detection proposals, and persisted detection errors are retained.
- [ ] Last-active-project selection and queue recovery remain intact after restart.
- [ ] Source file identities/paths and missing-media state remain unchanged; restore does not move, rename, or re-encode media.
- [ ] Existing backups, configuration, Local Storage, and VEGAS project files remain byte-identical during cache clearing.

## Existing workflow

- [ ] Project create/select/archive/delete and folder scan remain functional; detection starts only from an explicit scan.
- [ ] Review editing, save/autosave, DONE→UNdone behavior, redetect proposal preservation, and detection error recovery remain functional.
- [ ] Existing keyboard mappings keep their meanings and native form/button keyboard behavior is preserved.
- [ ] Media playback/seek, clip list navigation, filters, selection, batch export, and successful-only Used transitions remain functional at 960×640 and larger windows.
- [ ] VEGAS cross-video export, repeat-export protection/history, individual event markers, and non-overwrite behavior remain unchanged.
- [ ] Project Final Render discovery, playback, confirmation, and restart persistence remain functional.

## Maintenance and release

- [ ] Cache cleanup deletes only the six allowlisted Chromium cache folders and Electron session cache; unrelated profile files survive.
- [ ] Restore validates and migrates only a temporary backup copy, snapshots active DB first, verifies integrity/schema, and rolls back after forced startup failure.
- [ ] Local install/portable build includes compatible runtime/media tools and bundled third-party notices; no app binary is uploaded to GitHub.
- [ ] Release manifests match the local setup and portable EXEs; signing status is reported accurately.

## Evidence tracking

Mark a row complete only with its named automated or packaged synthetic-profile evidence in `docs/PROGRESS.md`. Any row not exercised by existing acceptance evidence stays open through the final release audit.
