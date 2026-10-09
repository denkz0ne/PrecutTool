[CmdletBinding()]
param(
    [int]$PollSeconds = 5,
    [int]$ReplayResetDelaySeconds = 35
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms

$logDirectory = Join-Path (Split-Path -Parent $PSScriptRoot) "logs"
$logPath = Join-Path $logDirectory "nvidia_replay_guard.log"
$handled = @{}

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

function Write-GuardLog([string]$Message) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -LiteralPath $logPath -Value "$stamp $Message"
}

function Test-BlockFrontProcess($Process) {
    $commandLine = [string]$Process.CommandLine
    return $commandLine -match "(?i)(profiles[\\/]+blockfront|\\bblockfront\\b)"
}

Write-GuardLog "BlockFront NVIDIA Replay Guard started."

while ($true) {
    $blockFrontProcesses = @(
        Get-CimInstance Win32_Process -Filter "Name = 'javaw.exe'" -ErrorAction SilentlyContinue |
            Where-Object { Test-BlockFrontProcess $_ }
    )
    $runningIds = @{}

    foreach ($process in $blockFrontProcesses) {
        $processId = [int]$process.ProcessId
        $runningIds[$processId] = $true
        if ($handled.ContainsKey($processId)) {
            continue
        }

        $handled[$processId] = $true
        Write-GuardLog "BlockFront detected (PID $processId). Waiting $ReplayResetDelaySeconds seconds for its final resolution."
        Start-Sleep -Seconds $ReplayResetDelaySeconds

        if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) {
            Write-GuardLog "BlockFront exited before replay reset (PID $processId)."
            continue
        }

        [System.Windows.Forms.SendKeys]::SendWait("%+{F10}")
        Start-Sleep -Seconds 2
        [System.Windows.Forms.SendKeys]::SendWait("%+{F10}")
        Write-GuardLog "Instant Replay restarted after BlockFront reached its final display mode (PID $processId)."
    }

    foreach ($processId in @($handled.Keys)) {
        if (-not $runningIds.ContainsKey($processId) -and -not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) {
            $handled.Remove($processId)
        }
    }

    Start-Sleep -Seconds $PollSeconds
}
