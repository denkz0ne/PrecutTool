# FFmpeg distribution record

Development builds can still use this pinned BtbN LGPL release; the final release build uses the minimal native-codec artifact recorded below:

- Release: [`autobuild-2026-10-06-13-06`](https://github.com/BtbN/FFmpeg-Builds/releases/tag/autobuild-2026-10-06-13-06)
- Asset: `ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0.zip`
- Download: <https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-06-13-06/ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0.zip>
- SHA-256: `a697c415abec5f10f1a62cd276ae2123350973a3454d58a3041c4176606fb173`
- FFmpeg source revision reported by the binaries: `n9.0.2-22-g46d8f462ee`
- Exact FFmpeg source commit: `46d8f462eeb87ee1f704d8c44a0ee24fca471ad1`
- Exact upstream source archive: <https://github.com/FFmpeg/FFmpeg/archive/46d8f462eeb87ee1f704d8c44a0ee24fca471ad1.tar.gz>
- Verified source archive SHA-256: `56999ad7cdcfbe520e989e38ac763341fab71b367ef8c20434117f8d1b7204a9` (17,330,308 bytes)
- Archive license notice: `LICENSE.txt` (LGPL v3)
- Files copied into the app: `ffmpeg.exe`, `ffprobe.exe`, and `LICENSE.txt` only
- BtbN build workflow: [run 37462055680](https://github.com/BtbN/FFmpeg-Builds/actions/runs/37462055680), job `112270343585` (`win64, lgpl 9.0`, success)
- BtbN build-script revision used by that run: `9acad4a9ef1583096af7836cc1e9c8cbcb4d3950`
- FFmpeg source line in the build log: `release/9.0`; executable reports source revision `n9.0.2-22-g46d8f462ee`
- Matching BtbN shared-library asset exists for the same FFmpeg revision: `ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-shared-9.0.zip` (SHA-256 `c6a4d770f93248d62a3ea55b8fa42855f5a6adc078e5db370a51fc7f2487114e`); it has not been substituted or runtime-validated

Without `PRECUTTOOL_MINIMAL_FFMPEG_DIR`, `scripts/Prepare-FFmpeg.ps1` downloads this BtbN archive, checks its SHA-256, extracts the tools and license notice, and checks the executable version. The earlier package used these binaries; they are retained as a development-build fallback only. Reproducibility does not imply that the upstream archive is itself the corresponding-source offer for every linked component.

The upstream `ffmpeg -buildconf` and `ffmpeg -L` were inspected for this pinned build. The binary is static, enables version 3, and reports LGPL v3 or later; its configuration contains neither `--enable-gpl` nor `--enable-nonfree` and disables `libx264`/`libx265`. The build enables many optional external libraries (including dav1d, AOM, libvpx, SVT-AV1, OpenH264, libxml2, libass and others). `LICENSE.txt` is the FFmpeg LGPLv3 text; it is not a complete inventory of the external libraries' licenses or sources. For H.264 export, PrecutTool prefers `libx264` only when an externally configured build provides it; the bundled build uses Windows Media Foundation (`h264_mf`).

## Minimal native-codec Windows build

The exact FFmpeg source archive is used by `scripts/build_ffmpeg_mingw.sh` and `.github/workflows/build-minimal-ffmpeg.yml`. Corrected workflow [37983700184](https://github.com/denkz0ne/PrecutTool/actions/runs/37983700184) succeeded and produced FFmpeg/ffprobe, the exact source tarball, LGPL notice, build configuration and complete checksum manifest. The executable reports `n9.0.2-22-g46d8f462ee`; SHA-256 values are `6345f8b98f6c5bbfd379577762fbd1dd8d4894a2a3a3e875d79724dae201d2b2` (`ffmpeg.exe`) and `f81e4bb1c1c24edfc3f5732b3e613962ac60a3e0bf46cdecd81c1c12c8f2cd36` (`ffprobe.exe`). Import tables contain Windows system DLLs only. FFmpeg reports Media Foundation as its only external integration, with no optional `--enable-lib*`, GPL, nonfree or version3 configure flags.

On Windows, the candidate exposed `h264_mf`, encoded and decoded a generated H.264/AAC MP4, and ffprobe reported the expected codecs, dimensions and four-second duration. `scripts/Prepare-FFmpeg.ps1` verified every artifact checksum and the exact executable version, then copied the tools, license and build configuration into the local runtime folder. `prepare_vegas_media` used these binaries to prepare a two-second H.264/AAC clip with the original marker preserved in its manifest. The rebuilt 0.2.0 NSIS and portable packages contain `n9.0.2-22-g46d8f462ee`; packaged relink UI smoke passed, and first-run legacy-database import was exercised through both unpacked and portable EXEs using isolated synthetic profiles. An isolated NSIS upgrade from 0.1.0 to 0.2.0 preserved the imported project and selected clip. Package hashes and sizes are recorded in `docs/PROGRESS.md`; the release workflow/source offer has not yet been run on GitHub or reviewed for publication.

## Release source-offer checklist

This record is not a legal opinion and does not claim that source-distribution obligations are complete. Before redistributing the binary in a public PrecutTool release:

1. Preserve the exact FFmpeg source tree at `46d8f462eeb87ee1f704d8c44a0ee24fca471ad1`, the PrecutTool build script and exact configure record, and verify the final executable has no linked third-party codec libraries beyond Windows system APIs.
2. Determine the applicable source offer and redistribution terms for the actual executable distribution model; verify corresponding-source coverage and any required written offer duration/availability.
3. Publish the applicable source bundle or stable source-offer link alongside the Windows assets, with the license and build configuration records.
4. Include an About/license notice in the application and a notice/link next to the GitHub release download.
5. Recheck all bundled-component licenses, the exact final binaries, and any codec/patent considerations for the intended distribution and jurisdictions.

FFmpeg's official licensing page distinguishes LGPL and GPL build options and gives a checklist for LGPL-linked library distributions: <https://www.ffmpeg.org/legal.html>. BtbN's build variants and scripts are documented at <https://github.com/BtbN/FFmpeg-Builds>. Do not treat this document or those upstream pages as legal advice.
