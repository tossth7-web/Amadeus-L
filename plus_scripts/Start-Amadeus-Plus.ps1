# Portable Amadeus-L Plus Launcher (Zero hardcoded paths)
$ErrorActionPreference = 'SilentlyContinue'
$scriptsDir = $PSScriptRoot
$proj = Split-Path $scriptsDir -Parent

function Test-Port([int]$port) {
    try {
        $c = New-Object Net.Sockets.TcpClient('127.0.0.1', $port)
        $c.Close()
        return $true
    } catch {
        return $false
    }
}

# Lean thread & tokenizer defaults to curb CPU RAM bloat
if (-not $env:AMADEUS_WORKSPACE) {
    $env:AMADEUS_WORKSPACE = Join-Path $proj 'workspace'
}
$env:OPENBLAS_NUM_THREADS = '2'
$env:OMP_NUM_THREADS = '2'
$env:MKL_NUM_THREADS = '2'
$env:TOKENIZERS_PARALLELISM = 'false'
$env:PYTHONUNBUFFERED = '1'
if (-not $env:AMADEUS_VOICE_IDLE_SECONDS) { $env:AMADEUS_VOICE_IDLE_SECONDS = '900' }
if (-not $env:CM_EMBED_BITS) { $env:CM_EMBED_BITS = '16' }
if (-not $env:CM_IDLE_UNLOAD_SECONDS) { $env:CM_IDLE_UNLOAD_SECONDS = '1200' }

# 1. Optional voice engine (GPT-SoVITS, port 9880)
$voicePy = Join-Path $proj 'GPT-SoVITS\.venv\Scripts\python.exe'
if ((Test-Path $voicePy) -and (-not (Test-Port 9880))) {
    Remove-Item (Join-Path $proj 'backend\data\voice_watchdog_paused.flag') -ErrorAction SilentlyContinue
    $env:AMADEUS_SKIP_NLTK_FETCH = '1'
    Start-Process -FilePath $voicePy `
        -ArgumentList '-u', 'start_gptsovits.py' `
        -WorkingDirectory (Join-Path $proj 'backend') `
        -WindowStyle Hidden
}

# 2. Optional long-term memory sidecar (port 9870)
$memPy = Join-Path $proj 'memory_sidecar\venv\Scripts\python.exe'
if ((Test-Path $memPy) -and (-not (Test-Port 9870))) {
    $env:HF_HOME = Join-Path $proj 'memory_sidecar\hf_cache'
    Start-Process -FilePath $memPy `
        -ArgumentList '-u', 'cm_sidecar.py' `
        -WorkingDirectory (Join-Path $proj 'memory_sidecar') `
        -WindowStyle Hidden
}

# 3. Amadeus backend + built frontend static host (Flask, port 5050)
$backPy = Join-Path $proj '.venv\Scripts\python.exe'
if (-not (Test-Path $backPy)) { $backPy = 'python.exe' }
if (-not (Test-Port 5050)) {
    Start-Process -FilePath $backPy `
        -ArgumentList '-u', 'main.py' `
        -WorkingDirectory (Join-Path $proj 'backend') `
        -WindowStyle Hidden
}

for ($i = 0; $i -lt 30; $i++) {
    if (Test-Port 5050) { break }
    Start-Sleep -Milliseconds 500
}

# Open standalone app window (Edge preferred, fallback to Chrome, then default browser)
$url = 'http://127.0.0.1:5050'
$candidates = @(
    'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    'C:\Program Files\Google\Chrome\Application\chrome.exe'
)
$browser = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($browser) {
    Start-Process -FilePath $browser -ArgumentList "--app=$url", "--window-size=1280,820"
} else {
    Start-Process $url
}

# 4. Launch silent system tray companion
$trayRunning = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'Amadeus-Tray-Plus\.ps1' }
$trayVbs = Join-Path $scriptsDir 'Launch-Tray-Plus.vbs'
if (-not $trayRunning -and (Test-Path $trayVbs)) {
    Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$trayVbs`"" -WorkingDirectory $scriptsDir
}
