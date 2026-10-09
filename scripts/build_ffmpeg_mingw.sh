#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build_root="${repo_root}/build/ffmpeg-minimal"
commit="46d8f462eeb87ee1f704d8c44a0ee24fca471ad1"
source_sha256="56999ad7cdcfbe520e989e38ac763341fab71b367ef8c20434117f8d1b7204a9"
source_archive="${build_root}/FFmpeg-${commit}.tar.gz"
source_url="https://github.com/FFmpeg/FFmpeg/archive/${commit}.tar.gz"
source_dir="${build_root}/FFmpeg-${commit}"
prefix="${build_root}/prefix"
package_dir="${build_root}/package"

mkdir -p "${build_root}"
case "${source_dir}" in
  "${repo_root}/build/ffmpeg-minimal/"*) ;;
  *) echo 'Refusing to build outside the repository build directory.' >&2; exit 1 ;;
esac
if [[ ! -f "${source_archive}" ]]; then
  curl --fail --location --silent --show-error "${source_url}" --output "${source_archive}"
fi
printf '%s  %s\n' "${source_sha256}" "${source_archive}" | sha256sum --check --status
rm -rf "${source_dir}" "${prefix}" "${package_dir}"
mkdir -p "${source_dir}"
tar -xzf "${source_archive}" --strip-components=1 -C "${source_dir}"

configure_args=(
  --arch=x86_64
  --target-os=mingw32
  --cross-prefix=x86_64-w64-mingw32-
  --cc=x86_64-w64-mingw32-gcc
  --cxx=x86_64-w64-mingw32-g++
  --enable-cross-compile
  --disable-autodetect
  --disable-debug
  --disable-ffplay
  --enable-d3d11va
  --enable-mediafoundation
  --extra-version=22-g46d8f462ee
  --enable-static
  --disable-shared
  --prefix="${prefix}"
  --bindir="${prefix}/bin"
  --extra-ldflags=-static
)

cd "${source_dir}"
./configure "${configure_args[@]}"
make -j"$(nproc)" REVISION=n9.0.2
make install REVISION=n9.0.2

mkdir -p "${package_dir}"
cp "${prefix}/bin/ffmpeg.exe" "${prefix}/bin/ffprobe.exe" "${package_dir}/"
cp COPYING.LGPLv2.1 "${package_dir}/LICENSE.txt"
cat > "${package_dir}/BUILD-CONFIG.txt" <<EOF
FFmpeg source commit: ${commit}
Source archive SHA-256: ${source_sha256}
Source archive: ${source_url}
Upstream version identity: n9.0.2-22-g46d8f462ee (make REVISION=n9.0.2, --extra-version=22-g46d8f462ee)
Build script: scripts/build_ffmpeg_mingw.sh from the PrecutTool source repository
Configure arguments: ${configure_args[*]}
Build command: make -j\$(nproc) REVISION=n9.0.2 && make install REVISION=n9.0.2
Licensing: No external library --enable-lib* options, --enable-gpl, --enable-nonfree, or --enable-version3 flags were used. Native Media Foundation encoding is enabled for Windows H.264 export.
EOF
cp "${repo_root}/scripts/build_ffmpeg_mingw.sh" "${package_dir}/build_ffmpeg_mingw.sh"
cp "${source_archive}" "${package_dir}/FFmpeg-source-${commit}.tar.gz"
x86_64-w64-mingw32-objdump -p "${package_dir}/ffmpeg.exe" > "${package_dir}/ffmpeg-imports.txt"
x86_64-w64-mingw32-objdump -p "${package_dir}/ffprobe.exe" > "${package_dir}/ffprobe-imports.txt"
if grep -Eiq 'DLL Name: (lib[a-z0-9_-]+|pthread|SDL|zlib)[^[:space:]]*\.dll' "${package_dir}/ffmpeg-imports.txt" "${package_dir}/ffprobe-imports.txt"; then
  echo 'FFmpeg unexpectedly depends on a non-Windows runtime DLL.' >&2
  exit 1
fi
(cd "${package_dir}" && sha256sum "FFmpeg-source-${commit}.tar.gz" ffmpeg.exe ffprobe.exe LICENSE.txt BUILD-CONFIG.txt build_ffmpeg_mingw.sh ffmpeg-imports.txt ffprobe-imports.txt > SHA256SUMS.txt)
