# Optional combat analysis prototype and acceptance evidence

This milestone implements an opt-in independent single-worker local queue. Basic scan, clips, flags, media and VEGAS exports are untouched by this module. Storage uses only additive `app_settings` keys (`combat_settings` and `combat_job:<id>`); schema remains 3. Defaults are disabled and automatic analysis after basic detection is unsupported/off. There is no model download or cloud inference.

## API contract

- `GET /api/combat/settings`: `{settings, defaults, capabilities}`. `POST` accepts `{settings: partialObject}`. Settings: enabled boolean; auto_after_basic false; backend opencv_template; lookback_seconds 0.1..10 default2; post_anchor_seconds 0..3 default0.5; minimum_track_confidence 0.5..0.99 default0.85; cache_budget_mb 16..256 default128; player_name max80; player_aliases at most20 names each max80.
- `GET /api/combat/capabilities`: measured installed OpenCV version/CSRT presence and explicit unavailable automatic identity/action/OCR/SAM2 capabilities. Template backend is a synthetic-tested prototype, with BlockFront accuracy unverified.
- `GET /api/combat/jobs`: `{jobs:[...]}`. `POST`: `{video_id,event_id?,anchor_seconds?,seed?:{time_seconds,box:[x,y,width,height],confirmed:boolean},rerun_job_id?}`. Anchor defaults to the selected event timestamp when present. Only Kill event references supported. Seed uses source pixel coordinates and source seconds. With no seed, center is an explicitly unconfirmed hypothesis.
- `GET /api/combat/jobs/{id}`: persisted job including request, captured settings, fingerprint, state, progress, result, review and computed stale flag. States queued/running/completed/failed/cancelled/interrupted. Exact duplicate ordinary pending/completed requests are idempotent. Explicit rerun deduplicates active jobs but creates a fresh job after completion, copying the latest review. Rerun with prior job ID preserves accepted/manual review for the same source/event. At most20 active requests.
- `POST /api/combat/jobs/{id}/cancel`: cooperative cancellation with source decode and both tracking directions checking cancellation.
- `POST /api/combat/jobs/{id}/review`: `{state:accepted|rejected|proposed,corrections:{victim_name?,first_visible_seconds?,first_shot_seconds?,lethal_hit_seconds?,aim_start_seconds?}}`. Corrections merge separately from proposals; null clears an anchor. Finite source-bounded chronological anchors required. `review.metrics` derives only manual intervals and labels their basis/confidence. Rerun preserves this review.

Result has source-coordinate track samples `{time_seconds,box,confidence}`, forward_agreement, left_censored, observed_start_seconds, seed_confirmed, first_visible_seconds:null, visibility_reason, victim_name:null, victim_association:unassigned, metrics:{}, unavailable explanations, source_timestamp_policy, decoded_frames, tracking_resolution and HUD/action anchor fields. HUD timestamp is separate from lethal hit. Manual metrics reside in review; tracker confidence is a template correlation score, not a calibrated identity probability.

## Bounded decode and tracking

OpenCV decodes each source window once using returned presentation timestamps. Every decoded source frame is retained in that window; spatial cache width is capped at480 and coordinates map back to source pixels. Repeated or non-increasing decoder timestamps cause explicit failure rather than estimated timing. Cache bytes and1800-frame cap bound memory; oversized requests fail with instructions to shorten the window/increase budget. Frames are not written to disk/database. Source media is opened read-only.

Fixed-template local matching runs reverse chronologically from the seed and then forward to require agreement. Low correlation, a similarly scored competing match, insufficient seed texture or forward disagreement abstains. Tracking failure/occlusion cannot establish first appearance. A valid track reaching the window boundary is left-censored. All automatic first-visibility/action/identity metrics remain unknown. This tracker cannot distinguish players, scene geometry, HUD elements or death animations.

Restart converts persisted queued/running jobs to interrupted and requires explicit retry. Source metadata, current file size/mtime, event snapshot, model version and relevant settings fingerprints mark old results stale without clearing review or rebinding to another event. Full external-file content hashing, recording identity registry and robust event lineage across identical ID reuse are future work.

## Verified evidence

`python -m pytest tests/test_combat_analysis.py -q`: 25 passed. Initial module tests failed before implementation; bounded spatial decode test failed at960 pixels before cache cap implementation, then passed. Tests cover finite/bool settings validation, reverse/forward textured target translation, occlusion abstention, strict observed-text role parsing, default-disabled jobs, restart recovery, manual review/staleness, API validation, actual generated MJPEG120fps decoding/job execution, idempotency/rerun accepted corrections, queued cancellation, source-event replacement without rebinding, config-root relative database paths, pre-queue seed bounds, completed-job unknown metric regression and 560-pixel source to 480-pixel cache tracking with boxes mapped back to source coordinates.

Synthetic fixture:15 frames at120fps; a textured18x18 target moves2 pixels/frame. All15 boxes recovered and original final timestamp14/120 retained. An occluded frame yields unknown first visibility. These are deterministic synthetic checks, not a BlockFront labeled accuracy benchmark.

## Remaining issue28 acceptance

Issue28 stays open. SAM2 assets/deployment, CSRT backend, calibrated killfeed region/OCR rows/scroll deduplication, automatic role-to-track nickname association, automatic shot/hit/aim anchors, multiple-object segmentation, scale/camera/occlusion identity continuity, background motion separation, cached windows shared across jobs, automatic after-basic scheduling, quality/device tuning, representative BlockFront footage accuracy/resource measurements, repeated-frame/variable-frame presentation validation and numeric quality gates remain unverified/unimplemented. This release can deliver an honest manually seeded review prototype, not the full advanced combat acceptance scope.

Accepted naming integration: `CombatService.accepted_victim(video_id, event_id=None, timestamp=None)` returns a single accepted manual name only for completed, non-stale jobs. It matches an exact event reference or an event-unbound source request within 25ms of the requested HUD timestamp. Missing/proposed/conflicting names return an empty string. Automatic guesses never populate this value.

Default local frame cache budget is128MiB: a complete 2.5-second 120fps 480x270 RGB window (301 inclusive presentation frames, approximately112MiB pixel data) decodes without dropping frames. Larger windows/aspect ratios still enforce the configured limit and abstain on exhaustion.
