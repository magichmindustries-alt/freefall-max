# Freefall for Windows, the app: the voice orb at the top of the screen
# with the model's cursor resting on it, with local Ollama models (qwen3.5 4B
# sees and acts, lfm3-omni hears and speaks). Nothing to set up. The model has
# a mouse and keyboard of its own; yours stay yours.
# Starts the brain with a fresh owner token, then freefall-gui; quitting the
# app (right-click the orb > Quit Freefall) stops both.
#
#   powershell -ExecutionPolicy Bypass -File clients\windows\scripts\freefall-app.ps1
#   powershell -ExecutionPolicy Bypass -File clients\windows\scripts\freefall-app.ps1 -Model qwen4:latest -Context 32768
param(
    [string]$Model = "qwen3.5:4b",     # sees the screen and plans: any vision model `ollama list` shows
    [string]$Ears = "lfm3-omni:2b",    # hears you: an Ollama model with the audio capability
    [int]$Context = 65536,             # the planner's context (never under 32k; qwen3.5 4B can go to 262,144)
    [int]$EarsContext = 8192,          # the speech model's: an utterance or a spoken reply is short
    [int]$Port = 8765
)
$ErrorActionPreference = "Stop"
# The brain: FREEFALL_BRAIN_EXE, else the project's .venv, else `freefall` on
# PATH, else C:\ffvenv.
$Brain = $env:FREEFALL_BRAIN_EXE
$Venv = Join-Path $PSScriptRoot "..\..\..\.venv\Scripts\freefall.exe"
if (-not $Brain -and (Test-Path $Venv)) { $Brain = $Venv }
if (-not $Brain) { $Brain = (Get-Command freefall -ErrorAction SilentlyContinue).Source }
if (-not $Brain) { $Brain = "C:\ffvenv\Scripts\freefall.exe" }
# The optimized build when there is one: screenshots, speech detection and
# drawing run several times faster than in the debug build.
$Targets = @($env:CARGO_TARGET_DIR, (Join-Path $PSScriptRoot "..\..\target"), "C:\ft") | Where-Object { $_ }
$App   = @(foreach ($t in $Targets) { "$t\release\freefall-gui.exe"; "$t\debug\freefall-gui.exe" }) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $App) { $App = Join-Path $PSScriptRoot "..\..\target\release\freefall-gui.exe" }
$Url   = "ws://127.0.0.1:$Port/v1/session"
foreach ($f in $Brain, $App) { if (-not (Test-Path $f)) { throw "missing: $f (build: cargo build --release -p freefall-windows-gui)" } }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Something already listens on port $Port (another Freefall?). Quit it first, or pass -Port 8775."
    exit 3
}

# Owner proof: the brain started here serves only the app holding this token.
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$env:FREEFALL_OWNER_TOKEN = -join ($bytes | ForEach-Object { $_.ToString("x2") })
$env:FREEFALL_OWNER_BRAIN = $Url

# What the model sees: 10 pictures a second, sharp enough to read (1920
# wide), and with each newest one two small ones of the last seconds, so it
# sees that a window opened. It asks before sending an email, paying, or
# deleting for good, and otherwise just does it.
$env:FREEFALL_MAX_EDGE = "1920"
$env:FREEFALL_EARLIER_FRAMES = "2"
$env:FREEFALL_RING_SIZE = "48"
$env:FREEFALL_CONFIRM_FOR = "email"

# Speed: Ollama sets the memory for a model's context aside on the graphics
# card, so the planner runs as a copy with $Context. With 65,536 tokens
# qwen3.5 4B takes 5.6 GB, all on the card, and its first command comes in 0.3
# to 0.7 s. The copy shares the model's files (nothing is downloaded);
# `ollama rm` removes it.
# At sign-in Ollama may not be up yet: wait for it, and start it if need be.
function Test-Ollama { try { Invoke-RestMethod "http://127.0.0.1:11434/api/version" -TimeoutSec 2 | Out-Null; $true } catch { $false } }
for ($i = 0; $i -lt 90 -and -not (Test-Ollama); $i++) {
    if ($i -eq 15) { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden }
    Start-Sleep -Seconds 1
}
$models = (& ollama list 2>$null) -join "`n"
if ($Context -gt 0) {
    $planner = "freefall-" + (($Model -replace ':latest$', '') -replace '[^A-Za-z0-9._-]', '-') + "-" + [int]($Context / 1024) + "k"
    if ($models -notmatch [regex]::Escape($planner)) {
        Write-Host "Making $planner ($Model with a $Context-token context)..."
        $file = Join-Path $env:TEMP "freefall-planner.Modelfile"
        Set-Content -Path $file -Encoding ascii -Value @("FROM $Model", "PARAMETER num_ctx $Context")
        & ollama create $planner -f $file 2>$null | Out-Null
        Remove-Item $file -ErrorAction SilentlyContinue
        $models = (& ollama list 2>$null) -join "`n"
    }
    if ($models -match [regex]::Escape($planner)) { $Model = $planner }
    else { Write-Host "Could not make $planner; using $Model as it is." }
}

