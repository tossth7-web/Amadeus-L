# Portable Amadeus-L Plus Windows System Tray Companion (Zero dependencies)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

# Win32 helper: global hotkey (Alt+A) + focus existing Amadeus window
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

public class AmadeusHotkeyWindow : NativeWindow, IDisposable {
    private const int WM_HOTKEY = 0x0312;
    private const uint MOD_ALT = 0x0001;
    private const uint MOD_NOREPEAT = 0x4000;
    private const uint VK_A = 0x41;
    private const int HOTKEY_ID = 0xA1A0;

    [DllImport("user32.dll")]
    private static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);
    [DllImport("user32.dll")]
    private static extern bool UnregisterHotKey(IntPtr hWnd, int id);
    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    public event Action HotkeyPressed;
    public bool Registered { get; private set; }

    public AmadeusHotkeyWindow() {
        CreateHandle(new CreateParams());
        Registered = RegisterHotKey(this.Handle, HOTKEY_ID, MOD_ALT | MOD_NOREPEAT, VK_A);
    }

    protected override void WndProc(ref Message m) {
        if (m.Msg == WM_HOTKEY && m.WParam.ToInt32() == HOTKEY_ID) {
            if (HotkeyPressed != null) HotkeyPressed();
        }
        base.WndProc(ref m);
    }

    public void Dispose() {
        if (Registered) {
            UnregisterHotKey(this.Handle, HOTKEY_ID);
            Registered = false;
        }
        if (this.Handle != IntPtr.Zero) DestroyHandle();
    }
}
"@ -ReferencedAssemblies System.Windows.Forms

$scriptsDir = $PSScriptRoot
$appUrl = "http://127.0.0.1:5050"
$apiBase = "http://127.0.0.1:5050"
$stopScript = Join-Path $scriptsDir "Stop-Amadeus-Plus.ps1"

function Show-AmadeusToast([string]$title, [string]$message) {
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $t = [System.Security.SecurityElement]::Escape($title)
        $m = [System.Security.SecurityElement]::Escape($message)
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml("<toast duration=`"long`"><visual><binding template=`"ToastGeneric`"><text>$t</text><text>$m</text></binding></visual><audio src=`"ms-winsoundevent:Notification.Reminder`" /></toast>")
        $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
        $appId = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
    } catch { }
}

function Open-AmadeusWindow {
    try {
        $existing = Get-Process msedge, chrome -ErrorAction SilentlyContinue |
            Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match '^Amadeus' } |
            Select-Object -First 1
        if ($existing) {
            [AmadeusHotkeyWindow]::ShowWindow($existing.MainWindowHandle, 9) | Out-Null
            [AmadeusHotkeyWindow]::SetForegroundWindow($existing.MainWindowHandle) | Out-Null
            return
        }
    } catch { }
    Start-Process -FilePath "msedge.exe" -ArgumentList "--app=$appUrl"
}

function Update-TrayTooltip {
    try {
        $modeMap = @{ quiet = "安静"; balanced = "平衡"; clingy = "黏人" }
        $p = Invoke-RestMethod -Uri "$apiBase/amadeus_proactive/status" -TimeoutSec 2
        $e = Invoke-RestMethod -Uri "$apiBase/amadeus_eco/status" -TimeoutSec 2
        $mLabel = if ($modeMap.ContainsKey([string]$p.mode)) { $modeMap[[string]$p.mode] } else { [string]$p.mode }
        $cnt = "$($p.today_count)/$($p.preset.max_per_day)"
        $vState = if ($e.voice_up) { "✓" } elseif ($e.voice_sleeping) { "休眠" } else { "×" }
        $memState = if ($e.memory_up) { "✓" } else { "×" }
        $tip = if ($e.eco) { "Amadeus | 轻量模式 | 主动$cnt" } else { "Amadeus | $mLabel $cnt | 音$vState 记$memState" }
    } catch {
        $tip = "Amadeus | 后端离线 (5050)"
    }
    if ($tip.Length -gt 63) { $tip = $tip.Substring(0, 63) }
    $tray.Text = $tip
}

