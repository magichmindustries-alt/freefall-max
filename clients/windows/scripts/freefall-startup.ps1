# Puts Freefall in this user's Startup folder, so it starts at sign-in.
# -Remove takes it out again.
param([switch]$Remove)
$ErrorActionPreference = "Stop"
$link = Join-Path ([Environment]::GetFolderPath("Startup")) "Freefall.lnk"
if ($Remove) {
    if (Test-Path $link) { Remove-Item $link }
    Write-Host "Freefall no longer starts at sign-in."
    return
}
$launcher = Join-Path $PSScriptRoot "freefall-app.ps1"
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$launcher`""
$s.WorkingDirectory = Split-Path $PSScriptRoot
$s.WindowStyle = 7
$s.Description = "Freefall voice control"
$s.Save()
Write-Host "Freefall will start at sign-in: $link"