# The speech model as a copy with a small context too: at its default 128k
# it needs 2.5 GB of GPU memory, more than the planner leaves free on a
# 16 GB GPU, so Ollama would evict the planner to hear you (and reload it,
# about 40 s, for the next step). At 8k it takes 1.8 GB and both stay loaded.
# The app reads replies aloud with the same copy (FREEFALL_SPEAK_MODEL).
if ($EarsContext -gt 0 -and $models -match [regex]::Escape($Ears)) {
    $earsCopy = "freefall-" + (($Ears -replace ':2b$', '' -replace ':latest$', '') -replace '[^A-Za-z0-9._-]', '-') + "-" + [int]($EarsContext / 1024) + "k"
    if ($models -notmatch [regex]::Escape($earsCopy)) {
        Write-Host "Making $earsCopy ($Ears with a $EarsContext-token context)..."
        $file = Join-Path $env:TEMP "freefall-ears.Modelfile"
        Set-Content -Path $file -Encoding ascii -Value @("FROM $Ears", "PARAMETER num_ctx $EarsContext")
        & ollama create $earsCopy -f $file 2>$null | Out-Null
        Remove-Item $file -ErrorAction SilentlyContinue
        $models = (& ollama list 2>$null) -join "`n"
    }
    if ($models -match [regex]::Escape($earsCopy)) { $Ears = $earsCopy }
    else { Write-Host "Could not make $earsCopy; using $Ears as it is." }
}
$env:FREEFALL_SPEAK_MODEL = $Ears

# Speech stays on this PC: lfm3-omni in Ollama hears you (and, with Spoken
# replies on in Settings, reads replies aloud); else parakeet if installed.
$brainArgs = @("serve", "--port", "$Port", "--provider", "ollama:$Model", "--only-named-hosted")
if ($models -match [regex]::Escape($Ears)) { $brainArgs += @("--stt", "ollama:$Ears") }
elseif (((& $Brain speech-model status parakeet:v3 2>$null) -join "`n") -match "parakeet:v3 (installed|ready)") { $brainArgs += @("--stt", "parakeet:v3") }
else { Write-Host "No speech model: run 'ollama pull $Ears' to talk to Freefall." }

# Instant answers: both models loaded now and kept loaded while Freefall
# runs (Ollama would unload them after 5 idle minutes, and loading them again
# takes a while). Quitting lets Ollama unload them again.
function Set-Loaded([string]$name, $keep) {
    $body = @{ model = $name; keep_alive = $keep } | ConvertTo-Json
    try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/generate" -Method Post -Body $body -ContentType "application/json" -TimeoutSec 300 | Out-Null; $true }
    catch { Write-Host "Ollama could not load ${name}: $($_.Exception.Message)"; $false }
}
Write-Host "Loading $Model and $Ears into memory (the first time takes about a minute)..."
$warm = @($Model)
if ($brainArgs -contains "ollama:$Ears") { $warm += $Ears }
foreach ($m in $warm) { [void](Set-Loaded $m "-1m") }

Write-Host "Starting the Freefall brain (ollama:$Model, hearing with $Ears); its log: ~\.freefall\brain.log"
# The brain's output goes to a log beside the app's settings.
$LogDir = Join-Path $env:USERPROFILE ".freefall"
New-Item -ItemType Directory -Force $LogDir | Out-Null
$brainProc = Start-Process -FilePath $Brain -WindowStyle Hidden -PassThru -ArgumentList $brainArgs `
    -RedirectStandardOutput (Join-Path $LogDir "brain.log") -RedirectStandardError (Join-Path $LogDir "brain-errors.log")
try {
    for ($i = 0; $i -lt 120 -and -not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue); $i++) {
        Start-Sleep -Seconds 1
        if ($brainProc.HasExited) { throw "the brain exited (code $($brainProc.ExitCode))" }
    }
    Write-Host "Freefall is on: the orb at the top of your screen hears you. Tap it, or press Esc twice, to stop a task."
    # Wait for the app itself: Start-Process -Wait also waits for every
    # program the app opened (PowerPoint, say), so the brain outlived the app.
    $appProc = Start-Process -FilePath $App -ArgumentList @("--brain", $Url) -PassThru
    # Meanwhile the models stay loaded: an update of Ollama or a sleep of the
    # PC drops them, and the next request would wait 15 seconds for them.
    while (-not $appProc.WaitForExit(60000)) { foreach ($m in $warm) { [void](Set-Loaded $m "-1m") } }
}
finally {
    if (-not $brainProc.HasExited) { Stop-Process -Id $brainProc.Id -Force; Write-Host "Brain stopped." }
    foreach ($m in $warm) { [void](Set-Loaded $m "5m") }
}
