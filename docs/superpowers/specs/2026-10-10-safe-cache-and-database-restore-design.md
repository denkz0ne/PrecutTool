# Safe Cache Clearing and Database Restore

**Status:** Draft for owner review  
**Scope:** PrecutTool desktop Settings, Electron profile cleanup, and SQLite project database restore.

## Intent and constraints

The owner approved a local-only Windows application in a private repository with no PrecutTool product license and no uploaded application binaries. This design adds two explicit maintenance actions while preserving project data and current global settings. Cache clearing may remove only confirmed disposable Chromium cache locations. Database restore must preserve a verified snapshot of the current database and recover it if the imported database cannot start successfully.

Never modify media, source `.veg` projects, exports, `pipeline.yaml`, Electron Local Storage, or existing backups as part of either action. No action runs automatically at startup, on scan, or during an upgrade.

## Existing architecture

The Electron main process owns the per-user profile (`app.getPath('userData')`), starts the authenticated local Python sidecar, and serves one BrowserWindow with a sandboxed preload. The sidecar resolves the active SQLite database from `pipeline.yaml`; its existing online-backup helper writes and verifies snapshots in a sibling `backups` directory. Existing Settings exposes the database-backup and redacted-diagnostics actions. Isolated packaged profiles confirmed Chromium cache directories named `Cache`, `Code Cache`, `GPUCache`, `GrShaderCache`, `ShaderCache`, and `GPUPersistentCache` beneath the Electron profile.

## Cache clearing design

Add a Settings action named **Clear temporary cache** with a confirmation that states previews or other cached data may need to be rebuilt. The action clears Chromium's session cache through Electron's supported session API and removes only the six confirmed cache directory names listed above, directly beneath the resolved Electron `userData` directory. The implementation must verify every target is a direct child of that profile, reject symlink/reparse-point targets, and recursively remove only those exact targets. It must not enumerate and delete arbitrary profile children or use a broad wildcard.

Show success only after all requested targets are cleared. If some targets cannot be removed, report which cache categories remain and allow retry. Clearing an already absent directory is successful. App settings, Local Storage, databases, `backups`, media, and VEGAS projects are explicitly outside the deletion set.

## Database restore design

Add a Settings action **Restore database backup**. The owner selects a local SQLite backup file and receives a summary of the effects plus an explicit final confirmation. The source backup is opened read-only and checked for SQLite integrity, expected PrecutTool schema/tables, and supported schema compatibility before touching the active database. Reject the active database itself as the source and reject invalid, incomplete, newer-unsupported, or incompatible files with a useful error.

The sandboxed renderer requests restore through a narrow preload IPC method. Electron main owns the file picker and user confirmation; it passes only the chosen path to a private authenticated maintenance operation, never arbitrary paths for deletion. The backend first stops accepting new work, lets active requests/SQLite connections close, and drains/cancels queued detection safely. Electron waits for the sidecar process to exit before running the offline restore helper. If a clean shutdown cannot be confirmed, abort without replacing the active database.

Before replacement, create a fresh online SQLite snapshot of the active database in the existing `backups` folder and verify its integrity. Preserve that rollback snapshot even after a successful restore. Copy the chosen source into a same-volume temporary file beside the active database and validate/migrate that copy. Merge the current database's `app_settings` rows into the staged copy so global preferences and last-active-project selection remain unchanged; restore project records and project-level settings from the selected backup. Keep `pipeline.yaml`, Electron Local Storage, and other per-user profile data in place. Flush/close the staged copy and atomically replace the active database. Only after the backend has exited may the restore helper quarantine stale `-wal`/`-shm` sidecars alongside the database; retain those files through successful startup validation, then remove them only after the new DB is healthy. Never allow stale sidecars to replay changes over the restored DB.

Restart the sidecar and require its normal startup health check plus SQLite integrity check to pass before reporting success. If replacement or startup validation fails, stop the sidecar, quarantine any sidecars produced by the failed startup, restore the pre-restore snapshot atomically without reattaching stale WAL/SHM files, and restart the sidecar against the original DB. Keep all quarantined files available for recovery until startup succeeds; after success, stale sidecars from both old and failed DBs may be removed. If rollback also fails, keep all source, current, rollback, and quarantined files in place and present their locations for recovery; never clean them up automatically. The selected source backup is never modified.

The current schema has additive migrations but no recorded schema version. Add a monotonic `PRAGMA user_version` migration ledger before enabling restore. Check the version before running any schema DDL; reject versions newer than the running app without changing the file. Validate a selected backup in an isolated temporary copy: reject versions newer than the running app, migrate an older supported copy forward, and verify its resulting schema and integrity. Never migrate the chosen backup in place. If migrations run during startup and fail, the startup-health gate triggers rollback to the preserved current snapshot.

## UI and failure behavior

Both actions live in Settings → Diagnostics & data safety alongside database backup. Require confirmation for cache clearing and database restore. Disable duplicate actions while one is running, expose progress/status accessibly, and keep errors escaped as text. A cancelled file picker or confirmation is a no-op. Do not expose arbitrary filesystem deletion or an unauthenticated restore endpoint; reuse the sandboxed Electron IPC boundary and authenticated local sidecar.

## Verification requirements

- Cache tests prove that the six allowlisted directories are removed and sentinel files in the database, settings, Local Storage, backup, media, and `.veg` locations remain unchanged. Include absent-directory, blocked-delete, and symlink/reparse escape cases where supported.
- Restore tests cover a valid backup, invalid SQLite, wrong schema, unsupported schema, source-equals-active rejection, active snapshot integrity, and replacement failure rollback.
- A packaged Windows acceptance run restores a synthetic backup into an isolated profile, proves project/video/clip/settings rows match the backup, checks `PRAGMA integrity_check`, then exercises a forced post-swap startup failure and proves the original database is restored and the app starts again.
- Run both actions on synthetic isolated data only. Never exercise restore against the owner's active project database or any original media/VEGAS project.

## P6 usability and performance decisions

Keep Electron's supported minimum window at 960 × 640. Above 1,278 CSS pixels, retain the current four-column workspace. At 1,278 pixels and below, use a compact workspace with the 68 px rail and flexible work area; Media and Inspector become overlay drawers controlled by their existing rail buttons, and opening one closes the other. The work area must retain a nonzero usable width at 960 px and neither page nor document may scroll horizontally at 960 × 640. Project and Settings modes continue to occupy the work area and remain reachable at every supported size.

Keep existing review shortcuts and show a concise in-app shortcut reference. Global shortcuts must not fire while focus is in an input, select, textarea, contenteditable, button, or link; preserve native Enter/Space activation for controls. Test every documented shortcut and the typing/focus exclusion.

Virtualize the long Media and Clips lists without changing sorting, filters, selection, export marks, or saved data. With a synthetic profile of 1,000 videos and 5,000 clips, each list should keep no more than 80 row elements mounted, allow keyboard and pointer navigation across the full list, and retain the visible selection and scroll anchor when filters or the active item change. Record first-interactive and scroll timing during packaged acceptance; avoid fixed millisecond pass/fail limits that vary with hardware.

Issue #11 match pairing remains scheduled after the first stable Windows release. Code signing and public GitHub releases remain out of scope.
