# FFmpeg distribution record

PrecutTool packages `ffmpeg.exe` and `ffprobe.exe` from this pinned BtbN LGPL release:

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

`scripts/Prepare-FFmpeg.ps1` downloads this exact archive, checks the SHA-256, extracts the tools and license notice, and checks the executable version. The desktop package points its runtime configuration at these bundled binaries. Reproducibility does not imply that the upstream archive is itself the corresponding-source offer for every linked component.

The upstream `ffmpeg -buildconf` and `ffmpeg -L` were inspected for this pinned build. The binary is static, enables version 3, and reports LGPL v3 or later; its configuration contains neither `--enable-gpl` nor `--enable-nonfree` and disables `libx264`/`libx265`. The build enables many optional external libraries (including dav1d, AOM, libvpx, SVT-AV1, OpenH264, libxml2, libass and others). `LICENSE.txt` is the FFmpeg LGPLv3 text; it is not a complete inventory of the external libraries' licenses or sources. For H.264 export, PrecutTool prefers `libx264` only when an externally configured build provides it; the bundled build uses Windows Media Foundation (`h264_mf`).

## Minimal native-codec build experiment

The exact FFmpeg source archive above is used by `scripts/build_ffmpeg_mingw.sh` and `.github/workflows/build-minimal-ffmpeg.yml`. The workflow run [37981056393](https://github.com/denkz0ne/PrecutTool/actions/runs/37981056393) succeeded and produced Windows x64 FFmpeg/ffprobe binaries, the exact source tarball, LGPL text, build configuration and checksum manifest. The resulting executables imported only Windows system DLLs; FFmpeg reported Media Foundation as its sole external integration, with no optional `--enable-lib*`, GPL, nonfree or version3 configure flags. On Windows, the candidate listed `h264_mf`, encoded a generated 2-second H.264/AAC MP4, and ffprobe read its codecs, dimensions and duration. This candidate has not yet been used for a VEGAS clip-preparation roundtrip and is not yet the current application package.

The first successful artifact reported the parent PrecutTool Git hash as its FFmpeg version because FFmpeg's version script discovered the enclosing repository. A second attempt using only `--extra-version` and a third setting shell `revision` still included the app hash; FFmpeg's Makefile overwrites that variable from its `REVISION` make variable. The build now passes `REVISION=n9.0.2` to `make` and `make install`, plus `--extra-version=22-g46d8f462ee`; the next executable must report `n9.0.2-22-g46d8f462ee` before use. `scripts/Prepare-FFmpeg.ps1` supports `PRECUTTOOL_MINIMAL_FFMPEG_DIR` to verify an artifact's `SHA256SUMS.txt` and expected FFmpeg version before copying the tools/license/build configuration into a local app package. The existing BtbN path remains the default for ordinary local builds until the corrected candidate and release workflow are validated.

## Release source-offer checklist

This record is not a legal opinion and does not claim that source-distribution obligations are complete. Before redistributing the binary in a public PrecutTool release:

1. Preserve the exact FFmpeg source tree at `46d8f462eeb87ee1f704d8c44a0ee24fca471ad1`, the PrecutTool build script and exact configure record, and verify the final executable has no linked third-party codec libraries beyond Windows system APIs.
2. Determine the applicable source offer and redistribution terms for the actual executable distribution model; verify corresponding-source coverage and any required written offer duration/availability.
3. Publish the applicable source bundle or stable source-offer link alongside the Windows assets, with the license and build configuration records.
4. Include an About/license notice in the application and a notice/link next to the GitHub release download.
5. Recheck all bundled-component licenses, the exact final binaries, and any codec/patent considerations for the intended distribution and jurisdictions.

FFmpeg's official licensing page distinguishes LGPL and GPL build options and gives a checklist for LGPL-linked library distributions: <https://www.ffmpeg.org/legal.html>. BtbN's build variants and scripts are documented at <https://github.com/BtbN/FFmpeg-Builds>. Do not treat this document or those upstream pages as legal advice.
