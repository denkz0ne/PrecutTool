[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$serverScript = Join-Path $PSScriptRoot "start_review.py"
$taskName = "BlockFront Highlight Pipeline Review Server"
$startupShortcutName = "BlockFront Highlight Pipeline Review Server.lnk"
$startupFolder = [Environment]::GetFolderPath("Startup")

if (-not (Test-Path -LiteralPath $serverScript)) {
    throw "Review server script was not found: $serverScript"
}

$pythonExe = (& py -3.12 -c "import sys; print(sys.executable)").Trim()
if (-not $pythonExe -or -not (Test-Path -LiteralPath $pythonExe)) {
    throw "Python 3.12 was not found through the py launcher."
}

$pythonw = Join-Path (Split-Path -Parent $pythonExe) "pythonw.exe"
if (-not (Test-Path -LiteralPath $pythonw)) {
    throw "Headless Python was not found: $pythonw"
}

$arguments = '"{0}" --no-browser' -f $serverScript

try {
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval "PT1M" -MultipleInstances IgnoreNew -ExecutionTimeLimit "PT0S"
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    Write-Host "Installed scheduled task: $taskName"
    Write-Host "Review server will start hidden after Windows sign-in."
}
catch {
    # Some Windows setups prohibit per-user scheduled tasks. A pythonw Startup
    # shortcut provides the same headless start at sign-in without a console.
    $shortcutPath = Join-Path $startupFolder $startupShortcutName
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $root
    $shortcut.WindowStyle = 7
    $shortcut.Description = "BlockFront Highlight Pipeline review server"
    $shortcut.Save()

    Start-Process -FilePath $pythonw -ArgumentList @($serverScript, "--no-browser") -WorkingDirectory $root
    Write-Warning "Scheduled Task was unavailable; installed Startup shortcut instead: $shortcutPath"
    Write-Host "Review server will start hidden after Windows sign-in."
}
