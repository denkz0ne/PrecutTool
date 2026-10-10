# Match Linking and Configurable Clip Naming

## Goal

During event detection, sync recent BlockFront matches into a durable local archive and help attach the correct match to each recording. Let the owner define a global clip title pattern using match, event, recording, and date fields.

## Existing behavior

- Detection is queued in `review/app.py`; new detector clips are persisted by `replace_detected_highlights` in `db.py`.
- Global settings are validated and persisted in SQLite `app_settings`.
- Videos and clips are returned through `/api/videos` and `/api/highlights`; the review interface is in `review/templates/index.html`.
- The database is SQLite schema version 1. There is no match archive, recording timestamp confidence, or video-to-match relation.

## Design

1. Add a small `blockfront_matches.py` API client and matching module. Read the configurable player UUID and overlap padding from app settings. Fetch only when a detection job begins and through a manual Sync matches action. No scheduler. Use a bounded HTTP timeout, validate response shape, and idempotently upsert records by `match_id`; API failures and empty responses must leave the archive intact.
2. Store timestamps in UTC. Prefer media-embedded creation time; filesystem/filename-derived times are lower-confidence and can only suggest matches. Derive match start from `ended_at - duration_seconds`. Match interval against video start/end plus configurable before/after padding.
3. Add a local `matches` archive, sync status, and persisted per-video confirmed match ID plus a snapshot of display metadata. A single candidate with trustworthy recording time may be proposed as the default. Ambiguous or lower-confidence candidates require a visible user choice; no silent association. Manual correction and clearing are supported. Historical association survives API omission.
4. Add Settings for player UUID, before/after padding, and clip title pattern. Pattern placeholders are exactly `{map}`, `{game}`, `{event_type}`, `{event_tags}`, `{date}`, `{time}`, `{result}`, `{video}`, `{clip_number}`. Reject malformed/unknown placeholders, sanitize Windows-invalid filename characters/control characters, trim unsafe trailing dots/spaces, and cap the generated title length. Empty values resolve to an empty string. Show a live sample and placeholder help.
5. Apply the pattern only when initially creating auto-detected clips, using available video/match metadata. Existing clips keep names through redetection and match changes. If no match is confirmed, map/game/result placeholders are empty. Keep detector/export behavior independent of API availability.
6. Add a manual match sync action and per-video match candidate/confirmation UI. Show local times with explicit timezone and confidence source. Expose sync state, last successful sync and failures without clearing cached data.

## Safety and compatibility

- No source media, project, or `.veg` files are changed by match pairing.
- Keep secrets out of code and diagnostics. Endpoint currently requires no token; UUID is a user setting, not a credential.
- Perform a versioned, additive SQLite migration after the existing database backup path; old projects and clips remain readable.
- Avoid coupling API sync failures to event detection failure.
- Preserve the private repository and local-only EXE release direction.

## Acceptance

- Detection start and manual sync fetch and upsert matches; duplicates are not created and missing/empty/error responses never delete cached matches.
- Settings control UUID, padding and pattern, with invalid templates rejected.
- Reliable unique overlap produces a suggestion; multiple or uncertain overlaps require selection.
- A confirmed association remains after later API omission and can be corrected manually.
- Newly auto-detected clip titles use the configured pattern; manual and existing titles survive redetection.
- Local UI exposes useful sync and pairing state; offline detection/review/export continue.

## Assumptions

- Player UUID is globally configurable (the endpoint accepts a UUID query parameter).
- The OS local timezone is used for display; UTC remains the persisted/comparison format.
- `event_type` is the joined canonical event labels for a generated clip and `event_tags` is the generated event tag list.
- Creation timestamp extraction is limited to metadata already available through the installed media probe; if no reliable value exists, matching remains manual.
