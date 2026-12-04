# PrecutTool 0.13.1 verification for issues #40–#42

Baseline `90868c8d527ceea74b3ccfee18fd9993f5618a78`. This branch contains capability probes and layout geometry. The three issues have further implementation and acceptance gates.

## Baseline preservation

- Legacy VEGAS export keeps its existing manifest, overlap, marker policy, preserve-frames retiming, archive and Used-after-save workflow. Assembly will need an explicit, separate timing policy.
- Clips retain their stable IDs, manual trims, flags, tags and event times. Assembly will reference existing clip IDs, while Review and Assembly must use the same clamped trim operation.
- The Electron app, detector, queue, installer, FFmpeg selection and database are untouched in this stage. All media used here was synthetic.

## #40 · Layout and VEGAS

- VEGAS Pro 21.0 build 108 is installed. The current bridge compiled with `csc.exe /target:library /reference:<installed ScriptPortal.Vegas.dll> scripts/BuildBlockFrontProject.cs`. The real application exited before the bridge could confirm the synthetic legacy export, and neither a result file nor a `.veg` was produced.
- The installed XML documentation exposes `VideoMotionKeyframe.Bounds` on a video event, `VideoTrack.TrackMotion` with keyframes, event effects, project video/audio properties, grouping, and render arguments. This verifies API availability. The rendered ROI/destination, group editing, FX persistence, and persistence of a planned render target still need a native save/reopen and screenshot using synthetic inputs. `RenderArgs.OutputFile` describes a render invocation and is insufficient evidence of a persistent project render destination.
- The pure layout mapper now resolves normalized independent ROI and destination edges, honors pixel aspect and anchors, and produces the visible rectangles for contain, cover and stretch. Pass these resolved rectangles to the preview and the export plan. A derived background will resolve again from the original MAIN ROI against a full-canvas box, independently of MAIN placement or its effective cover crop.
- The assembly timing planner retains ordered IDs and source timestamps, uses the lowest known source FPS by default, and rounds cumulative cuts in output frames. Real-time playback is the default. Preserving source frames is explicit. Unknown FPS requires a manual output rate, and an interval that occupies zero output frames produces a preflight error.
- Before deciding between per-event effects and track-level transforms, test two adjacent events on a track with different destination boxes, reopen, compare emitted frame geometry and move/trim the group. Preserve only transformations and effects validated in the installed VEGAS.

## #41 · Local MCP

The official Python SDK Streamable HTTP probe uses only a synthetic PNG. Install `mcp==2.3.0` and `uvicorn` in a disposable development environment and run `python scripts/probe_mcp_transport.py`. The local environment could not resolve the test dependencies. GitHub Actions on Windows passed initialize, tool discovery, tool call, PNG MIME type and exact image bytes. The desktop dependency lock is untouched.

| Workflow | Current entry point | Shared implementation needed for MCP |
|---|---|---|
| Project/source/clip reads and statistics | `/api/projects`, `/api/videos`, `/api/highlights`, project statistics and render routes | Explicit project IDs, consistent filters and bounded pages with stable ordering |
| Clip edits and review | Highlight update/flag and video review routes | Extract existing validation and commit logic, compare expected revision in the same transaction, refresh GUI context |
| Detection | Scan, detect, proposals, pause/resume and cancel routes | Use the same app job registry and queue. Return job state keyed by stable IDs |
| Vision | Media and thumbnail routes | Resolve registered source ID, constrain time/ROI/size, reuse bounded decoding, return image MIME and source-time metadata |
| Export | Existing preflight token and bridge routes | Reuse staged export lifecycle and history. Add ordered layout-aware plans after #40 supports them |
| Settings/diagnostics | Settings, diagnostics, backup and UI context routes | Allowlist typed, scoped operations and redact secrets. Keep backup and state-changing operations separate |
| Merge and remove | Project/source management routes | Add transactional plan/commit that checks dependencies and revisions, including zero-Pick sources and shared references |

