[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$taskName = "BlockFront Replay Guard"
$scriptPath = Join-Path $PSScriptRoot "Start-BlockFrontReplayGuard.ps1"
$powershellPath = Join-Path $PSHOME "powershell.exe"
$arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$scriptPath`""
$action = New-ScheduledTaskAction -Execute $powershellPath -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

try {
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Description "Restarts NVIDIA Instant Replay once after BlockFront reaches its final resolution." -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    Write-Output "Installed and started: $taskName"
}
catch {
    $startupFolder = [Environment]::GetFolderPath([Environment+SpecialFolder]::Startup)
    $shortcutPath = Join-Path $startupFolder "BlockFront Replay Guard.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $powershellPath
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.WindowStyle = 7
    $shortcut.Save()
    Start-Process -FilePath $powershellPath -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    Write-Output "Installed in Startup and started: $taskName"
}