$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Icon = [System.Drawing.SystemIcons]::Application
$tray.Text = "Amadeus-L Plus — 后台提醒守护中"
$tray.Visible = $true

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$miOpen = $menu.Items.Add("打开 / 唤起 Amadeus (Alt+A)")
$miOpen.Add_Click({ Open-AmadeusWindow })

$miProactive = New-Object System.Windows.Forms.ToolStripMenuItem("主动模式")
$setMode = {
    param([string]$mode, [string]$label)
    try {
        $body = (@{ mode = $mode } | ConvertTo-Json)
        Invoke-RestMethod -Method Post -Uri "$apiBase/amadeus_proactive/mode" -ContentType "application/json" -Body $body -TimeoutSec 5 | Out-Null
        Show-AmadeusToast "Amadeus · 主动模式" "已切换为：$label"
    } catch {
        Show-AmadeusToast "Amadeus" "无法连接后端 (5050)。"
    }
}
$miProactive.DropDownItems.Add("安静克制（≤2次/天）").Add_Click({ & $setMode "quiet" "安静克制" })
$miProactive.DropDownItems.Add("平衡自然（≤3次/天，默认）").Add_Click({ & $setMode "balanced" "平衡自然" })
$miProactive.DropDownItems.Add("更黏人一点（≤5次/天）").Add_Click({ & $setMode "clingy" "更黏人一点" })
$miProactive.DropDownItems.Add("-") | Out-Null
$miProactive.DropDownItems.Add("立即试触发一次").Add_Click({
    try {
        $res = Invoke-RestMethod -Method Post -Uri "$apiBase/amadeus_proactive/trigger" -ContentType "application/json" -Body '{"force":true}' -TimeoutSec 45
        if ($res.ok -and $res.triggered) {
            Show-AmadeusToast "Amadeus · 主动消息已发送" "$($res.event.zh)"
        } else {
            Show-AmadeusToast "Amadeus" "未能触发：$($res.error)$($res.skip)"
        }
    } catch {
        Show-AmadeusToast "Amadeus" "试触发失败，请检查模型接口配置。"
    }
})
$menu.Items.Add($miProactive) | Out-Null

$menu.Items.Add("-") | Out-Null
$menu.Items.Add("一键释放大内存 (轻量模式)").Add_Click({
    try {
        Invoke-RestMethod -Method Post -Uri "$apiBase/amadeus_eco/enter" -TimeoutSec 20 | Out-Null
        Show-AmadeusToast "Amadeus · 轻量模式" "已释放记忆与语音引擎，保留聊天与提醒。"
    } catch { }
})
$menu.Items.Add("恢复完整模式 (记忆+语音)").Add_Click({
    try {
        Invoke-RestMethod -Method Post -Uri "$apiBase/amadeus_eco/exit" -TimeoutSec 15 | Out-Null
        Show-AmadeusToast "Amadeus · 完整模式" "正在后台恢复记忆与语音引擎。"
    } catch { }
})

$menu.Items.Add("-") | Out-Null
$menu.Items.Add("彻底退出并释放显存").Add_Click({
    if ($hotkey) { $hotkey.Dispose() }
    $tray.Visible = $false
    $tray.Dispose()
    Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$stopScript`"" -WindowStyle Hidden
    [System.Windows.Forms.Application]::Exit()
})

$tray.ContextMenuStrip = $menu
$tray.Add_DoubleClick({ Open-AmadeusWindow })

# Global hotkey Alt+A to bring Amadeus to the front
$hotkey = New-Object AmadeusHotkeyWindow
$hotkey.Add_HotkeyPressed({ Open-AmadeusWindow })

# Refresh tray hover tooltip every 30s
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 30000
$timer.Add_Tick({ Update-TrayTooltip })
Update-TrayTooltip
$timer.Start()

$hkNote = if ($hotkey.Registered) { "按 Alt+A 随时唤起主界面。" } else { "（Alt+A 已被其他程序占用）" }
Show-AmadeusToast "Amadeus-L Plus" "托盘守护已启动。$hkNote"
[System.Windows.Forms.Application]::Run()
