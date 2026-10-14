# Optional automatic combat analysis — issue 28

Status: experimental implementation is included in the 0.12.0 local build; issue 28 remains open for real-footage accuracy evidence.
The historical 0.11 template prototype is documented separately in
[COMBAT_ANALYSIS_PROTOTYPE.md](COMBAT_ANALYSIS_PROTOTYPE.md).

## User workflow

Basic detection remains the default. Advanced analysis and automatic scheduling
after basic detection are both disabled initially. Enabling one does not enable
the other. Settings expose an explicit optional runtime installation, cancellation,
model/device check, quality/window/cache limits, player aliases and HUD calibration.
No model is downloaded on application startup or a normal scan.

The optional SAM2 sidecar runs locally in an isolated Python installation. It can
propose targets automatically or use a manually selected target. Source, clip,
Kill-event and batch actions enqueue bounded work on one worker. Progress, cancel,
interrupted/failed jobs and explicit retries remain separate from the basic queue.

Review the target overlay and source-time anchors. Accept or reject the proposal,
or correct an individual value. Unknown values remain empty. Reruns preserve
manual corrections but require a new acceptance of new evidence. Existing clip
names and edits never change silently. `{victim}` becomes available to explicit
Apply naming only for accepted, current and unambiguous identity.

## Runtime and isolation

`scripts/Prepare-CombatAI.ps1` provisions Python 3.12.10, matching standard-library
sources, PyTorch 2.10.0 / torchvision 0.25.0 CUDA 12.8, pinned SAM2 commit
`2b90b9f5ceec907a1c18123530e92e794ad901a4`, RapidOCR and SAM2.1 tiny weights.
The weight SHA-256 is verified before publishing readiness. Python uses `-I`,
pip uses `--isolated --prefix`, and only the optional runtime's paths are placed
in its `_pth` file. Neither normal scans nor the core application require PyTorch.

Readiness requires actual image inference, not merely importing packages or
loading weights. Matching stdlib `.py` sources are needed by TorchScript even
though Python's embedded bytecode distribution can otherwise import modules.
Cancellation terminates the owned sidecar/decoder process tree. The existing
basic workflow remains available if optional setup or model inference fails.

An optional local ASCII font atlas can corroborate pixel-font characters. It is
not bundled or downloaded. Bitmap overlap and runner-up separation are measured
scores, not calibrated probabilities. An unreadable or ambiguous glyph must not
be silently substituted with a plausible nickname.

## Evidence rules

- Use decoded source presentation timestamps. Native refinement retains every
  frame, including slightly irregular 120 FPS intervals. Sampling for coarse
  tracking must not change the source timestamps or the source video.
- AV1 can use the bundled FFmpeg NVIDIA decoder when OpenCV cannot decode any
  frames. Integer PTS and stream time base preserve source precision. Unsupported
  hardware/decoding fails explicitly.
- Candidate masks near the reticle require reverse tracking and independent
  forward agreement. Only the contiguous verified identity can support actions;
  masks reacquired after a gap are not stitched into it.
- Dense refinement carries the exact verified mask across an identical source
  frame. A bounding-box re-prompt alone can select background cover instead of
  a partially exposed target.
- Shot proposals require independent HUD evidence and target geometry at source
  frames within the observed shot bracket. An ammo change alone is insufficient.
- A killfeed row alone cannot identify the object. Resolve owner/assist/victim
  roles, animated rows and repeated observations, then corroborate the tracked
  target's terminal transition. Notification time is not physical lethal-hit time.
- Mask disappearance is not first appearance or death. The current automatic
  appearance rule supports independently verified image-edge entry; cover,
  scope changes and window boundaries remain unknown without manual review.
- Numeric intervals require both supported endpoints and retain their combined
  temporal uncertainty. They measure visible actions, not a player's mental
  recognition or physiological reaction time.

## Current evaluation evidence

The isolated installer passed actual CUDA image inference on the evaluation
workstation. The final real H.264 run completed in approximately 255 seconds.
It found a calibrated ammo decrease and hit marker, but SAM2's forward and reverse
masks did not agree across the scope transition. The confidence-gated result
therefore has no tracked target, victim assignment, first-appearance time,
lethal-hit time or response interval. The calibrated pixel-font reader separately
read the owner kill row and victim nickname in the same encounter, but the row
did not persist for the required repeated observations during that end-to-end
window. A lower candidate threshold and exact source-frame insertion now recover
the candidate mask at the hit marker; they do not yet produce a verified track.
This is a confirmed conservative abstention, not positive evidence of complete
automatic target-to-kill association.

The local runtime/model probe, 326 Python tests plus 161 subtests, 20 desktop
tests, and both browser combat workflows pass. The browser checks run against an
isolated synthetic profile. Original recordings, database and VEGAS projects
were not changed. The experimental local build may be used to review proposals;
do not treat unverified identity or timing as measured facts. Issue 28 remains
open pending positive real-footage association evidence; issue 29 remains
explicitly deferred.