Use the existing backend process and one application lifetime. Validate SDK lifespan, loopback Host and Origin checks, independent MCP credentials and revocation, and token scope before exposing the first PrecutTool tool. Desktop-authenticated routes must keep their current behavior. A successful SDK probe alone does not establish app authorization, an installed desktop lifecycle or multimodal inference.

## #42 · FFmpeg baseline on Windows

PATH selected FFmpeg 9.0.2 Gyan full build for this experiment. The machine has an Intel Core i7-13650HX with 20 logical processors and lists Intel UHD Graphics (driver 32.0.101.7076) and GeForce RTX 5050 Laptop GPU (32.0.16.2147). The probe exercised D3D11VA auto and explicit indices 0 and 1. These runs verified a D3D11 decoder pixel format but did not map indices to adapter names.

Run `python scripts/benchmark_hud_decode.py --ffmpeg ffmpeg --crop 556:412:1344:182 --adapter auto --adapter 0 --adapter 1 <1080p60-source>`. For 1440p120 use `--crop 742:548:1792:244 --seconds 5`. The two synthetic inputs were H.264 `testsrc2` at 1920×1080/60 for 8 seconds and 2560×1440/120 for 5 seconds, encoded with `libx264 -preset ultrafast -pix_fmt yuv420p`. The probe uses BGR24 out, a single filter thread, 2 Hz sampling and three trials per candidate. Both resolutions were tested during the same session, so contention and cache state can affect timings.

| Decode path | 1080p60 median (s) | 1440p120 median (s) | Raw bytes match 2-thread CPU baseline |
|---|---:|---:|---|
| CPU 2 threads | 1.09 | 1.68 | Yes |
| CPU 4 threads | 1.13 | 1.39 | Yes |
| CPU 8 threads | 0.74 | 1.21 | Yes |
| CPU automatic | 0.59 | 0.93 | Yes |
| D3D11VA auto | 3.06 | 6.34 | No |
| D3D11VA index 0 | 4.23 | 5.73 | No |
| D3D11VA index 1 | 2.52 | 4.35 | No |

All candidates produced 16 and 10 frames respectively for the two inputs. The measured D3D11VA download/crop paths are unsuitable for automatic selection on these fixtures. This is a decode/crop measurement. Timing on representative recordings, OCR/event equivalence, CPU utilization, SMB and background gaming behavior remain open. Prioritize automatic CPU threads as a candidate for end-to-end testing against the current settings before changing runtime defaults.

An isolated CLI pilot used the locally installed PrecutTool 0.13.2 backend, a scratch SQLite database and a 10-second synthetic 1080p60 H.264 recording with yellow HUD rewards. Through a temporary decode-argument shim, 2 CPU threads, automatic CPU threads and D3D11VA index 1 each produced 20 frames, four OCR attempts, Kill at 2 s, Death at 6 s, and one merged highlight in all three trials. The D3D11VA Kill mask delta differed slightly. Wall-time medians, including process startup and OCR, were 11.584 s, 14.427 s and 10.218 s respectively, with a 6.831–24.220 s range across candidates and overlapping local work during the pilot. Use these runs as event-parity evidence for this fixture only. They are too noisy to justify a performance policy.

## Verification

- `python -m unittest discover -s tests -p test_layout_geometry.py -v` with `PYTHONPATH=src` passed five tests.
- `python -m unittest discover -s tests -p test_assembly_timing.py -v` with `PYTHONPATH=src` passed five tests, including 1,001 hard cuts at 30000/1001 FPS.
- `python -m py_compile scripts/benchmark_hud_decode.py scripts/probe_mcp_transport.py` passed. The FFmpeg probe ran locally on both fixtures.
- Baseline `npm run test:desktop` passed 13 checks. Two failed in the local environment because `yaml` was missing and creating a test symlink returned `EPERM`.
- Local `pytest` and official SDK runtime dependencies were unavailable. The first Windows Actions run failed while downloading the expired development FFmpeg archive. The CI test runner now uses a pinned FFmpeg 9.0.2 test fixture toolchain. Real VEGAS export remains unverified for this branch.
