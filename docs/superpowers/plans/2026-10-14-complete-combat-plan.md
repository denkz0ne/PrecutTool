# Complete combat analysis implementation plan

> For agentic workers: use superpowers:subagent-driven-development for independent components, and requesting-code-review/verification-before-completion before release.

Goal: finish optional automatic #28 without fabricating measurements.
Architecture: separate provisioned SAM2 runtime, timestamped bounded decode, killfeed/action evidence, merged service proposals and review UI.
Tech stack: existing Python/FastAPI/SQLite/RapidOCR/OpenCV/Electron; isolated PyTorch/SAM2.
Spec: docs/superpowers/specs/2026-10-14-complete-combat-design.md and GitHub #28.

## Constraints

No owner data/media writes, no normal-scan AI downloads, advanced disabled/default automatic-off, null unknown metrics, no silent manual overwrite. Personal local EXE only.

## Review focus

- Multiple similar enemies and close kill rows: unique association or abstain.
- Occlusion versus first appearance: loss alone never yields reaction metric.
- Delayed OCR and prefiring: keep HUD/action timestamps separate.
- Runtime/model missing, resource exhaustion and cancellation: basic workflow remains usable.
- Accept/rerun/source changes: retain user corrections, guard stale results and naming.

## Tasks

- [ ] Root: provision isolated verified local SAM2 runtime/assets; inspect real frame sequences read-only; implement SAM2 sidecar/tracker, automatic crosshair candidate/visibility and timing refinement tests.
- [ ] Evidence implementer: new combat_evidence.py + tests: structured killfeed OCR rows, temporal roles/names/ambiguity, first-shot/damage cues and confidence/uncertainty. Provide pure evidence APIs and RapidOCR adapter, no shared service/frontend edits.
- [ ] Service implementer: new combat_runtime.py + tests and combat_analysis.py integration: strict settings, actual capabilities, sidecar process/protocol/cancellation, complete proposed result vs accepted corrections, batches and accepted auto victim. Consume root tracker/evidence interfaces; coordinate signatures before edits. No app.py/frontend edits.
- [ ] Root: integrate basic worker optional scheduling and advanced UI settings/actions/batches/overlay/markers/acceptance/naming; regression tests.
- [ ] Independent whole-branch review, synthetic and real encounter evaluation, complete existing tests/nativeEXE/CI; update docs/issues, merge and release. Close#28 only on observed full supported workflow; leave unsupported cases blank.
