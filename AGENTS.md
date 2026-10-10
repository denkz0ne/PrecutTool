# AGENTS.md — Operating instructions for PrecutTool coding agents

## Mission

Evolve the user's **existing locally running Precut app** into a stable, intuitive Windows desktop **PrecutTool**, with accurate BlockFront gameplay event detection, reliable VEGAS Pro transfer/markers, project final render discovery and extensive settings.

Start from:
1. [`README.md`](README.md)
2. [`docs/PRECUTTOOL_SPEC.md`](docs/PRECUTTOOL_SPEC.md) — authoritative feature contract
3. [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — phases, gates and tests
4. [`docs/OPEN_DECISIONS.md`](docs/OPEN_DECISIONS.md) — unresolved items
5. [`docs/PROGRESS.md`](docs/PROGRESS.md) — current work ledger

## Hard rules

- The product and repository are **PrecutTool**. `BlockFront` is merely the initial event-detection profile; eliminate old product branding gradually **without breaking legacy application data/path resolution**.
- **The repo was created empty and initially contains specs, not the existing program.** Your first action on the user's workstation is a **read-only audit** of the current source code, runtime data, export method and actual GUI. Do not fabricate current application architecture.
- Use **Git CLI** for the local source migration and normal commits when working on the user's PC, matching their preferred workflow. Push to `denkz0ne/PrecutTool`, using a feature branch for high-risk changes.
- Preserve all existing behavior unless the requirement specifically changes it. Write a baseline preservation checklist before editing functionality.
- Back up source, projects, settings/database and working VEGAS output before data/schema migrations. Provide rollback plan; avoid deleting old config locations.
- No direct changes to the original videos or `.veg` source files. Never overwrite an existing `.veg` without validated backup and consent.
- Each implemented phase requires a runnable/tested demonstration and relevant automated regression tests.
- Treat detector-generated values as *proposals*; preserve manually changed boundaries, titles, tags and states.
- New video detection starts automatically **after user starts Scan folders**, not from app startup by default.
- Real Kill remains valid if Assist/Bot Kill are visible in the same HUD moment. Suppress ONLY those irrelevant event records.
- Merged overlapping clip windows retain all individual event timestamps. Need correct **individual markers in VEGAS**.
- `UnDONE` → `DRAFT`, never `NEW`. `Used` is reversible by human action even though export history is persistent.
- Final Vegas outputs can have any filename and appear on individual Project page; never auto-run them through detector.
- Package a full Windows EXE desktop application. Browser-only runtime is not acceptable.

## Code change protocol

1. Inspect and reproduce existing behavior.
2. Identify files/data/exports that changes touch; write migration/tests.
3. Implement one focused change and verify it locally; commit.
4. Validate workflows on representative footage and real VEGAS.
5. Update `docs/PROGRESS.md`, `docs/OPEN_DECISIONS.md` and release notes for every milestone.
6. If a decision is explicitly reserved for user clarification (`Redetect` conflict policy), implement only reversible safe behavior. Do not silently make a destructive default.
7. If an integration capability is unverified (VEGAS marker API, Electron packaging, codec compatibility), log it as a blocker and test before promising functionality.

## Security and repo hygiene

- Repository is **PRIVATE** for the owner's personal use. Keep it private; never push recordings, personal clips, screenshots containing account details, full system paths with personal info, API keys, `.env`, databases, FFmpeg binaries without license checks, `.veg` originals or finished renders. Do not add a PrecutTool product license or publish the app unless the owner changes this direction.
- Avoid storing filenames/paths/usernames from the user's workstation in issue bodies or diagnostic examples.
- Use secret-free fixtures with synthetic/test generated video sequences where possible. Keep local media outside repo with ignored folder.
- Prefer low-privilege local IPC; secure Electron preload, isolate renderer, don't load external HTML or enable Node in renderer.
- Implement diagnostics exports with token/path redaction.

## Verification to report after every milestone

Provide: changed code files, exact commands/tests and results, observed UI/VEGAS behavior, known limitations, next milestone, and Git commit/PR links. Do not claim work done without code/tests/output evidence.

## Current repo status

At initialization: documentation only. Do **not** mark user requirements "implemented" until local source is onboarded and tested.
