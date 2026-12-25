# Stop all Amadeus-L Plus background services and free VRAM
$ErrorActionPreference = 'SilentlyContinue'
$procs = Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -match 'python|node') -and
    ($_.CommandLine -match 'start_gptsovits\.py|cm_sidecar\.py|backend.*main\.py|frontend.*vite')
}
foreach ($p in $procs) {
    taskkill /PID $p.ProcessId /T /F 2>$null | Out-Null
}
Add-Type -AssemblyName PresentationFramework
[System.Windows.MessageBox]::Show("Amadeus 后台服务已关闭，显存已释放。", "Amadeus-L Plus", "OK", "Information") | Out-Null
