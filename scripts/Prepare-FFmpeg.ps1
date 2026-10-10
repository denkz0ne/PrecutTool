$ErrorActionPreference = 'Stop'

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$minimalSource = $env:PRECUTTOOL_MINIMAL_FFMPEG_DIR
$destination = Join-Path $repoRoot 'dist\ffmpeg'

function Get-Sha256([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose(); $stream.Dispose() }
}

if ($minimalSource) {
    $resolvedSource = (Resolve-Path -LiteralPath $minimalSource).Path
    $requiredFiles = @('ffmpeg.exe', 'ffprobe.exe', 'LICENSE.txt', 'BUILD-CONFIG.txt', 'SHA256SUMS.txt')
    foreach ($name in $requiredFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $resolvedSource $name) -PathType Leaf)) {
            throw "Minimal FFmpeg source offer is missing $name."
        }
    }
    foreach ($line in Get-Content -LiteralPath (Join-Path $resolvedSource 'SHA256SUMS.txt')) {
        if ($line -match '^([0-9a-fA-F]{64})\s+\*?(.+)$') {
            $expected = $Matches[1].ToLowerInvariant()
            $name = $Matches[2].Trim()
            $file = Join-Path $resolvedSource $name
            if (-not (Test-Path -LiteralPath $file -PathType Leaf) -or (Get-Sha256 $file) -ne $expected) {
                throw "Minimal FFmpeg source-offer checksum failed: $name"
            }
        } else {
            throw 'Minimal FFmpeg checksum manifest contains an invalid line.'
        }
    }
    $resolvedDistRoot = Join-Path $repoRoot 'dist'
    New-Item -ItemType Directory -Path $resolvedDistRoot -Force | Out-Null
    $resolvedDistRoot = (Resolve-Path -LiteralPath $resolvedDistRoot).Path
    if (Test-Path -LiteralPath $destination) {
        $resolvedDestination = (Resolve-Path -LiteralPath $destination).Path
        if (-not $resolvedDestination.StartsWith($resolvedDistRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to replace FFmpeg package directory outside dist: $resolvedDestination"
        }
        Remove-Item -LiteralPath $resolvedDestination -Recurse -Force
    }
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $resolvedSource 'ffmpeg.exe') -Destination $destination
    Copy-Item -LiteralPath (Join-Path $resolvedSource 'ffprobe.exe') -Destination $destination
    Copy-Item -LiteralPath (Join-Path $resolvedSource 'LICENSE.txt') -Destination $destination
    Copy-Item -LiteralPath (Join-Path $resolvedSource 'BUILD-CONFIG.txt') -Destination $destination
    $toolVersion = (& (Join-Path $destination 'ffmpeg.exe') -version | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or $toolVersion -notmatch 'n9\.0\.2-22-g46d8f462ee') {
        throw "Minimal FFmpeg version verification failed: $toolVersion"
    }
    Write-Output "Prepared checksum-verified minimal FFmpeg $toolVersion in dist\ffmpeg."
    exit 0
}

$version = 'autobuild-2026-10-06-13-06'
$archiveName = 'ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0.zip'
$sha256 = 'a697c415abec5f10f1a62cd276ae2123350973a3454d58a3041c4176606fb173'
$releaseUrl = "https://github.com/BtbN/FFmpeg-Builds/releases/download/$version/$archiveName"
$buildRoot = Join-Path $repoRoot 'build\ffmpeg-vendor'
$archivePath = Join-Path $buildRoot $archiveName
$extractRoot = Join-Path $buildRoot 'unpacked'
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null

if (Test-Path -LiteralPath $archivePath) {
    $actualHash = Get-Sha256 $archivePath
    if ($actualHash -ne $sha256) {
        throw "Existing FFmpeg archive cache has an unexpected SHA-256. Remove it manually after inspection: $archivePath"
    }
} else {
    Invoke-WebRequest -Uri $releaseUrl -OutFile $archivePath
    $actualHash = Get-Sha256 $archivePath
    if ($actualHash -ne $sha256) {
        Remove-Item -LiteralPath $archivePath -Force
        throw "Downloaded FFmpeg archive failed SHA-256 verification."
    }
}

$expandedToolRoot = Join-Path $extractRoot 'ffmpeg-n9.0.2-22-g46d8f462ee-win64-lgpl-9.0'
$sourceDirectory = Join-Path $expandedToolRoot 'bin'
$licensePath = Join-Path $expandedToolRoot 'LICENSE.txt'
if (-not ((Test-Path -LiteralPath (Join-Path $sourceDirectory 'ffmpeg.exe')) -and
          (Test-Path -LiteralPath (Join-Path $sourceDirectory 'ffprobe.exe')) -and
          (Test-Path -LiteralPath $licensePath))) {
    if (Test-Path -LiteralPath $extractRoot) {
        $resolvedExtract = (Resolve-Path -LiteralPath $extractRoot).Path
        if (-not $resolvedExtract.StartsWith((Join-Path $repoRoot 'build') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to replace extraction outside the repository build directory: $resolvedExtract"
        }
        Remove-Item -LiteralPath $resolvedExtract -Recurse -Force
    }
    Expand-Archive -LiteralPath $archivePath -DestinationPath $extractRoot
}
if (-not ((Test-Path -LiteralPath (Join-Path $sourceDirectory 'ffmpeg.exe')) -and
          (Test-Path -LiteralPath (Join-Path $sourceDirectory 'ffprobe.exe')) -and
          (Test-Path -LiteralPath $licensePath))) {
    throw 'Pinned FFmpeg archive does not contain the expected tools and license notice.'
}

$resolvedDist = (Resolve-Path (Join-Path $repoRoot 'dist') -ErrorAction SilentlyContinue)
if (-not $resolvedDist) {
    New-Item -ItemType Directory -Path (Join-Path $repoRoot 'dist') -Force | Out-Null
    $resolvedDist = Resolve-Path (Join-Path $repoRoot 'dist')
}
$destination = Join-Path $resolvedDist.Path 'ffmpeg'
if (Test-Path -LiteralPath $destination) {
    $resolvedDestination = (Resolve-Path -LiteralPath $destination).Path
    if (-not $resolvedDestination.StartsWith($resolvedDist.Path + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to replace FFmpeg package directory outside dist: $resolvedDestination"
    }
    Remove-Item -LiteralPath $resolvedDestination -Recurse -Force
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $sourceDirectory 'ffmpeg.exe') -Destination $destination
Copy-Item -LiteralPath (Join-Path $sourceDirectory 'ffprobe.exe') -Destination $destination
Copy-Item -LiteralPath $licensePath -Destination (Join-Path $destination 'LICENSE.txt')

$toolVersion = (& (Join-Path $destination 'ffmpeg.exe') -version | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or $toolVersion -notmatch 'n9\.0\.2-22-g46d8f462ee') {
    throw "Bundled FFmpeg version verification failed: $toolVersion"
}
Write-Output "Prepared verified FFmpeg $toolVersion in dist\ffmpeg (archive SHA-256 $sha256)."
