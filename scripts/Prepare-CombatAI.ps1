param([string]$Destination = (Join-Path $env:LOCALAPPDATA 'PrecutTool\ai\sam2-2.1-torch2.10'))
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# Explicit optional setup only. Never invoked by a normal scan or app startup.
$taskRoot = [IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Force -Path $taskRoot | Out-Null
$runtimeRoot = Join-Path $taskRoot 'runtime'
$modelRoot = Join-Path $taskRoot 'models'
New-Item -ItemType Directory -Force -Path $runtimeRoot,$modelRoot | Out-Null
function Step([double]$value,[string]$phase) {
    [Console]::Error.WriteLine((@{progress=$value;phase=$phase} | ConvertTo-Json -Compress))
}
function Download([string]$url,[string]$path) {
    if (!(Test-Path -LiteralPath $path)) { Invoke-WebRequest -Uri $url -OutFile $path }
}
function Run-Python([string[]]$Arguments) {
    # PowerShell 5 cannot redirect success to error with 1>&2. Native warnings
    # must not abort a successful pip call under ErrorActionPreference=Stop.
    $taskPreviousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $python -I @Arguments 2>&1 | ForEach-Object { [Console]::Error.WriteLine($_) }
        $script:PythonExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $taskPreviousErrorAction
    }
}
try {
    Step .02 'Installing isolated Python (optional download)'
    $pythonArchive = Join-Path $taskRoot 'python-3.12.10-embed-amd64.zip'
    Download 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' $pythonArchive
    if (!(Test-Path -LiteralPath (Join-Path $runtimeRoot 'python.exe'))) { Expand-Archive -LiteralPath $pythonArchive -DestinationPath $runtimeRoot -Force }
    @('python312.zip','.','Lib\site-packages','import site') | Set-Content -LiteralPath (Join-Path $runtimeRoot 'python312._pth') -Encoding ascii
    $python = Join-Path $runtimeRoot 'python.exe'
    # TorchScript inspects stdlib functions (including Enum). The embeddable
    # distribution contains bytecode only, so provide matching official sources
    # inside this isolated runtime, ahead of its bytecode archive.
    Step .04 'Installing matching Python standard-library sources'
    $sourceArchive = Join-Path $taskRoot 'Python-3.12.10.tgz'
    Download 'https://www.python.org/ftp/python/3.12.10/Python-3.12.10.tgz' $sourceArchive
    $extractSources = @'
import pathlib, sys, tarfile
root = pathlib.Path(sys.argv[2]).resolve() / 'stdlib'
root.mkdir(parents=True, exist_ok=True)
prefix = 'Python-3.12.10/Lib/'
with tarfile.open(sys.argv[1], 'r:gz') as archive:
    for member in archive:
        if not member.isfile() or not member.name.startswith(prefix) or not member.name.endswith('.py'):
            continue
        relative = pathlib.PurePosixPath(member.name[len(prefix):])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Unsafe standard-library archive member')
        target = root.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.extractfile(member) as source:
            target.write_bytes(source.read())
if not (root / 'enum.py').is_file():
    raise ValueError('Standard-library source archive is incomplete')
'@
    Run-Python -Arguments @('-c', $extractSources, $sourceArchive, $runtimeRoot)
    if ($PythonExitCode -ne 0) { throw 'Could not provision matching standard-library sources.' }
    @('stdlib','python312.zip','.','Lib\site-packages','import site') | Set-Content -LiteralPath (Join-Path $runtimeRoot 'python312._pth') -Encoding ascii
    $bootstrap = Join-Path $taskRoot 'get-pip.py'
    Download 'https://bootstrap.pypa.io/get-pip.py' $bootstrap
    Run-Python -Arguments @($bootstrap, '--isolated', '--prefix', $runtimeRoot, '--disable-pip-version-check')
    if ($PythonExitCode -ne 0) { throw 'Could not provision optional pip runtime.' }
    Step .10 'Installing PyTorch CUDA runtime (approximately 3 GB)'
    Run-Python -Arguments @('-m', 'pip', '--isolated', 'install', '--prefix', $runtimeRoot, '--disable-pip-version-check', 'torch==2.10.0', 'torchvision==0.25.0', '--index-url', 'https://download.pytorch.org/whl/cu128')
    if ($PythonExitCode -ne 0) { throw 'Could not provision optional PyTorch.' }
    Step .65 'Installing pinned local tracking and OCR dependencies'
    Run-Python -Arguments @('-m', 'pip', '--isolated', 'install', '--prefix', $runtimeRoot, '--disable-pip-version-check', 'setuptools==80.9.0', 'wheel', 'opencv-python-headless==4.12.0.88', 'opencv-python==4.12.0.88', 'rapidocr-onnxruntime==1.4.4', 'hydra-core==1.3.2', 'iopath==0.1.10', 'tqdm', 'pillow')
    if ($PythonExitCode -ne 0) { throw 'Could not provision optional OCR dependencies.' }
    $env:SAM2_BUILD_CUDA = '0'
    Run-Python -Arguments @('-m', 'pip', '--isolated', 'install', '--prefix', $runtimeRoot, '--disable-pip-version-check', '--no-build-isolation', 'https://github.com/facebookresearch/sam2/archive/2b90b9f5ceec907a1c18123530e92e794ad901a4.zip')
    if ($PythonExitCode -ne 0) { throw 'Could not provision pinned SAM2.' }
    Step .90 'Downloading SAM2.1 tiny model (approximately 156 MB)'
    $model = Join-Path $modelRoot 'sam2.1_hiera_tiny.pt'
    Download 'https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt' $model
    if ((Get-FileHash -LiteralPath $model -Algorithm SHA256).Hash -ne '7402E0D864FA82708A20FBD15BC84245C2F26DFF0EB43A4B5B93452DEB34BE69') { throw 'Model integrity verification failed. Remove the incomplete model and retry.' }
    $verifyInference = @'
import sys, torch, numpy as np, rapidocr_onnxruntime
from sam2.build_sam import build_sam2
from sam2.sam2_image_predictor import SAM2ImagePredictor
assert torch.__version__.startswith('2.10.')
device = 'cuda' if torch.cuda.is_available() else 'cpu'
model = build_sam2('configs/sam2.1/sam2.1_hiera_t.yaml', sys.argv[1], device=device, apply_postprocessing=False)
with torch.inference_mode():
    predictor = SAM2ImagePredictor(model)
    predictor.set_image(np.zeros((64, 64, 3), dtype=np.uint8))
    masks, _, _ = predictor.predict(point_coords=np.array([[32, 32]], dtype=np.float32), point_labels=np.array([1]), multimask_output=True)
    assert masks.shape[1:] == (64, 64)
'@
    Step .97 'Verifying actual local model inference'
    Run-Python -Arguments @('-c', $verifyInference, $model)
    if ($PythonExitCode -ne 0) { throw 'Optional runtime inference verification failed.' }
    # Publish readiness only after inference and the official model digest passed.
    # The application still performs its own actual model/device capability probe.
    $taskReadyTemporary = Join-Path $taskRoot 'setup-ready.json.partial'
    $taskReadyFinal = Join-Path $taskRoot 'setup-ready.json'
    @{schema=1;torch='2.10.0';sam2_commit='2b90b9f5ceec907a1c18123530e92e794ad901a4';model_sha256='7402E0D864FA82708A20FBD15BC84245C2F26DFF0EB43A4B5B93452DEB34BE69'} | ConvertTo-Json -Compress | Set-Content -LiteralPath $taskReadyTemporary -Encoding utf8
    Move-Item -LiteralPath $taskReadyTemporary -Destination $taskReadyFinal -Force
    Step 1 'Optional runtime ready; configure analysis separately'
    @{runtime_python=$python;model_path=$model;model_config='configs/sam2.1/sam2.1_hiera_t.yaml'} | ConvertTo-Json -Compress
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
