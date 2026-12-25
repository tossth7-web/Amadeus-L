# Amadeus-L Plus 一键环境自检脚本 (Doctor)
# 用法：在 PowerShell 中运行 .\plus_scripts\Check-Amadeus-Env.ps1
$ErrorActionPreference = 'SilentlyContinue'
$scriptsDir = $PSScriptRoot
$proj = Split-Path $scriptsDir -Parent

$pass = 0
$warn = 0
$fail = 0

function Check-Item([string]$label, [string]$status, [string]$detail = '') {
    switch ($status) {
        'OK'   { $script:pass++; Write-Host "[ OK ] $label" -ForegroundColor Green -NoNewline }
        'WARN' { $script:warn++; Write-Host "[WARN] $label" -ForegroundColor Yellow -NoNewline }
        'FAIL' { $script:fail++; Write-Host "[FAIL] $label" -ForegroundColor Red -NoNewline }
    }
    if ($detail) { Write-Host " — $detail" } else { Write-Host "" }
}

function Test-Port([int]$port) {
    try {
        $c = New-Object Net.Sockets.TcpClient('127.0.0.1', $port)
        $c.Close()
        return $true
    } catch {
        return $false
    }
}

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  Amadeus-L Plus 环境自检 (Doctor)" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "项目目录: $proj`n"

# 1. Python venv / system Python
$backPy = Join-Path $proj '.venv\Scripts\python.exe'
if (Test-Path $backPy) {
    $pyVer = (& $backPy --version 2>&1) -join ' '
    Check-Item "后端虚拟环境 (.venv)" 'OK' $pyVer
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pyVer = (python --version 2>&1) -join ' '
    Check-Item "后端 Python (系统环境)" 'WARN' "未找到 .venv，将使用系统 $pyVer"
} else {
    Check-Item "Python 环境" 'FAIL' "未找到 .venv 也未在 PATH 中找到 python"
}

# 2. Frontend dist & Node.js
$distIndex = Join-Path $proj 'frontend\dist\index.html'
if (Test-Path $distIndex) {
    Check-Item "前端构建产物 (frontend/dist)" 'OK' "可直接由 Flask 5050 托管，无需常驻 Vite"
} else {
    Check-Item "前端构建产物 (frontend/dist)" 'FAIL' "缺失，请在 frontend 目录执行 npm run build"
}

if (Get-Command node -ErrorAction SilentlyContinue) {
    $nodeVer = (node --version 2>&1) -join ' '
    Check-Item "Node.js (仅重新构建前端时需要)" 'OK' $nodeVer
} else {
    Check-Item "Node.js" 'WARN' "未检测到，若仅使用已构建 dist 可忽略"
}

# 3. Optional TTS & Memory sidecar envs
$voicePy = Join-Path $proj 'GPT-SoVITS\.venv\Scripts\python.exe'
if (Test-Path $voicePy) {
    Check-Item "GPT-SoVITS 语音环境 (可选)" 'OK' "支持 15 分钟空闲休眠 & 按需唤醒"
} else {
    Check-Item "GPT-SoVITS 语音环境 (可选)" 'WARN' "未安装，将以纯文字模式运行"
}

$memPy = Join-Path $proj 'memory_sidecar\venv\Scripts\python.exe'
if (Test-Path $memPy) {
    Check-Item "CharacterMemory 长期记忆环境 (可选)" 'OK' "默认 CM_EMBED_BITS=16 + 20 分钟空闲卸载"
} else {
    Check-Item "CharacterMemory 长期记忆环境 (可选)" 'WARN' "未安装，将跳过跨对话长期记忆"
}

# 4. FFmpeg (optional for audio/video helpers)
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
    Check-Item "FFmpeg (可选)" 'OK' "已就绪"
} else {
    Check-Item "FFmpeg (可选)" 'WARN' "未检测到，音频流式回放/视频处理可能受限"
}

# 5. API / Model configuration presence (never prints secrets!)
$serverFile = Join-Path $proj 'backend\llm_server.txt'
$modelFile = Join-Path $proj 'backend\data\llm_model.txt'
if (Test-Path $serverFile) {
    $srv = (Get-Content $serverFile -Raw -ErrorAction SilentlyContinue).Trim()
    Check-Item "模型接口配置 (backend/llm_server.txt)" 'OK' $(if ($srv) { $srv } else { '内容为空，请在网页设置中填写' })
} else {
    Check-Item "模型接口配置 (backend/llm_server.txt)" 'WARN' "缺失，启动后可在网页「设置」中配置"
}

if (Test-Path $modelFile) {
    $mdl = (Get-Content $modelFile -Raw -ErrorAction SilentlyContinue).Trim()
    if ($mdl) {
        Check-Item "模型名称配置 (backend/data/llm_model.txt)" 'OK' $mdl
    } else {
        Check-Item "模型名称配置 (backend/data/llm_model.txt)" 'WARN' "内容为空，启动后请在网页「设置」中选择模型"
    }
} else {
    Check-Item "模型名称配置 (backend/data/llm_model.txt)" 'WARN' "未创建，启动后请在网页「设置」中配置"
}

# 6. Runtime port status
Write-Host "`n--- 当前本地端口状态 ---" -ForegroundColor Cyan
foreach ($p in @(
    @{ Port = 5050; Name = "主后端 + 前端 (Flask)" },
    @{ Port = 9870; Name = "长期记忆引擎 (CharacterMemory)" },
    @{ Port = 9880; Name = "语音合成引擎 (GPT-SoVITS)" }
)) {
    if (Test-Port $p.Port) {
        Check-Item "端口 $($p.Port) — $($p.Name)" 'OK' "运行中"
    } else {
        Check-Item "端口 $($p.Port) — $($p.Name)" 'WARN' "未运行（正常待机或尚未启动）"
    }
}

# 7. Workspace directory
$ws = if ($env:AMADEUS_WORKSPACE) { $env:AMADEUS_WORKSPACE } else { Join-Path $proj 'workspace' }
if (Test-Path $ws) {
    Check-Item "工作区目录" 'OK' $ws
} else {
    Check-Item "工作区目录" 'WARN' "尚未创建（首次使用时自动创建）: $ws"
}

Write-Host "`n=========================================" -ForegroundColor Cyan
Write-Host "  结果: $pass 通过 | $warn 提示 | $fail 失败" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
if ($fail -gt 0) { exit 1 } else { exit 0 }
