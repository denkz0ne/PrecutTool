# FFmpeg distribution record

PrecutTool packages `ffmpeg.exe` and `ffprobe.exe` from this pinned BtbN LGPL release:

- Release: [`autobuild-2026-10-06-13-06`](https://github.com/BtbN/FFmpeg-Builds/releases/tag/autobuild-2026-10-06-13-06)
- Asset: `ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0.zip`
- Download: <https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-06-13-06/ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0.zip>
- SHA-256: `a697c415abec5f10f1a62cd276ae2123350973a3454d58a3041c4176606fb173`
- FFmpeg source revision reported by the binaries: `n9.0.2-22-g46d8f462ee`
- Archive license notice: `LICENSE.txt` (LGPL v3)
- Files copied into the app: `ffmpeg.exe`, `ffprobe.exe`, and `LICENSE.txt` only

`scripts/Prepare-FFmpeg.ps1` downloads this exact archive, checks the SHA-256, extracts the tools and license notice, and checks the executable version. The desktop package points its runtime configuration at these bundled binaries. Reproducibility does not imply that the upstream archive is itself the corresponding-source offer for every linked component.

The upstream `ffmpeg -buildconf` was inspected for this pinned build. It enables version 3 but contains neither `--enable-gpl` nor `--enable-nonfree`; the build does not advertise `libx264`. For H.264 export, PrecutTool prefers `libx264` only when an externally configured build provides it; the bundled build uses Windows Media Foundation (`h264_mf`).

## Release source-offer checklist

This record is not a legal opinion and does not claim that source-distribution obligations are complete. Before redistributing the binary in a public PrecutTool release:

1. Identify and preserve the exact FFmpeg source tree for `g46d8f462ee`, the BtbN build scripts/revision used for the asset, and source or notices for every linked library in `-buildconf`.
2. Determine the applicable source offer and redistribution terms for the actual executable distribution model; verify corresponding-source coverage and any required written offer duration/availability.
3. Publish the applicable source bundle or stable source-offer link alongside the Windows assets, with the license and build configuration records.
4. Include an About/license notice in the application and a notice/link next to the GitHub release download.
5. Recheck all linked-library licenses, the exact final binaries, and any codec/patent considerations for the intended distribution and jurisdictions.

FFmpeg's official licensing page distinguishes LGPL and GPL build options and gives a checklist for LGPL-linked library distributions: <https://www.ffmpeg.org/legal.html>. BtbN's build variants and scripts are documented at <https://github.com/BtbN/FFmpeg-Builds>. Do not treat this document or those upstream pages as legal advice.
