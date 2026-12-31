# CCTV & Router Monitor (รุ่นครบวงจร: อัตโนมัติ + ตรวจจับคน AI + บันทึกวิดีโอ + Telegram + พับเก็บมุมจอ + เลือกที่เก็บไฟล์ + เพิ่มกล้องไม่จำกัด)
# เปิดใช้งานผ่านไอคอน "CCTV Router Monitor" บนหน้าจอ Windows
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, System.IO.Compression.FileSystem
[System.Windows.Forms.Application]::EnableVisualStyles()
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AppVersion   = '1.7.0'
$UpdateApiUrl = 'https://api.github.com/repos/kittithonghuang/cctv-router-monitor/releases/latest'
$FallbackWinZipUrl = 'https://github.com/kittithonghuang/cctv-router-monitor/releases/latest/download/CCTV-Monitor-Windows.zip'

$ScriptDir    = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath   = Join-Path $ScriptDir 'config.json'
$VenvPython   = Join-Path $ScriptDir '.venv\Scripts\python.exe'
$WorkerPy     = Join-Path $ScriptDir 'ai_worker.py'
$MobilePy     = Join-Path $ScriptDir 'mobile_server.py'
$DefaultRec   = Join-Path $ScriptDir 'recordings'
$LogDir       = Join-Path $ScriptDir 'logs'
if (-not (Test-Path $DefaultRec)) { New-Item -ItemType Directory -Path $DefaultRec -Force | Out-Null }
if (-not (Test-Path $LogDir))     { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }

$CamHint = 554, 8899, 8000, 37777, 34567
$script:busy          = $false
$script:prevState     = @{}
$script:lastNic       = @{}
$script:cards         = @()
$script:camData       = New-Object System.Collections.ArrayList
$script:routerIp      = '192.168.0.1'
$script:recordDir     = $DefaultRec
$script:retentionDays = 0
$script:autoUpdate    = $true
$script:desktopTheme  = 'light'
$script:latestRel     = $null
$script:tgData        = [pscustomobject]@{ BotToken = ''; ChatId = ''; CooldownSec = 30 }
$script:workers       = @{}
$script:mobileProc    = $null
$script:logPos        = @{}
$script:realExit      = $false
$script:isExiting     = $false
$script:trayShown     = $false
$script:appCtx        = $null

# ---------- Win32 DWM Dark Title Bar Helper (Windows 10/11 Native Look) ----------
try {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class WinDwmTheme {
    [DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);
    public static void SetDarkTitleBar(IntPtr hwnd, bool dark) {
        if (hwnd == IntPtr.Zero) return;
        int val = dark ? 1 : 0;
        try { DwmSetWindowAttribute(hwnd, 20, ref val, 4); } catch {}
        try { DwmSetWindowAttribute(hwnd, 19, ref val, 4); } catch {}
    }
}
"@ -ErrorAction SilentlyContinue
} catch {}

# ---------- UX/UI Pro Max Semantic Theme Tokens (Security Sky Blue Light / Midnight Slate Pro Max Dark) ----------
$script:ColWhite     = [System.Drawing.Color]::White
$script:ColPureWhite = [System.Drawing.Color]::White

function Set-ThemeTokens([string]$mode) {
    $dark = ($mode -eq 'dark')
    $script:desktopTheme = if ($dark) { 'dark' } else { 'light' }
    if ($dark) {
        $script:ColBg        = [System.Drawing.Color]::FromArgb(11, 17, 32)    # #0B1120 Midnight Slate
        $script:ColHead      = [System.Drawing.Color]::FromArgb(17, 24, 39)    # #111827 Charcoal Header
        $script:ColHeadInk   = [System.Drawing.Color]::FromArgb(248, 250, 252) # #F8FAFC
        $script:ColHeadSub   = [System.Drawing.Color]::FromArgb(148, 163, 184) # #94A3B8
        $script:ColHeadBtnBg = [System.Drawing.Color]::FromArgb(30, 41, 59)    # #1E293B
        $script:ColHeadBtnFg = [System.Drawing.Color]::FromArgb(226, 232, 240) # #E2E8F0
        $script:ColHeadPriBg = [System.Drawing.Color]::FromArgb(14, 165, 233)  # #0EA5E9 Crisp Sky
        $script:ColHeadPriFg = [System.Drawing.Color]::FromArgb(8, 47, 73)     # #082F49
        $script:ColCard      = [System.Drawing.Color]::FromArgb(22, 32, 50)    # #162032 Elevated Slate Card
        $script:ColText      = [System.Drawing.Color]::FromArgb(248, 250, 252) # #F8FAFC
        $script:ColSub       = [System.Drawing.Color]::FromArgb(148, 163, 184) # #94A3B8
        $script:ColBlue      = [System.Drawing.Color]::FromArgb(14, 165, 233)  # #0EA5E9 Sky Live
        $script:ColBlueInk   = [System.Drawing.Color]::FromArgb(8, 47, 73)     # #082F49
        $script:ColGreen     = [System.Drawing.Color]::FromArgb(34, 197, 94)   # #22C55E Emerald AI
        $script:ColGreenInk  = [System.Drawing.Color]::FromArgb(5, 46, 22)     # #052E16
        $script:ColGreenBg   = [System.Drawing.Color]::FromArgb(14, 47, 36)    # #0E2F24
        $script:ColGreenTxt  = [System.Drawing.Color]::FromArgb(74, 222, 128)  # #4ADE80
        $script:ColAmber     = [System.Drawing.Color]::FromArgb(245, 158, 11)  # #F59E0B Amber
        $script:ColAmberInk  = [System.Drawing.Color]::FromArgb(28, 25, 23)    # #1C1917
        $script:ColRed       = [System.Drawing.Color]::FromArgb(220, 38, 38)   # #DC2626
        $script:ColRedBg     = [System.Drawing.Color]::FromArgb(51, 20, 27)    # #33141B
        $script:ColRedTxt    = [System.Drawing.Color]::FromArgb(248, 113, 113) # #F87171
        $script:ColGray      = [System.Drawing.Color]::FromArgb(71, 85, 105)   # #475569
        $script:ColGrayBg    = [System.Drawing.Color]::FromArgb(30, 41, 59)    # #1E293B
        $script:ColBtnBg     = [System.Drawing.Color]::FromArgb(30, 41, 59)    # #1E293B
        $script:ColBtnFg     = [System.Drawing.Color]::FromArgb(226, 232, 240) # #E2E8F0
        $script:ColBorder    = [System.Drawing.Color]::FromArgb(51, 65, 85)    # #334155 Crisp Slate Border
        $script:ColLogBg     = [System.Drawing.Color]::FromArgb(7, 13, 25)     # #070D19 Deep Console
        $script:ColLogFg     = [System.Drawing.Color]::FromArgb(134, 239, 172) # #86EFAC
        $script:ColTeal      = [System.Drawing.Color]::FromArgb(20, 184, 166)  # #14B8A6
        $script:ColTealInk   = [System.Drawing.Color]::FromArgb(4, 47, 46)
    } else {
        $script:ColBg        = [System.Drawing.Color]::FromArgb(240, 249, 255) # #F0F9FF Ice Blue
        $script:ColHead      = [System.Drawing.Color]::FromArgb(3, 105, 161)   # #0369A1 Security Sky Blue
        $script:ColHeadInk   = [System.Drawing.Color]::White
        $script:ColHeadSub   = [System.Drawing.Color]::FromArgb(224, 242, 254) # #E0F2FE
        $script:ColHeadBtnBg = [System.Drawing.Color]::FromArgb(7, 89, 133)    # #075985
        $script:ColHeadBtnFg = [System.Drawing.Color]::White
        $script:ColHeadPriBg = [System.Drawing.Color]::White
        $script:ColHeadPriFg = [System.Drawing.Color]::FromArgb(3, 105, 161)
        $script:ColCard      = [System.Drawing.Color]::White
        $script:ColText      = [System.Drawing.Color]::FromArgb(12, 74, 110)   # #0C4A6E
        $script:ColSub       = [System.Drawing.Color]::FromArgb(71, 85, 105)   # #475569
        $script:ColBlue      = [System.Drawing.Color]::FromArgb(2, 117, 184)   # #0275B8
        $script:ColBlueInk   = [System.Drawing.Color]::White
        $script:ColGreen     = [System.Drawing.Color]::FromArgb(22, 163, 74)   # #16A34A
        $script:ColGreenInk  = [System.Drawing.Color]::White
        $script:ColGreenBg   = [System.Drawing.Color]::FromArgb(220, 252, 231)
        $script:ColGreenTxt  = [System.Drawing.Color]::FromArgb(21, 128, 61)
        $script:ColAmber     = [System.Drawing.Color]::FromArgb(245, 158, 11)
        $script:ColAmberInk  = [System.Drawing.Color]::FromArgb(28, 25, 23)
        $script:ColRed       = [System.Drawing.Color]::FromArgb(220, 38, 38)
        $script:ColRedBg     = [System.Drawing.Color]::FromArgb(254, 226, 226)
        $script:ColRedTxt    = [System.Drawing.Color]::FromArgb(185, 28, 28)
        $script:ColGray      = [System.Drawing.Color]::FromArgb(148, 163, 184)
        $script:ColGrayBg    = [System.Drawing.Color]::FromArgb(224, 242, 254)
        $script:ColBtnBg     = [System.Drawing.Color]::FromArgb(224, 242, 254)
        $script:ColBtnFg     = [System.Drawing.Color]::FromArgb(3, 105, 161)
        $script:ColBorder    = [System.Drawing.Color]::FromArgb(186, 230, 253)
        $script:ColLogBg     = [System.Drawing.Color]::FromArgb(15, 23, 42)
        $script:ColLogFg     = [System.Drawing.Color]::FromArgb(134, 239, 172)
        $script:ColTeal      = [System.Drawing.Color]::FromArgb(15, 118, 110)
        $script:ColTealInk   = [System.Drawing.Color]::White
    }
}

function Style-FlatBtn($btn, $bg, $fg, $border = $null, [int]$bSize = 0) {
    if ($null -eq $btn) { return }
    $btn.FlatStyle = 'Flat'
    $btn.Cursor = [System.Windows.Forms.Cursors]::Hand
    $btn.BackColor = $bg
    $btn.ForeColor = $fg
    $btn.FlatAppearance.BorderSize = $bSize
    if ($null -ne $border) { $btn.FlatAppearance.BorderColor = $border }
    $rH = [math]::Min(255, [math]::Max(0, $bg.R + $(if ($bg.GetBrightness() -gt 0.5) { -14 } else { 18 })))
    $gH = [math]::Min(255, [math]::Max(0, $bg.G + $(if ($bg.GetBrightness() -gt 0.5) { -14 } else { 18 })))
    $bH = [math]::Min(255, [math]::Max(0, $bg.B + $(if ($bg.GetBrightness() -gt 0.5) { -14 } else { 18 })))
    $btn.FlatAppearance.MouseOverBackColor = [System.Drawing.Color]::FromArgb($rH, $gH, $bH)
}

function Enable-CardBorder($pnl) {
    $pnl.Add_Paint({
        param($s, $e)
        $pen = New-Object System.Drawing.Pen($script:ColBorder, 1)
        $e.Graphics.DrawRectangle($pen, 0, 0, $s.Width - 1, $s.Height - 1)
        $pen.Dispose()
    })
}

Set-ThemeTokens 'light'

$Dot = [char]0x25CF

# ---------- Config ----------
function Get-DefaultCameras {
    @(
        [pscustomobject]@{ Name = 'กล้อง 1 (หน้าบ้าน)'; Ip = '192.168.0.13'; User = 'admin'; Pass = ''; Path = 'stream1'; ContinuousRecord = $false }
        [pscustomobject]@{ Name = 'กล้อง 2 (หลังบ้าน)'; Ip = '';             User = 'admin'; Pass = ''; Path = 'stream1'; ContinuousRecord = $false }
        [pscustomobject]@{ Name = 'กล้อง 3 (โรงรถ)';    Ip = '';             User = 'admin'; Pass = ''; Path = 'stream1'; ContinuousRecord = $false }
        [pscustomobject]@{ Name = 'กล้อง 4 (ข้างบ้าน)'; Ip = '';             User = 'admin'; Pass = ''; Path = 'stream1'; ContinuousRecord = $false }
    )
}

function Load-Config {
    $def = [pscustomobject]@{
        RouterIp      = '192.168.0.1'
        AutoCheck     = $true
        AutoUpdate    = $true
        DesktopTheme  = 'light'
        SoundAlert    = $true
        RecordDir     = $DefaultRec
        RetentionDays = 0
        Telegram      = [pscustomobject]@{ BotToken = ''; ChatId = ''; CooldownSec = 30 }
        Cameras       = (Get-DefaultCameras)
    }
    if (Test-Path $ConfigPath) {
        try {
            $raw = [System.IO.File]::ReadAllText($ConfigPath, [System.Text.UTF8Encoding]::new($false))
            $cfg = $raw | ConvertFrom-Json
            if ($cfg -and $cfg.Cameras -and @($cfg.Cameras).Count -ge 1) {
                foreach ($c in @($cfg.Cameras)) {
                    if ($null -eq $c.PSObject.Properties['ContinuousRecord']) {
                        $c | Add-Member -NotePropertyName ContinuousRecord -NotePropertyValue $false
                    }
                }
                if ($null -eq $cfg.PSObject.Properties['Telegram'] -or -not $cfg.Telegram) {
                    $cfg | Add-Member -NotePropertyName Telegram -NotePropertyValue $def.Telegram -Force
                }
                if ($null -eq $cfg.PSObject.Properties['RecordDir'] -or -not $cfg.RecordDir) {
                    $cfg | Add-Member -NotePropertyName RecordDir -NotePropertyValue $DefaultRec -Force
                }
                if ($null -eq $cfg.PSObject.Properties['RetentionDays']) {
                    $cfg | Add-Member -NotePropertyName RetentionDays -NotePropertyValue 0 -Force
                }
                if ($null -eq $cfg.PSObject.Properties['AutoUpdate']) {
                    $cfg | Add-Member -NotePropertyName AutoUpdate -NotePropertyValue $true -Force
                }
                if ($null -eq $cfg.PSObject.Properties['DesktopTheme'] -or -not $cfg.DesktopTheme) {
                    $cfg | Add-Member -NotePropertyName DesktopTheme -NotePropertyValue 'light' -Force
                }
                return $cfg
            }
        } catch {}
    }
    $def
}

function Get-ActiveRecordDir {
    $d = if ($script:recordDir) { $script:recordDir.Trim() } else { $DefaultRec }
    if (-not (Test-Path $d)) { try { New-Item -ItemType Directory -Path $d -Force | Out-Null } catch { $d = $DefaultRec } }
    $d
}

function Save-Config {
    $cfg = [pscustomobject]@{
        RouterIp      = $script:routerIp
        AutoCheck     = $true
        AutoUpdate    = [bool]$script:autoUpdate
        DesktopTheme  = $script:desktopTheme
        SoundAlert    = $chkSound.Checked
        RecordDir     = $script:recordDir
        RetentionDays = $script:retentionDays
        Telegram      = $script:tgData
        Cameras       = @($script:camData)
    }
    $json = $cfg | ConvertTo-Json -Depth 5
    [System.IO.File]::WriteAllText($ConfigPath, $json, [System.Text.UTF8Encoding]::new($false))
}

# ---------- Helpers ----------
function Pump { [System.Windows.Forms.Application]::DoEvents() }

function Wait-Tasks($tasks, [int]$timeoutMs = 350) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while (@($tasks | Where-Object { -not $_.IsCompleted }).Count -gt 0 -and $sw.ElapsedMilliseconds -lt $timeoutMs) {
        Pump
        Start-Sleep -Milliseconds 15
    }
}

function Add-Log([string]$msg) {
    if ($txtStatus -and -not $txtStatus.IsDisposed) {
        if ($txtStatus.TextLength -gt 16000) {
            $txtStatus.Text = $txtStatus.Text.Substring($txtStatus.TextLength - 8000)
        }
        $txtStatus.AppendText("[$((Get-Date).ToString('HH:mm:ss'))]  $msg`r`n")
    }
}

function Get-LocalAdapters {
    [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object {
            $_.NetworkInterfaceType.ToString() -in 'Ethernet', 'Wireless80211', 'GigabitEthernet' -and
            $_.Description -notmatch 'Virtual|Hyper-V|Bluetooth|VPN|WSL|Loopback|Wi-Fi Direct'
        } |
        ForEach-Object {
            $ip = $_.GetIPProperties().UnicastAddresses |
                Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1
            $gw = $_.GetIPProperties().GatewayAddresses |
                Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1
            [pscustomobject]@{
                Name    = $_.Name
                Type    = if ($_.NetworkInterfaceType.ToString() -eq 'Wireless80211') { 'Wi-Fi' } else { 'LAN' }
                Up      = ($_.OperationalStatus.ToString() -eq 'Up')
                IP      = if ($ip) { $ip.Address.ToString() } else { '' }
                Gateway = if ($gw) { $gw.Address.ToString() } else { '' }
            }
        }
}

function Detect-RouterIp {
    $gw = Get-LocalAdapters | Where-Object { $_.Up -and $_.Gateway } | Select-Object -First 1
    if ($gw -and $gw.Gateway) { $script:routerIp = $gw.Gateway }
}

function Get-ScanSubnets {
    $subs = New-Object System.Collections.Generic.List[string]
    foreach ($a in @(Get-LocalAdapters | Where-Object { $_.Up -and $_.IP -and -not $_.IP.StartsWith('169.254.') })) {
        $s = ($a.IP.Split('.')[0..2] -join '.')
        if (-not $subs.Contains($s)) { $subs.Add($s) }
    }
    if ($script:routerIp -match '^(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}$') {
        if (-not $subs.Contains($matches[1])) { $subs.Add($matches[1]) }
    }
    if ($subs.Count -eq 0) { $subs.Add('192.168.0') }
    $subs
}

function Probe-Devices([array]$targets, [int]$timeoutMs = 350) {
    $valid = @($targets | Where-Object { $_.Ip -match '^\d{1,3}(\.\d{1,3}){3}$' })
    $pingObjs = @()
    $pingMap = @{}
    $portMap = @{}
    foreach ($t in $valid) {
        $p = New-Object System.Net.NetworkInformation.Ping
        $pingObjs += $p
        $pingMap[$t.Key] = $p.SendPingAsync($t.Ip, $timeoutMs)
        $portMap[$t.Key] = @()
        foreach ($port in $t.Ports) {
            $c = New-Object System.Net.Sockets.TcpClient
            $portMap[$t.Key] += , @($port, $c, $c.ConnectAsync($t.Ip, $port))
        }
    }
    $allTasks = @()
    $allTasks += @($pingMap.Values)
    foreach ($k in $portMap.Keys) {
        foreach ($entry in $portMap[$k]) { $allTasks += $entry[2] }
    }
    if ($allTasks.Count -gt 0) { Wait-Tasks $allTasks $timeoutMs }

    $out = @{}
    foreach ($t in $valid) {
        $pt = $pingMap[$t.Key]
        $pingOk = ($pt.Status -eq 'RanToCompletion' -and $pt.Result.Status -eq 'Success')
        $ms = if ($pingOk) { [int]$pt.Result.RoundtripTime } else { -1 }
        $open = @()
        foreach ($entry in $portMap[$t.Key]) {
            if ($entry[2].Status -eq 'RanToCompletion' -and $entry[1].Connected) { $open += $entry[0] }
            try { $entry[1].Dispose() } catch {}
        }
        $out[$t.Key] = [pscustomobject]@{
            Online    = ($pingOk -or $open.Count -gt 0)
            PingOk    = $pingOk
            Ms        = $ms
            OpenPorts = $open
        }
    }
    foreach ($p in $pingObjs) { try { $p.Dispose() } catch {} }
    $out
}

function Get-SignalText([int]$ms) {
    if ($ms -lt 0) { return 'เชื่อมต่อได้' }
    if ($ms -le 5) { return "สัญญาณดีมาก ($ms ms)" }
    if ($ms -le 25) { return "สัญญาณปกติ ($ms ms)" }
    return "สัญญาณค่อนข้างช้า ($ms ms)"
}

function Handle-Alert([string]$key, [string]$label, [bool]$online) {
    $prev = $script:prevState[$key]
    $now = if ($online) { 'UP' } else { 'DOWN' }
    if ($null -ne $prev -and $prev -ne $now) {
        if ($online) {
            Add-Log "$label กลับมาออนไลน์แล้ว"
        } else {
            Add-Log "แจ้งเตือน: $label ขาดการเชื่อมต่อ!"
            if ($chkSound.Checked) { [System.Media.SystemSounds]::Exclamation.Play() }
        }
    }
    $script:prevState[$key] = $now
}

function Is-WorkerRunning([int]$idx) {
    $p = $script:workers[$idx]
    return ($null -ne $p -and -not $p.HasExited)
}

function Update-WorkerButton([int]$idx) {
    if ($idx -ge $script:cards.Count) { return }
    $ui = $script:cards[$idx]
    if (Is-WorkerRunning $idx) {
        $ui.BtnAi.Text = 'หยุดตรวจจับ'
        Style-FlatBtn $ui.BtnAi $script:ColRed $script:ColPureWhite $null 0
    } else {
        $ui.BtnAi.Text = 'ตรวจจับคน'
        if ($script:camData[$idx].Ip) {
            Style-FlatBtn $ui.BtnAi $script:ColGreen $script:ColGreenInk $null 0
        } else {
            Style-FlatBtn $ui.BtnAi $script:ColGrayBg $script:ColSub $script:ColBorder 1
        }
    }
}

# ---------- Dynamic Camera Cards Builder ----------
function Build-CameraCards {
    $pnlCams.SuspendLayout()
    $pnlCams.Controls.Clear()
    $script:cards = @()

    $cw = 492; $ch = 176; $gx = 16; $gy = 14
    for ($i = 0; $i -lt $script:camData.Count; $i++) {
        $col = $i % 2
        $row = [math]::Floor($i / 2)
        $x = $col * ($cw + $gx)
        $y = $row * ($ch + $gy)

        $card = New-Object System.Windows.Forms.Panel
        $card.Location = "$x,$y"; $card.Size = "$cw,$ch"; $card.BackColor = $script:ColCard
        Enable-CardBorder $card
        $pnlCams.Controls.Add($card)

        $strip = New-Object System.Windows.Forms.Panel
        $strip.Location = '1,1'; $strip.Size = "$($cw - 2),5"; $strip.BackColor = $script:ColGray

        $lblName = New-Object System.Windows.Forms.Label
        $lblName.Text = $script:camData[$i].Name; $lblName.Location = '18,16'; $lblName.Size = '315,30'; $lblName.Font = $cardTitle; $lblName.ForeColor = $script:ColText

        $pill = New-Object System.Windows.Forms.Label
        $pill.Text = "$Dot รอเช็ก"; $pill.Location = '346,16'; $pill.Size = '128,30'
        $pill.TextAlign = 'MiddleCenter'; $pill.Font = $boldFont; $pill.BackColor = $script:ColGrayBg; $pill.ForeColor = $script:ColSub

        $lblInfo = New-Object System.Windows.Forms.Label
        $lblInfo.Text = 'กำลังตรวจสอบ...'; $lblInfo.Location = '18,54'; $lblInfo.Size = '456,28'; $lblInfo.Font = $font; $lblInfo.ForeColor = $script:ColText

        $lblHint = New-Object System.Windows.Forms.Label
        $lblHint.Text = ''; $lblHint.Location = '18,86'; $lblHint.Size = '456,26'; $lblHint.Font = $subFont; $lblHint.ForeColor = $script:ColSub

        $btnLive = New-Object System.Windows.Forms.Button
        $btnLive.Text = 'ดูภาพสด'; $btnLive.Location = '18,120'; $btnLive.Size = '150,40'; $btnLive.Tag = $i; $btnLive.Font = $boldFont
        Style-FlatBtn $btnLive $script:ColBlue $script:ColBlueInk $null 0

        $btnAi = New-Object System.Windows.Forms.Button
        $btnAi.Text = 'ตรวจจับคน'; $btnAi.Location = '178,120'; $btnAi.Size = '182,40'; $btnAi.Tag = $i; $btnAi.Font = $boldFont
        Style-FlatBtn $btnAi $script:ColGreen $script:ColGreenInk $null 0

        $btnEdit = New-Object System.Windows.Forms.Button
        $btnEdit.Text = 'ตั้งค่า'; $btnEdit.Location = '370,120'; $btnEdit.Size = '104,40'; $btnEdit.Tag = $i; $btnEdit.Font = $font
        Style-FlatBtn $btnEdit $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1

        $btnLive.Add_Click({ param($s, $e) Open-CameraLive ([int]$s.Tag) })
        $btnAi.Add_Click({ param($s, $e) Toggle-AiWorker ([int]$s.Tag) })
        $btnEdit.Add_Click({ param($s, $e) Show-CameraEditDialog ([int]$s.Tag) })

        $card.Controls.AddRange(@($strip, $lblName, $pill, $lblInfo, $lblHint, $btnLive, $btnAi, $btnEdit))
        $script:cards += [pscustomobject]@{
            Card = $card; Strip = $strip; LblName = $lblName; Pill = $pill; LblInfo = $lblInfo; LblHint = $lblHint; BtnLive = $btnLive; BtnAi = $btnAi; BtnEdit = $btnEdit
        }
    }
    $pnlCams.ResumeLayout()
}

function Add-CameraSlot([string]$ip = '') {
    $num = $script:camData.Count + 1
    $newCam = [pscustomobject]@{
        Name             = "กล้อง $num"
        Ip               = $ip
        User             = 'admin'
        Pass             = ''
        Path             = 'stream1'
        ContinuousRecord = $false
    }
    [void]$script:camData.Add($newCam)
    Save-Config
    Build-CameraCards
    Add-Log "เพิ่มช่อง กล้อง $num แล้ว (รองรับเพิ่มได้ไม่จำกัด — เลื่อนลงเพื่อดู)"
}

# ---------- UI Rendering ----------
function Update-RouterUI($res) {
    $adapters = @(Get-LocalAdapters)
    $active = @($adapters | Where-Object { $_.Up -and $_.IP })
    $connTxt = if ($active.Count -gt 0) {
        ($active | ForEach-Object { "$($_.Type) $($_.IP)" }) -join '  |  '
    } else { 'ไม่ได้เชื่อมต่อเครือข่าย' }

    if ($res -and $res.Online) {
        $pnlRouterStrip.BackColor = $script:ColGreen
        $lblRouterPill.Text = "$Dot ออนไลน์"
        $lblRouterPill.BackColor = $script:ColGreenBg; $lblRouterPill.ForeColor = $script:ColGreenTxt
        $lblRouterSub.Text = "IP $($script:routerIp)  •  $(Get-SignalText $res.Ms)  •  คอม: $connTxt"
        $lblRouterSub.ForeColor = $script:ColSub
        Handle-Alert 'router' 'เราเตอร์หลัก' $true
    } else {
        $pnlRouterStrip.BackColor = $script:ColRed
        $lblRouterPill.Text = "$Dot ออฟไลน์"
        $lblRouterPill.BackColor = $script:ColRedBg; $lblRouterPill.ForeColor = $script:ColRedTxt
        $lblRouterSub.Text = "ติดต่อเราเตอร์ $($script:routerIp) ไม่ได้ — เช็กสาย LAN หรือ Wi-Fi"
        $lblRouterSub.ForeColor = $script:ColRedTxt
        Handle-Alert 'router' 'เราเตอร์หลัก' $false
    }
}

function Update-CamUI([int]$idx, $res) {
    if ($idx -ge $script:cards.Count) { return }
    $cam = $script:camData[$idx]
    $ui  = $script:cards[$idx]
    $ui.LblName.Text = if ($cam.Name) { $cam.Name } else { "กล้อง $($idx + 1)" }

    if ($cam.Ip -notmatch '^\d{1,3}(\.\d{1,3}){3}$') {
        $ui.Strip.BackColor = $script:ColGray
        $ui.Pill.Text = "$Dot รอเชื่อมต่อ"
        $ui.Pill.BackColor = $script:ColGrayBg; $ui.Pill.ForeColor = $script:ColSub
        $ui.LblInfo.Text = 'ยังไม่ได้เชื่อมกล้องในช่องนี้'
        $ui.LblInfo.ForeColor = $script:ColSub
        $ui.LblHint.Text = 'เสียบปลั๊กและต่อสาย LAN เข้าเราเตอร์ ระบบจะเจอให้อัตโนมัติ'
        $ui.LblHint.ForeColor = $script:ColSub
        $ui.BtnLive.Enabled = $false; Style-FlatBtn $ui.BtnLive $script:ColGrayBg $script:ColSub $script:ColBorder 1
        $ui.BtnAi.Enabled = $false
        Update-WorkerButton $idx
        return
    }

    $ui.BtnLive.Enabled = $true
    $ui.BtnAi.Enabled = $true
    if ($res -and $res.Online) {
        $ui.Strip.BackColor = $script:ColGreen
        $ui.Pill.Text = "$Dot ออนไลน์"
        $ui.Pill.BackColor = $script:ColGreenBg; $ui.Pill.ForeColor = $script:ColGreenTxt
        $ui.LblInfo.Text = "IP: $($cam.Ip)  •  $(Get-SignalText $res.Ms)"
        $ui.LblInfo.ForeColor = $script:ColText
        $aiNote = if (Is-WorkerRunning $idx) { 'กำลังตรวจจับคน + บันทึกอัตโนมัติ (ทำงานอยู่)' } elseif ($res.OpenPorts -contains 554) { 'พร้อมดูภาพสด และเปิดตรวจจับคน AI' } else { 'เชื่อมต่อเครือข่ายปกติ' }
        $ui.LblHint.Text = $aiNote
        $ui.LblHint.ForeColor = if (Is-WorkerRunning $idx) { $script:ColAmber } else { $script:ColGreenTxt }
        Style-FlatBtn $ui.BtnLive $script:ColBlue $script:ColBlueInk $null 0
        Handle-Alert "cam$idx" $ui.LblName.Text $true
    } else {
        $ui.Strip.BackColor = $script:ColRed
        $ui.Pill.Text = "$Dot ออฟไลน์"
        $ui.Pill.BackColor = $script:ColRedBg; $ui.Pill.ForeColor = $script:ColRedTxt
        $ui.LblInfo.Text = "IP: $($cam.Ip)  •  ไม่พบสัญญาณ"
        $ui.LblInfo.ForeColor = $script:ColRedTxt
        $ui.LblHint.Text = 'เช็กปลั๊กไฟกล้อง หรือเสียบสาย LAN ให้แน่น'
        $ui.LblHint.ForeColor = $script:ColSub
        Style-FlatBtn $ui.BtnLive $script:ColBtnBg $script:ColSub $script:ColBorder 1
        Handle-Alert "cam$idx" $ui.LblName.Text $false
    }
    Update-WorkerButton $idx
}

# ---------- Core Actions ----------
function Invoke-RefreshAll([bool]$quiet = $true) {
    if ($script:busy) { return }
    $script:busy = $true
    try {
        Detect-RouterIp
        $targets = @(@{ Key = 'router'; Ip = $script:routerIp; Ports = @(80) })
        for ($i = 0; $i -lt $script:camData.Count; $i++) {
            $targets += @{ Key = "cam$i"; Ip = $script:camData[$i].Ip; Ports = @(554) }
        }
        $results = Probe-Devices $targets 300

        Update-RouterUI $results['router']
        $onlineCams = 0
        $aiRunning = 0
        for ($i = 0; $i -lt $script:camData.Count; $i++) {
            $r = $results["cam$i"]
            if ($r -and $r.Online) { $onlineCams++ }
            if (Is-WorkerRunning $i) { $aiRunning++ }
            Update-CamUI $i $r
        }
        $rOk = ($results['router'] -and $results['router'].Online)
        $rTxt = if ($rOk) { 'เราเตอร์ปกติ' } else { 'เราเตอร์ออฟไลน์' }
        $tgTxt = if ($script:tgData.BotToken -and $script:tgData.ChatId) { 'Telegram พร้อม' } else { 'ยังไม่ตั้ง Telegram' }
        $lblHeaderSub.Text = "$rTxt • กล้องออนไลน์ $onlineCams/$($script:camData.Count) • AI $aiRunning ตัว • $tgTxt"
        Update-BackgroundBadge $rOk $onlineCams $script:camData.Count $aiRunning
        if (-not $quiet) { Add-Log "อัปเดตสถานะแล้ว: $rTxt, กล้องออนไลน์ $onlineCams จาก $($script:camData.Count) ช่อง" }
    } finally {
        $script:busy = $false
    }
}

function Invoke-AutoDiscover {
    if ($script:busy) { return }
    $script:busy = $true
    $btnAutoScan.Enabled = $false
    $btnAutoScan.Text = 'กำลังค้นหา...'
    $form.Cursor = [System.Windows.Forms.Cursors]::WaitCursor
    try {
        Detect-RouterIp
        $subs = Get-ScanSubnets
        Add-Log "กำลังค้นหากล้องในวง $($subs -join ', ') อัตโนมัติ..."
        Pump

        $candidates = New-Object System.Collections.Generic.HashSet[string]
        foreach ($prefix in $subs) {
            $pings = @{}
            foreach ($i in 1..254) {
                $p = New-Object System.Net.NetworkInformation.Ping
                $pings["$prefix.$i"] = $p.SendPingAsync("$prefix.$i", 650)
            }
            Wait-Tasks $pings.Values 2500
            foreach ($k in $pings.Keys) {
                $t = $pings[$k]
                if ($t.Status -eq 'RanToCompletion' -and $t.Result.Status -eq 'Success') { [void]$candidates.Add($k) }
            }
            try {
                arp -a 2>$null | ForEach-Object {
                    if ($_ -match '^\s*(\d+\.\d+\.\d+\.\d+)\s+[0-9a-f-]{17}\s+dynamic' -and $matches[1].StartsWith("$prefix.")) {
                        [void]$candidates.Add($matches[1])
                    }
                }
            } catch {}
        }

        $onvifIps = New-Object System.Collections.Generic.HashSet[string]
        $probeXml = @"
<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<e:Header><w:MessageID>uuid:$([guid]::NewGuid())</w:MessageID><w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04/discovery</w:To><w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>
<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>
"@
        $bytes = [Text.Encoding]::UTF8.GetBytes($probeXml)
        foreach ($lip in @(Get-LocalAdapters | Where-Object { $_.Up -and $_.IP } | ForEach-Object { $_.IP })) {
            $udp = $null
            try {
                $udp = New-Object System.Net.Sockets.UdpClient((New-Object System.Net.IPEndPoint([Net.IPAddress]::Parse($lip), 0)))
                [void]$udp.Send($bytes, $bytes.Length, '239.255.255.250', 3702)
                $sw = [Diagnostics.Stopwatch]::StartNew()
                while ($sw.ElapsedMilliseconds -lt 1300) {
                    while ($udp.Available -gt 0) {
                        $ep = New-Object System.Net.IPEndPoint([Net.IPAddress]::Any, 0)
                        [void]$udp.Receive([ref]$ep)
                        [void]$onvifIps.Add($ep.Address.ToString())
                        [void]$candidates.Add($ep.Address.ToString())
                    }
                    Pump; Start-Sleep -Milliseconds 30
                }
            } catch {}
            finally { if ($udp) { $udp.Close() } }
        }

        $myIps = @(Get-LocalAdapters | ForEach-Object { $_.IP })
        $checkList = @($candidates | Where-Object { $myIps -notcontains $_ -and $_ -ne $script:routerIp })
        $targets = @($checkList | ForEach-Object { @{ Key = $_; Ip = $_; Ports = @(554, 8899, 80, 8000, 37777, 34567) } })
        $probed = Probe-Devices $targets 650

        $foundCams = @()
        foreach ($ip in ($checkList | Sort-Object { [int]($_.Split('.')[3]) })) {
            $open = if ($probed.ContainsKey($ip)) { $probed[$ip].OpenPorts } else { @() }
            $isCam = $onvifIps.Contains($ip) -or (@($open | Where-Object { $CamHint -contains $_ }).Count -gt 0)
            if ($isCam) { $foundCams += $ip }
        }

        $added = 0
        $existingIps = @($script:camData | ForEach-Object { $_.Ip } | Where-Object { $_ })
        foreach ($ip in $foundCams) {
            if ($existingIps -contains $ip) { continue }
            $placed = $false
            for ($i = 0; $i -lt $script:camData.Count; $i++) {
                if (-not $script:camData[$i].Ip) {
                    $script:camData[$i].Ip = $ip
                    $existingIps += $ip
                    $added++
                    $placed = $true
                    Add-Log "เพิ่มกล้องใหม่อัตโนมัติ: $ip -> $($script:camData[$i].Name)"
                    break
                }
            }
            if (-not $placed) {
                Add-CameraSlot $ip
                $existingIps += $ip
                $added++
            }
        }
        if ($added -gt 0) { Save-Config }

        if ($foundCams.Count -eq 0) {
            Add-Log 'ยังไม่พบกล้องในเครือข่าย — เช็กว่าเสียบปลั๊กกล้องและต่อสาย LAN เข้าเราเตอร์แล้ว'
        } elseif ($added -gt 0) {
            Add-Log "ค้นหาเสร็จแล้ว: เจอกล้อง $($foundCams.Count) ตัว (เพิ่มเข้าให้อัตโนมัติ $added ตัว)"
        } else {
            Add-Log "ค้นหาเสร็จแล้ว: เจอกล้อง $($foundCams.Count) ตัว (เชื่อมต่อครบตามที่พบแล้ว)"
        }
    } finally {
        $script:busy = $false
        $btnAutoScan.Enabled = $true
        $btnAutoScan.Text = 'ค้นหากล้องอัตโนมัติ'
        $form.Cursor = [System.Windows.Forms.Cursors]::Default
    }
    Invoke-RefreshAll $true
}

function Watch-NewCable {
    $now = @(Get-LocalAdapters)
    foreach ($a in $now) {
        $sig = "$($a.Up)|$($a.IP)"
        $old = $script:lastNic[$a.Name]
        if ($null -ne $old -and $old -ne $sig) {
            if ($a.Up -and $a.IP) {
                if ($a.Type -eq 'LAN' -and $a.IP.StartsWith('169.254.')) {
                    Add-Log 'ตรวจพบสาย LAN ต่อตรงกับกล้อง — กด "ที่เก็บไฟล์ / VPN" เพื่อตั้ง IP สาย LAN อัตโนมัติ'
                } else {
                    Add-Log "ตรวจพบการเชื่อมต่อใหม่ ($($a.Type): $($a.IP)) — กำลังค้นหากล้องอัตโนมัติ..."
                    $script:lastNic[$a.Name] = $sig
                    Invoke-AutoDiscover
                    return
                }
            }
        }
        $script:lastNic[$a.Name] = $sig
    }
}

# ---------- Live View & AI Person Detection Workers ----------
function Open-CameraLive([int]$idx) {
    $cam = $script:camData[$idx]
    if (-not $cam.Ip) { return }
    Save-Config

    $u = if ($cam.User) { [Uri]::EscapeDataString($cam.User.Trim()) } else { '' }
    $p = if ($cam.Pass) { [Uri]::EscapeDataString($cam.Pass) } else { '' }
    $auth = if ($u) { if ($p) { "${u}:${p}@" } else { "${u}@" } } else { '' }
    $path = if ($cam.Path) { $cam.Path.Trim().TrimStart('/') } else { 'stream1' }
    $rtspUrl = "rtsp://${auth}$($cam.Ip):554/${path}"

    $vlc = @(
        "$env:ProgramFiles\VideoLAN\VLC\vlc.exe",
        "${env:ProgramFiles(x86)}\VideoLAN\VLC\vlc.exe",
        "$env:LOCALAPPDATA\Programs\VLC\vlc.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1

    if ($vlc) {
        Add-Log "เปิดภาพสด $($cam.Name) ด้วย VLC (โหมด TCP เสถียรสูง)..."
        Start-Process $vlc -ArgumentList "--rtsp-tcp", "--network-caching=300", "`"$rtspUrl`""
        return
    }

    $ans = [System.Windows.Forms.MessageBox]::Show(
        "เครื่องนี้ยังไม่ได้ติดตั้งโปรแกรม VLC Media Player`n`nกด Yes = ติดตั้ง VLC ฟรีอัตโนมัติ (แนะนำ เสถียรสุดสำหรับภาพสด)`nกด No = เปิดภาพสดด้วยตัวเล่นสำรองในโปรแกรมไปก่อน",
        "ดูภาพสดด้วย VLC — $($cam.Name)",
        'YesNoCancel',
        'Question'
    )
    if ($ans -eq 'Yes') {
        $wg = Get-Command winget -ErrorAction SilentlyContinue
        if ($wg) {
            Add-Log 'กำลังติดตั้งโปรแกรม VLC Media Player อัตโนมัติ...'
            Start-Process cmd.exe -ArgumentList '/k winget install --id VideoLAN.VLC -e --accept-source-agreements --accept-package-agreements'
        } else {
            Start-Process 'https://www.videolan.org/vlc/'
        }
        return
    }
    if ($ans -eq 'No' -and (Test-Path $VenvPython) -and (Test-Path $WorkerPy)) {
        Add-Log "เปิดภาพสด $($cam.Name) ด้วยตัวเล่นสำรอง (กด Q เพื่อปิด)..."
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $VenvPython
        $psi.Arguments = "`"$WorkerPy`" --config `"$ConfigPath`" --cam $idx --mode live"
        $psi.WorkingDirectory = $ScriptDir
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        [void][System.Diagnostics.Process]::Start($psi)
    }
}

function Kill-ProcTree($proc) {
    if ($null -ne $proc) {
        try {
            if (-not $proc.HasExited) {
                Start-Process taskkill.exe -ArgumentList "/PID $($proc.Id) /T /F" -WindowStyle Hidden -Wait | Out-Null
            }
        } catch {}
    }
}

function Stop-AiWorker([int]$idx) {
    Kill-ProcTree $script:workers[$idx]
    $script:workers[$idx] = $null
    Update-WorkerButton $idx
    Add-Log "หยุดตรวจจับคนของ $($script:camData[$idx].Name) แล้ว"
    Invoke-RefreshAll $true
}

function Toggle-AiWorker([int]$idx) {
    if (Is-WorkerRunning $idx) {
        Stop-AiWorker $idx
        return
    }
    $cam = $script:camData[$idx]
    if (-not $cam.Ip) { return }
    if (-not ((Test-Path $VenvPython) -and (Test-Path $WorkerPy))) {
        Add-Log 'ยังไม่พบไฟล์ AI Worker กรุณาตรวจสอบการติดตั้ง'
        return
    }
    Save-Config
    $logFile = Join-Path $LogDir "cam$($idx + 1).log"
    [System.IO.File]::WriteAllText($logFile, '', [System.Text.UTF8Encoding]::new($false))
    $script:logPos[$idx] = 0

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $VenvPython
    $psi.Arguments = "`"$WorkerPy`" --config `"$ConfigPath`" --cam $idx --mode watch --log `"$logFile`""
    $psi.WorkingDirectory = $ScriptDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $proc = [System.Diagnostics.Process]::Start($psi)
    $script:workers[$idx] = $proc
    Add-Log "เริ่มระบบตรวจจับคน + บันทึกวิดีโอ: $($cam.Name) (เก็บไฟล์ที่ $(Get-ActiveRecordDir))"
    Update-WorkerButton $idx
    Invoke-RefreshAll $true
}

function Start-MobileServer {
    if ($null -ne $script:mobileProc -and -not $script:mobileProc.HasExited) { return }
    if (-not ((Test-Path $VenvPython) -and (Test-Path $MobilePy))) { return }
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $VenvPython
        $psi.Arguments = "`"$MobilePy`" --port 8088"
        $psi.WorkingDirectory = $ScriptDir
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $script:mobileProc = [System.Diagnostics.Process]::Start($psi)
        $lan = (Get-LocalAdapters | Where-Object { $_.Up -and $_.IP -and -not $_.IP.StartsWith('169.254.') } | Select-Object -First 1).IP
        if ($lan) { Add-Log "เปิดเว็บแอปมือถือพร้อมแล้ว: http://${lan}:8088/" }
    } catch {}
}

function Stop-AllWorkers {
    foreach ($k in @($script:workers.Keys)) {
        Kill-ProcTree $script:workers[$k]
        $script:workers[$k] = $null
    }
    Kill-ProcTree $script:mobileProc
    $script:mobileProc = $null
}

function Poll-WorkerLogs {
    for ($i = 0; $i -lt $script:camData.Count; $i++) {
        $logFile = Join-Path $LogDir "cam$($i + 1).log"
        if (Test-Path $logFile) {
            try {
                $fi = New-Object System.IO.FileInfo($logFile)
                $pos = if ($script:logPos.ContainsKey($i)) { [long]$script:logPos[$i] } else { 0 }
                if ($fi.Length -gt $pos) {
                    $fs = [System.IO.File]::Open($logFile, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
                    try {
                        [void]$fs.Seek($pos, [System.IO.SeekOrigin]::Begin)
                        $buf = New-Object byte[] ($fi.Length - $pos)
                        $read = $fs.Read($buf, 0, $buf.Length)
                        $script:logPos[$i] = $pos + $read
                        $chunk = [System.Text.Encoding]::UTF8.GetString($buf, 0, $read)
                        foreach ($line in ($chunk -split "`r?`n")) {
                            if ($line.Trim()) { $txtStatus.AppendText("$line`r`n") }
                        }
                    } finally { $fs.Close() }
                }
            } catch {}
        }
        $p = $script:workers[$i]
        if ($null -ne $p -and $p.HasExited) {
            $script:workers[$i] = $null
            Update-WorkerButton $i
        }
    }
}

# ---------- Dialogs ----------
function Show-TelegramDialog {
    $d = New-Object System.Windows.Forms.Form
    $d.Text = 'ตั้งค่าแจ้งเตือน Telegram (ส่งภาพ + คลิปวิดีโอ + วันเวลาละเอียด)'
    $d.Size = New-Object System.Drawing.Size(640, 420)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'; $d.MaximizeBox = $false; $d.MinimizeBox = $false
    $d.Font = $font; $d.BackColor = $ColWhite

    $lblGuide = New-Object System.Windows.Forms.Label
    $lblGuide.Text = "วิธีเชื่อม Telegram ใน 3 ขั้นตอน:`r`n1. เปิดแอป Telegram ค้นหา @BotFather -> พิมพ์ /newbot -> ตั้งชื่อบอท -> คัดลอกรหัส ""HTTP API Token"" (เช่น 123456:AAF...) มาวางในช่องด้านล่างนี้`r`n2. กดเข้าแชตบอทที่สร้างแล้วกด Start หรือพิมพ์ทัก 1 ครั้ง`r`n3. กดปุ่ม ""ดึง Chat ID อัตโนมัติ"" แล้วกด ""ทดสอบส่งรูป+คลิป"""
    $lblGuide.Location = '20,12'; $lblGuide.Size = '600,114'; $lblGuide.ForeColor = $ColSub; $lblGuide.Font = $subFont

    $lTok = New-Object System.Windows.Forms.Label; $lTok.Text = 'HTTP API Token:'; $lTok.Location = '20,136'; $lTok.Size = '135,28'
    $tTok = New-Object System.Windows.Forms.TextBox; $tTok.Text = [string]$script:tgData.BotToken; $tTok.Location = '160,132'; $tTok.Size = '445,30'

    $lCid = New-Object System.Windows.Forms.Label; $lCid.Text = 'Chat ID:'; $lCid.Location = '20,180'; $lCid.Size = '135,28'
    $tCid = New-Object System.Windows.Forms.TextBox; $tCid.Text = [string]$script:tgData.ChatId; $tCid.Location = '160,176'; $tCid.Size = '225,30'

    $bAutoId = New-Object System.Windows.Forms.Button
    $bAutoId.Text = 'ดึง Chat ID อัตโนมัติ'; $bAutoId.Location = '395,174'; $bAutoId.Size = '210,34'
    $bAutoId.BackColor = $ColTeal; $bAutoId.ForeColor = $ColWhite; $bAutoId.FlatStyle = 'Flat'; $bAutoId.Font = $boldFont

    $lCool = New-Object System.Windows.Forms.Label; $lCool.Text = 'หน่วงเวลาส่งซ้ำ (วินาที):'; $lCool.Location = '20,226'; $lCool.Size = '185,28'
    $coolInit = if ($script:tgData.CooldownSec) { [string]$script:tgData.CooldownSec } else { '30' }
    $tCool = New-Object System.Windows.Forms.TextBox; $tCool.Text = $coolInit; $tCool.Location = '210,222'; $tCool.Size = '90,30'

    $lblTgMsg = New-Object System.Windows.Forms.Label; $lblTgMsg.Text = ''; $lblTgMsg.Location = '20,268'; $lblTgMsg.Size = '585,36'; $lblTgMsg.ForeColor = $ColBlue; $lblTgMsg.Font = $subFont

    $bTest = New-Object System.Windows.Forms.Button
    $bTest.Text = 'ทดสอบข้อความ'; $bTest.Location = '20,318'; $bTest.Size = '155,40'; $bTest.FlatStyle = 'Flat'
    $bTest.BackColor = $ColGreen; $bTest.ForeColor = $ColWhite; $bTest.Font = $boldFont

    $bTestMedia = New-Object System.Windows.Forms.Button
    $bTestMedia.Text = 'ทดสอบส่งรูป+คลิป'; $bTestMedia.Location = '183,318'; $bTestMedia.Size = '195,40'; $bTestMedia.FlatStyle = 'Flat'
    $bTestMedia.BackColor = $ColTeal; $bTestMedia.ForeColor = $ColWhite; $bTestMedia.Font = $boldFont

    $bOk = New-Object System.Windows.Forms.Button
    $bOk.Text = 'บันทึก'; $bOk.Location = '395,318'; $bOk.Size = '100,40'
    $bOk.BackColor = $ColBlue; $bOk.ForeColor = $ColWhite; $bOk.FlatStyle = 'Flat'; $bOk.Font = $boldFont
    $bOk.DialogResult = 'OK'

    $bCancel = New-Object System.Windows.Forms.Button
    $bCancel.Text = 'ยกเลิก'; $bCancel.Location = '505,318'; $bCancel.Size = '100,40'; $bCancel.FlatStyle = 'Flat'
    $bCancel.DialogResult = 'Cancel'

    $bAutoId.Add_Click({
        $tok = $tTok.Text.Trim()
        if (-not $tok) { $lblTgMsg.Text = 'กรุณาวาง Bot Token ก่อนกดดึง Chat ID ค่ะ'; $lblTgMsg.ForeColor = $ColRed; return }
        $lblTgMsg.Text = 'กำลังดึง Chat ID จาก Telegram...'; $lblTgMsg.ForeColor = $ColBlue; Pump
        try {
            $resp = Invoke-RestMethod -Uri "https://api.telegram.org/bot$tok/getUpdates" -Method Get -TimeoutSec 10
            if ($resp.ok -and $resp.result.Count -gt 0) {
                $last = $resp.result[$resp.result.Count - 1]
                $chatObj = if ($last.message) { $last.message.chat } elseif ($last.my_chat_member) { $last.my_chat_member.chat } else { $null }
                if ($chatObj) {
                    $tCid.Text = [string]$chatObj.id
                    $who = (@($chatObj.first_name, $chatObj.last_name) | Where-Object { $_ }) -join ' '
                    $lblTgMsg.Text = "พบแชตของคุณแล้ว: $who (Chat ID: $($chatObj.id))"
                    $lblTgMsg.ForeColor = $ColGreen
                } else {
                    $lblTgMsg.Text = 'ยังไม่พบข้อความ — กรุณาเปิดแชตบอทใน Telegram แล้วกด Start ก่อนกดใหม่ค่ะ'
                    $lblTgMsg.ForeColor = $ColRed
                }
            } else {
                $lblTgMsg.Text = 'ยังไม่พบข้อความในบอท — กด Start หรือพิมพ์ทักบอทในแอป Telegram ก่อน 1 ครั้งค่ะ'
                $lblTgMsg.ForeColor = $ColRed
            }
        } catch {
            $lblTgMsg.Text = "เชื่อมต่อไม่ได้ ตรวจสอบ Bot Token หรืออินเทอร์เน็ต: $($_.Exception.Message)"
            $lblTgMsg.ForeColor = $ColRed
        }
    })

    $bTest.Add_Click({
        $tok = $tTok.Text.Trim(); $cid = $tCid.Text.Trim()
        if (-not $tok -or -not $cid) { $lblTgMsg.Text = 'กรุณาใส่ Bot Token และ Chat ID ก่อนทดสอบค่ะ'; $lblTgMsg.ForeColor = $ColRed; return }
        $lblTgMsg.Text = 'กำลังส่งข้อความทดสอบเข้า Telegram...'; $lblTgMsg.ForeColor = $ColBlue; Pump
        try {
            $nowTxt = (Get-Date).ToString('dd/MM/yyyy HH:mm:ss')
            $body = @{ chat_id = $cid; text = "ทดสอบเชื่อมต่อสำเร็จ! ระบบ CCTV & Router Monitor พร้อมส่งภาพและคลิปแจ้งเตือนแล้ว (เวลา $nowTxt)" }
            $resp = Invoke-RestMethod -Uri "https://api.telegram.org/bot$tok/sendMessage" -Method Post -Body $body -TimeoutSec 10
            if ($resp.ok) { $lblTgMsg.Text = 'ส่งข้อความทดสอบสำเร็จ! เช็ก Telegram ได้เลยค่ะ'; $lblTgMsg.ForeColor = $ColGreen }
        } catch {
            $lblTgMsg.Text = "ส่งไม่สำเร็จ: $($_.Exception.Message)"; $lblTgMsg.ForeColor = $ColRed
        }
    })

    $bTestMedia.Add_Click({
        $tok = $tTok.Text.Trim(); $cid = $tCid.Text.Trim()
        if (-not $tok -or -not $cid) { $lblTgMsg.Text = 'กรุณาใส่ Bot Token และ Chat ID ก่อนทดสอบค่ะ'; $lblTgMsg.ForeColor = $ColRed; return }
        $script:tgData.BotToken = $tok; $script:tgData.ChatId = $cid; Save-Config
        $lblTgMsg.Text = 'กำลังถ่ายภาพและอัดคลิป 5 วินาทีจากกล้อง 1 ส่งเข้า Telegram (รอ ~10 วิ)...'; $lblTgMsg.ForeColor = $ColBlue; Pump
        $bTestMedia.Enabled = $false
        try {
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = $VenvPython
            $psi.Arguments = "`"$WorkerPy`" --config `"$ConfigPath`" --cam 0 --mode test-alert"
            $psi.WorkingDirectory = $ScriptDir
            $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
            $proc = [System.Diagnostics.Process]::Start($psi)
            while (-not $proc.HasExited) { Pump; Start-Sleep -Milliseconds 100 }
            if ($proc.ExitCode -eq 0) {
                $lblTgMsg.Text = 'ส่งรูปภาพจริงและคลิปวิดีโอ 5 วินาทีเข้า Telegram เรียบร้อยแล้ว! เช็กมือถือได้เลยค่ะ'
                $lblTgMsg.ForeColor = $ColGreen
            } else {
                $lblTgMsg.Text = 'ส่งรูป/คลิปไม่สำเร็จ เช็กว่ากล้อง 1 ออนไลน์และรหัสกล้องถูกต้องค่ะ'
                $lblTgMsg.ForeColor = $ColRed
            }
        } finally { $bTestMedia.Enabled = $true }
    })

    $d.Controls.AddRange(@($lblGuide, $lTok, $tTok, $lCid, $tCid, $bAutoId, $lCool, $tCool, $lblTgMsg, $bTest, $bTestMedia, $bOk, $bCancel))
    if ($d.ShowDialog($form) -eq 'OK') {
        $coolVal = 30
        [void][int]::TryParse($tCool.Text.Trim(), [ref]$coolVal)
        $script:tgData = [pscustomobject]@{
            BotToken    = $tTok.Text.Trim()
            ChatId      = $tCid.Text.Trim()
            CooldownSec = [math]::Max(10, $coolVal)
        }
        Save-Config
        Add-Log 'บันทึกการตั้งค่า Telegram เรียบร้อยแล้ว'
        Invoke-RefreshAll $true
    }
}

function Show-CameraEditDialog([int]$idx) {
    $cam = $script:camData[$idx]
    $d = New-Object System.Windows.Forms.Form
    $d.Text = "ตั้งค่า — $($cam.Name)"
    $d.Size = New-Object System.Drawing.Size(480, 445)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'; $d.MaximizeBox = $false; $d.MinimizeBox = $false
    $d.Font = $font; $d.BackColor = $ColWhite

    $script:dlgY = 20
    function Add-Field($label, $val, [bool]$isPass = $false) {
        $l = New-Object System.Windows.Forms.Label; $l.Text = $label; $l.Location = "20,$($script:dlgY)"; $l.Size = '140,28'
        $t = New-Object System.Windows.Forms.TextBox; $t.Text = [string]$val; $t.Location = "165,$($script:dlgY - 2)"; $t.Size = '280,30'
        if ($isPass) { $t.UseSystemPasswordChar = $true }
        $d.Controls.AddRange(@($l, $t))
        $script:dlgY += 42
        $t
    }
    $fName = Add-Field 'ชื่อกล้อง:' $cam.Name
    $fIp   = Add-Field 'เลข IP กล้อง:' $cam.Ip
    $fUser = Add-Field 'ชื่อผู้ใช้กล้อง:' $cam.User
    $fPass = Add-Field 'รหัสผ่านกล้อง:' $cam.Pass $true
    $fPath = Add-Field 'เส้นทางภาพ:' $cam.Path

    $chkCont = New-Object System.Windows.Forms.CheckBox
    $chkCont.Text = 'บันทึกวิดีโอต่อเนื่องลงเครื่องตลอดเวลา (แบ่งไฟล์ทุก 10 นาที)'
    $chkCont.Location = '20,235'; $chkCont.Size = '430,28'; $chkCont.Font = $subFont
    $chkCont.Checked = [bool]$cam.ContinuousRecord

    $btnWeb = New-Object System.Windows.Forms.Button
    $btnWeb.Text = 'เปิดหน้าเว็บกล้อง'; $btnWeb.Location = '20,278'; $btnWeb.Size = '205,36'; $btnWeb.FlatStyle = 'Flat'
    $btnWeb.Add_Click({ if ($fIp.Text.Trim()) { Start-Process "http://$($fIp.Text.Trim())/" } })

    $btnRem = New-Object System.Windows.Forms.Button
    $btnRem.Text = 'ล้าง IP ช่องนี้'; $btnRem.Location = '240,278'; $btnRem.Size = '205,36'; $btnRem.FlatStyle = 'Flat'; $btnRem.ForeColor = $ColRed
    $btnRem.Add_Click({ $fIp.Text = '' })

    $btnDelSlot = New-Object System.Windows.Forms.Button
    $btnDelSlot.Text = 'ลบช่องกล้องนี้'; $btnDelSlot.Location = '20,336'; $btnDelSlot.Size = '145,38'; $btnDelSlot.FlatStyle = 'Flat'; $btnDelSlot.ForeColor = $ColRed
    $btnDelSlot.Enabled = ($script:camData.Count -gt 4)
    $btnDelSlot.Add_Click({
        if (Is-WorkerRunning $idx) { Stop-AiWorker $idx }
        $script:camData.RemoveAt($idx)
        Save-Config
        Build-CameraCards
        Add-Log "ลบช่องกล้องที่ $($idx + 1) แล้ว"
        $d.DialogResult = 'Cancel'
        $d.Close()
        Invoke-RefreshAll $true
    })

    $btnOk = New-Object System.Windows.Forms.Button
    $btnOk.Text = 'บันทึก'; $btnOk.Location = '235,336'; $btnOk.Size = '100,38'
    $btnOk.BackColor = $ColBlue; $btnOk.ForeColor = $ColWhite; $btnOk.FlatStyle = 'Flat'; $btnOk.Font = $boldFont
    $btnOk.DialogResult = 'OK'

    $btnCancel = New-Object System.Windows.Forms.Button
    $btnCancel.Text = 'ยกเลิก'; $btnCancel.Location = '345,336'; $btnCancel.Size = '100,38'; $btnCancel.FlatStyle = 'Flat'
    $btnCancel.DialogResult = 'Cancel'

    $d.Controls.AddRange(@($chkCont, $btnWeb, $btnRem, $btnDelSlot, $btnOk, $btnCancel))
    $d.AcceptButton = $btnOk; $d.CancelButton = $btnCancel

    if ($d.ShowDialog($form) -eq 'OK') {
        $cam.Name = if ($fName.Text.Trim()) { $fName.Text.Trim() } else { "กล้อง $($idx + 1)" }
        $cam.Ip   = $fIp.Text.Trim()
        $cam.User = $fUser.Text.Trim()
        $cam.Pass = $fPass.Text
        $cam.Path = if ($fPath.Text.Trim()) { $fPath.Text.Trim().TrimStart('/') } else { 'stream1' }
        $prevCont = [bool]$cam.ContinuousRecord
        $cam.ContinuousRecord = $chkCont.Checked
        Save-Config
        Add-Log "บันทึกการตั้งค่า $($cam.Name) เรียบร้อยแล้ว"
        if ($prevCont -ne [bool]$cam.ContinuousRecord) {
            if (Is-WorkerRunning $idx) {
                Kill-ProcTree $script:workers[$idx]
                $script:workers[$idx] = $null
                Toggle-AiWorker $idx
                return
            } elseif ([bool]$cam.ContinuousRecord -and $cam.Ip -and (Test-Path $VenvPython) -and (Test-Path $WorkerPy)) {
                $logFile = Join-Path $LogDir "cam$($idx + 1).log"
                [System.IO.File]::WriteAllText($logFile, '', [System.Text.UTF8Encoding]::new($false))
                $script:logPos[$idx] = 0
                $psi = New-Object System.Diagnostics.ProcessStartInfo
                $psi.FileName = $VenvPython
                $psi.Arguments = "`"$WorkerPy`" --config `"$ConfigPath`" --cam $idx --mode record --continuous --log `"$logFile`""
                $psi.WorkingDirectory = $ScriptDir
                $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
                $script:workers[$idx] = [System.Diagnostics.Process]::Start($psi)
                Add-Log "เริ่มบันทึกตลอดเวลา (แยกโฟลเดอร์ บันทึกตลอดเวลา ระบุวันที่และช่วงเวลาทุก 10 นาที): $($cam.Name)"
            }
        }
        Invoke-RefreshAll $true
    }
}

function Show-RecordingsDialog {
    $d = New-Object System.Windows.Forms.Form
    $d.Text = 'ไฟล์ที่บันทึก และตำแหน่งจัดเก็บ (ภาพนิ่ง + วิดีโอ)'
    $d.Size = New-Object System.Drawing.Size(680, 315)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'; $d.MaximizeBox = $false; $d.MinimizeBox = $false
    $d.Font = $font; $d.BackColor = $ColWhite

    $bOpenNow = New-Object System.Windows.Forms.Button
    $bOpenNow.Text = 'เปิดโฟลเดอร์ดูภาพและคลิปที่บันทึกไว้ตอนนี้'; $bOpenNow.Location = '22,20'; $bOpenNow.Size = '620,46'; $bOpenNow.FlatStyle = 'Flat'
    $bOpenNow.BackColor = $ColBlue; $bOpenNow.ForeColor = $ColWhite; $bOpenNow.Font = $boldFont
    $bOpenNow.Add_Click({ Start-Process explorer.exe (Get-ActiveRecordDir) })

    $lRecHdr = New-Object System.Windows.Forms.Label
    $lRecHdr.Text = 'ตำแหน่งโฟลเดอร์ที่ใช้เก็บไฟล์บันทึก:'
    $lRecHdr.Location = '22,82'; $lRecHdr.Size = '400,26'; $lRecHdr.Font = $boldFont; $lRecHdr.ForeColor = $ColText

    $tRec = New-Object System.Windows.Forms.TextBox
    $tRec.Text = $script:recordDir; $tRec.Location = '22,114'; $tRec.Size = '440,30'

    $bBrowse = New-Object System.Windows.Forms.Button
    $bBrowse.Text = 'เปลี่ยนโฟลเดอร์...'; $bBrowse.Location = '470,111'; $bBrowse.Size = '172,36'; $bBrowse.FlatStyle = 'Flat'
    $bBrowse.BackColor = $ColTeal; $bBrowse.ForeColor = $ColWhite; $bBrowse.Font = $boldFont
    $bBrowse.Add_Click({
        $fbd = New-Object System.Windows.Forms.FolderBrowserDialog
        $fbd.Description = 'เลือกโฟลเดอร์สำหรับเก็บภาพนิ่งและคลิปวิดีโอกล้องวงจรปิด (เช่น ไดรฟ์ D: หรือฮาร์ดดิสก์เสริม)'
        $fbd.SelectedPath = Get-ActiveRecordDir
        if ($fbd.ShowDialog($d) -eq 'OK' -and $fbd.SelectedPath) { $tRec.Text = $fbd.SelectedPath }
    })

    $lKeep = New-Object System.Windows.Forms.Label
    $lKeep.Text = 'ลบไฟล์เก่าอัตโนมัติหลัง (วัน, ใส่ 0 = เก็บไว้ตลอด):'; $lKeep.Location = '22,162'; $lKeep.Size = '345,26'; $lKeep.Font = $subFont
    $tKeep = New-Object System.Windows.Forms.TextBox
    $tKeep.Text = [string]$script:retentionDays; $tKeep.Location = '372,158'; $tKeep.Size = '85,30'

    $bSaveRec = New-Object System.Windows.Forms.Button
    $bSaveRec.Text = 'บันทึกการตั้งค่า'; $bSaveRec.Location = '372,214'; $bSaveRec.Size = '155,40'; $bSaveRec.FlatStyle = 'Flat'
    $bSaveRec.BackColor = $ColGreen; $bSaveRec.ForeColor = $ColWhite; $bSaveRec.Font = $boldFont
    $bSaveRec.Add_Click({
        $p = $tRec.Text.Trim()
        if ($p) {
            try { if (-not (Test-Path $p)) { New-Item -ItemType Directory -Path $p -Force | Out-Null } } catch {}
            $script:recordDir = $p
        }
        $days = 0
        [void][int]::TryParse($tKeep.Text.Trim(), [ref]$days)
        $script:retentionDays = [math]::Max(0, $days)
        Save-Config
        Add-Log "บันทึกที่เก็บไฟล์เป็น: $($script:recordDir) (ลบอัตโนมัติ: $($script:retentionDays) วัน)"
        $d.Close()
    })

    $bClose = New-Object System.Windows.Forms.Button
    $bClose.Text = 'ปิด'; $bClose.Location = '537,214'; $bClose.Size = '105,40'; $bClose.FlatStyle = 'Flat'
    $bClose.Add_Click({ $d.Close() })

    $d.Controls.AddRange(@($bOpenNow, $lRecHdr, $tRec, $bBrowse, $lKeep, $tKeep, $bSaveRec, $bClose))
    [void]$d.ShowDialog($form)
}

function Show-SettingsDialog {
    $d = New-Object System.Windows.Forms.Form
    $d.Text = 'ตั้งค่า VPN เข้าบ้าน และสาย LAN'
    $d.Size = New-Object System.Drawing.Size(700, 480)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'; $d.MaximizeBox = $false; $d.MinimizeBox = $false
    $d.Font = $font; $d.BackColor = $ColWhite

    # Section 1: Router IP
    $lR = New-Object System.Windows.Forms.Label; $lR.Text = 'IP เราเตอร์หลัก:'; $lR.Location = '22,22'; $lR.Size = '130,28'
    $tR = New-Object System.Windows.Forms.TextBox; $tR.Text = $script:routerIp; $tR.Location = '158,18'; $tR.Size = '185,30'
    $bSaveR = New-Object System.Windows.Forms.Button; $bSaveR.Text = 'บันทึก IP เราเตอร์'; $bSaveR.Location = '355,16'; $bSaveR.Size = '160,34'; $bSaveR.FlatStyle = 'Flat'
    $bSaveR.Add_Click({
        if ($tR.Text.Trim() -match '^\d{1,3}(\.\d{1,3}){3}$') {
            $script:routerIp = $tR.Text.Trim(); Save-Config; Add-Log "เปลี่ยน IP เราเตอร์เป็น $($script:routerIp)"; Invoke-RefreshAll $true
        }
    })

    # Section 2: Home VPN (Tailscale)
    $lVpnHdr = New-Object System.Windows.Forms.Label
    $lVpnHdr.Text = '1. VPN เข้าบ้านจากนอกบ้าน (Tailscale — ฟรี ไม่ต้องตั้งค่าเราเตอร์ NT)'
    $lVpnHdr.Location = '22,70'; $lVpnHdr.Size = '640,28'; $lVpnHdr.Font = $boldFont; $lVpnHdr.ForeColor = $ColBlue

    $tsExe = @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    $vpnStatusTxt = if ($tsExe) {
        try {
            $tsIp = (& $tsExe ip -4 2>$null | Select-Object -First 1)
            if ($tsIp) { "สถานะ VPN: เชื่อมต่อแล้ว (IP VPN เครื่องบ้าน: $tsIp)" } else { 'สถานะ VPN: ติดตั้ง Tailscale แล้ว — กด "เปิดแชร์วง LAN บ้าน" เพื่อล็อกอิน' }
        } catch { 'สถานะ VPN: ติดตั้ง Tailscale แล้ว' }
    } else { 'สถานะ VPN: ยังไม่ได้ติดตั้ง Tailscale บนคอมเครื่องนี้' }

    $lVpnSt = New-Object System.Windows.Forms.Label
    $lVpnSt.Text = $vpnStatusTxt; $lVpnSt.Location = '22,100'; $lVpnSt.Size = '640,26'; $lVpnSt.Font = $subFont; $lVpnSt.ForeColor = if ($tsExe) { $ColGreen } else { $ColSub }

    $lVpnGuide = New-Object System.Windows.Forms.Label
    $lVpnGuide.Text = "วิธีมุดเข้าวง LAN บ้านจากมือถือ: 1) ติดตั้งแอป Tailscale บนคอมนี้และมือถือ (Play Store / App Store) ล็อกอินบัญชีเดียวกัน`r`n2) กดปุ่ม 'เปิดแชร์วง LAN บ้าน' ด้านล่าง แล้วกดอนุมัติ Subnet ในเว็บ Tailscale Admin`r`n3) เมื่ออยู่นอกบ้าน เปิดสวิตช์ Tailscale ในมือถือ จะเข้า IP กล้อง 192.168.0.x ได้เหมือนอยู่บ้าน"
    $lVpnGuide.Location = '22,128'; $lVpnGuide.Size = '645,78'; $lVpnGuide.Font = $subFont; $lVpnGuide.ForeColor = $ColSub

    $bInstallTs = New-Object System.Windows.Forms.Button
    $bInstallTs.Text = '1. ติดตั้ง Tailscale (ฟรี)'; $bInstallTs.Location = '22,214'; $bInstallTs.Size = '210,38'; $bInstallTs.FlatStyle = 'Flat'
    $bInstallTs.BackColor = $ColBlue; $bInstallTs.ForeColor = $ColWhite; $bInstallTs.Font = $boldFont
    $bInstallTs.Add_Click({
        $wg = Get-Command winget -ErrorAction SilentlyContinue
        if ($wg) {
            Add-Log 'กำลังเปิดหน้าต่างติดตั้ง Tailscale ผ่าน winget...'
            Start-Process cmd.exe -ArgumentList '/k winget install --id Tailscale.Tailscale -e --accept-source-agreements --accept-package-agreements'
        } else { Start-Process 'https://tailscale.com/download/windows' }
    })

    $bShareLan = New-Object System.Windows.Forms.Button
    $bShareLan.Text = '2. เปิดแชร์วง LAN บ้าน'; $bShareLan.Location = '242,214'; $bShareLan.Size = '210,38'; $bShareLan.FlatStyle = 'Flat'
    $bShareLan.BackColor = $ColGreen; $bShareLan.ForeColor = $ColWhite; $bShareLan.Font = $boldFont
    $bShareLan.Add_Click({
        $exe = @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $exe) { [System.Windows.Forms.MessageBox]::Show('กรุณากดปุ่ม "1. ติดตั้ง Tailscale" ให้เสร็จก่อนค่ะ', 'ยังไม่พบ Tailscale') | Out-Null; return }
        $sub = if ($script:routerIp -match '^(\d+\.\d+\.\d+)\.\d+$') { "$($matches[1]).0/24" } else { '192.168.0.0/24' }
        Add-Log "กำลังเปิดแชร์วง LAN บ้าน ($sub) ผ่าน Tailscale..."
        Start-Process cmd.exe -ArgumentList "/k `"$exe`" up --advertise-routes=$sub" -Verb RunAs
    })

    $bTsWeb = New-Object System.Windows.Forms.Button
    $bTsWeb.Text = '3. หน้าอนุมัติ VPN'; $bTsWeb.Location = '462,214'; $bTsWeb.Size = '198,38'; $bTsWeb.FlatStyle = 'Flat'
    $bTsWeb.Add_Click({ Start-Process 'https://login.tailscale.com/admin/machines' })

    # Section 3: Direct LAN
    $lLan = New-Object System.Windows.Forms.Label; $lLan.Text = '2. กรณีเสียบสาย LAN จากกล้องเข้าโน้ตบุ๊กโดยตรง (ไม่ผ่านเราเตอร์):'; $lLan.Location = '22,276'; $lLan.Size = '640,26'; $lLan.Font = $boldFont; $lLan.ForeColor = $ColText

    $bStatic = New-Object System.Windows.Forms.Button; $bStatic.Text = 'ตั้ง IP สาย LAN อัตโนมัติ (192.168.1.100)'; $bStatic.Location = '22,310'; $bStatic.Size = '312,40'; $bStatic.FlatStyle = 'Flat'
    $bStatic.Add_Click({
        $lan = Get-LocalAdapters | Where-Object { $_.Type -eq 'LAN' } | Select-Object -First 1
        if (-not $lan) { [System.Windows.Forms.MessageBox]::Show('ไม่พบช่องสาย LAN บนเครื่องนี้', 'แจ้งเตือน') | Out-Null; return }
        try {
            $p = Start-Process netsh -ArgumentList "interface ipv4 set address name=`"$($lan.Name)`" static 192.168.1.100 255.255.255.0" -Verb RunAs -Wait -PassThru -WindowStyle Hidden
            if ($p.ExitCode -eq 0) { Add-Log 'ตั้ง IP สาย LAN เป็น 192.168.1.100 สำเร็จ'; $d.Close(); Invoke-AutoDiscover }
        } catch {}
    })

    $bDhcp = New-Object System.Windows.Forms.Button; $bDhcp.Text = 'คืนค่าสาย LAN เป็นอัตโนมัติ (ปกติ)'; $bDhcp.Location = '346,310'; $bDhcp.Size = '314,40'; $bDhcp.FlatStyle = 'Flat'
    $bDhcp.Add_Click({
        $lan = Get-LocalAdapters | Where-Object { $_.Type -eq 'LAN' } | Select-Object -First 1
        if (-not $lan) { return }
        try {
            $p = Start-Process netsh -ArgumentList "interface ipv4 set address name=`"$($lan.Name)`" source=dhcp" -Verb RunAs -Wait -PassThru -WindowStyle Hidden
            if ($p.ExitCode -eq 0) { Add-Log 'คืนค่าสาย LAN เป็นอัตโนมัติเรียบร้อยแล้ว'; $d.Close(); Invoke-RefreshAll $true }
        } catch {}
    })

    $bClose = New-Object System.Windows.Forms.Button; $bClose.Text = 'ปิดหน้าต่าง'; $bClose.Location = '540,382'; $bClose.Size = '120,38'; $bClose.FlatStyle = 'Flat'
    $bClose.Add_Click({ $d.Close() })

    $d.Controls.AddRange(@($lR, $tR, $bSaveR, $lVpnHdr, $lVpnSt, $lVpnGuide, $bInstallTs, $bShareLan, $bTsWeb, $lLan, $bStatic, $bDhcp, $bClose))
    [void]$d.ShowDialog($form)
}

function Show-MobileDialog {
    Start-MobileServer
    $lan = (Get-LocalAdapters | Where-Object { $_.Up -and $_.IP -and -not $_.IP.StartsWith('169.254.') } | Select-Object -First 1).IP
    if (-not $lan) { $lan = '127.0.0.1' }
    $lanUrl = "http://${lan}:8088/"
    $apkUrl = "http://${lan}:8088/download/apk"
    $iosUrl = "http://${lan}:8088/download/ios-profile"

    $tsIp = ''
    $tsExe = @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($tsExe) { try { $tsIp = (& $tsExe ip -4 2>$null | Select-Object -First 1).Trim() } catch {} }
    $vpnUrl = if ($tsIp) { "http://${tsIp}:8088/" } else { '(ยังไม่ได้เปิด Tailscale — กดปุ่ม VPN / สาย LAN เพื่อติดตั้ง)' }

    # Generate 3 QR codes: Android APK, Android Connect/Sync, iPhone/iPad iOS 1-Tap Profile
    $qrPayload = "http://${lan}:8088/?lan=${lan}&vpn=${tsIp}&port=8088"
    $qrApkPng  = Join-Path $ScriptDir 'qr_apk.png'
    $qrConnPng = Join-Path $ScriptDir 'qr_mobile.png'
    $qrIosPng  = Join-Path $ScriptDir 'qr_ios.png'
    if (Test-Path $VenvPython) {
        try {
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = $VenvPython
            $psi.Arguments = "-c `"import qrcode; qrcode.make('$apkUrl', box_size=8, border=2).save(r'$qrApkPng'); qrcode.make('$qrPayload', box_size=8, border=2).save(r'$qrConnPng'); qrcode.make('$iosUrl', box_size=8, border=2).save(r'$qrIosPng')`""
            $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
            $qp = [System.Diagnostics.Process]::Start($psi)
            [void]$qp.WaitForExit(5000)
        } catch {}
    }

    $d = New-Object System.Windows.Forms.Form
    $d.Text = 'เปิดดูกล้องบนมือถือ — QR Code สำหรับ Android และ iPhone / iPad (iOS)'
    $d.Size = New-Object System.Drawing.Size(920, 585)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'; $d.MaximizeBox = $false; $d.MinimizeBox = $false
    $d.Font = $font; $d.BackColor = $ColWhite

    $h = New-Object System.Windows.Forms.Label
    $h.Text = 'สแกน QR เพื่อติดตั้งและเชื่อมต่อมือถือ (ต่อ Wi-Fi บ้านเดียวกัน + เปิดพอร์ต Firewall 8088 ด้านล่าง)'
    $h.Location = '20,14'; $h.Size = '870,28'; $h.Font = $cardTitle; $h.ForeColor = $ColBlue

    # QR 1 (Left): Download Android APK
    $pnlQr1 = New-Object System.Windows.Forms.Panel
    $pnlQr1.Location = '20,52'; $pnlQr1.Size = '278,310'; $pnlQr1.BackColor = $ColBtnBg; $pnlQr1.BorderStyle = 'FixedSingle'

    $lblQ1Top = New-Object System.Windows.Forms.Label
    $lblQ1Top.Text = 'Android (1): โหลดแอป .apk'
    $lblQ1Top.Location = '6,10'; $lblQ1Top.Size = '264,28'; $lblQ1Top.TextAlign = 'MiddleCenter'; $lblQ1Top.Font = $boldFont; $lblQ1Top.ForeColor = $ColBlue

    $picQr1 = New-Object System.Windows.Forms.PictureBox
    $picQr1.Location = '34,42'; $picQr1.Size = '210,210'; $picQr1.SizeMode = 'Zoom'; $picQr1.BackColor = $ColWhite
    if (Test-Path $qrApkPng) {
        try {
            $b1img = [System.IO.File]::ReadAllBytes($qrApkPng)
            $picQr1.Image = [System.Drawing.Image]::FromStream((New-Object System.IO.MemoryStream(,$b1img)))
        } catch {}
    }
    $lblQ1Sub = New-Object System.Windows.Forms.Label
    $lblQ1Sub.Text = 'ส่องกล้อง Android โหลดไฟล์ติดตั้งแอป'
    $lblQ1Sub.Location = '6,260'; $lblQ1Sub.Size = '264,38'; $lblQ1Sub.TextAlign = 'MiddleCenter'; $lblQ1Sub.Font = $subFont; $lblQ1Sub.ForeColor = $ColSub
    $pnlQr1.Controls.AddRange(@($lblQ1Top, $picQr1, $lblQ1Sub))

    # QR 2 (Middle): Android Connect & Sync
    $pnlQr2 = New-Object System.Windows.Forms.Panel
    $pnlQr2.Location = '312,52'; $pnlQr2.Size = '278,310'; $pnlQr2.BackColor = $ColBtnBg; $pnlQr2.BorderStyle = 'FixedSingle'

    $lblQ2Top = New-Object System.Windows.Forms.Label
    $lblQ2Top.Text = 'Android (2): ซิงก์เชื่อมต่อกล้อง'
    $lblQ2Top.Location = '6,10'; $lblQ2Top.Size = '264,28'; $lblQ2Top.TextAlign = 'MiddleCenter'; $lblQ2Top.Font = $boldFont; $lblQ2Top.ForeColor = $ColGreen

    $picQr2 = New-Object System.Windows.Forms.PictureBox
    $picQr2.Location = '34,42'; $picQr2.Size = '210,210'; $picQr2.SizeMode = 'Zoom'; $picQr2.BackColor = $ColWhite
    if (Test-Path $qrConnPng) {
        try {
            $b2img = [System.IO.File]::ReadAllBytes($qrConnPng)
            $picQr2.Image = [System.Drawing.Image]::FromStream((New-Object System.IO.MemoryStream(,$b2img)))
        } catch {}
    }
    $lblQ2Sub = New-Object System.Windows.Forms.Label
    $lblQ2Sub.Text = 'เปิดแอป "CCTV บ้าน" กด "QR" ส่องอันนี้'
    $lblQ2Sub.Location = '6,260'; $lblQ2Sub.Size = '264,38'; $lblQ2Sub.TextAlign = 'MiddleCenter'; $lblQ2Sub.Font = $subFont; $lblQ2Sub.ForeColor = $ColGreen
    $pnlQr2.Controls.AddRange(@($lblQ2Top, $picQr2, $lblQ2Sub))

    # QR 3 (Right): iPhone / iPad (iOS 1-Tap Profile via Safari)
    $pnlQr3 = New-Object System.Windows.Forms.Panel
    $pnlQr3.Location = '604,52'; $pnlQr3.Size = '282,310'; $pnlQr3.BackColor = $ColBtnBg; $pnlQr3.BorderStyle = 'FixedSingle'

    $lblQ3Top = New-Object System.Windows.Forms.Label
    $lblQ3Top.Text = 'iPhone / iPad (iOS): ติดตั้ง 1 แตะ'
    $lblQ3Top.Location = '6,10'; $lblQ3Top.Size = '268,28'; $lblQ3Top.TextAlign = 'MiddleCenter'; $lblQ3Top.Font = $boldFont; $lblQ3Top.ForeColor = $ColTeal

    $picQr3 = New-Object System.Windows.Forms.PictureBox
    $picQr3.Location = '36,42'; $picQr3.Size = '210,210'; $picQr3.SizeMode = 'Zoom'; $picQr3.BackColor = $ColWhite
    if (Test-Path $qrIosPng) {
        try {
            $b3img = [System.IO.File]::ReadAllBytes($qrIosPng)
            $picQr3.Image = [System.Drawing.Image]::FromStream((New-Object System.IO.MemoryStream(,$b3img)))
        } catch {}
    }
    $lblQ3Sub = New-Object System.Windows.Forms.Label
    $lblQ3Sub.Text = 'ส่องกล้อง iPhone เปิด Safari โหลดโปรไฟล์เต็มจอ'
    $lblQ3Sub.Location = '6,260'; $lblQ3Sub.Size = '268,38'; $lblQ3Sub.TextAlign = 'MiddleCenter'; $lblQ3Sub.Font = $subFont; $lblQ3Sub.ForeColor = $ColTeal
    $pnlQr3.Controls.AddRange(@($lblQ3Top, $picQr3, $lblQ3Sub))

    # Bottom: Links & Firewall button
    $l1 = New-Object System.Windows.Forms.Label; $l1.Text = 'ในบ้าน (Wi-Fi):'; $l1.Location = '20,380'; $l1.Size = '120,26'; $l1.Font = $boldFont
    $t1 = New-Object System.Windows.Forms.TextBox; $t1.Text = $lanUrl; $t1.ReadOnly = $true; $t1.Location = '145,377'; $t1.Size = '535,30'
    $b1 = New-Object System.Windows.Forms.Button; $b1.Text = 'คัดลอก'; $b1.Location = '690,374'; $b1.Size = '92,34'; $b1.FlatStyle = 'Flat'
    $b1.Add_Click({ [System.Windows.Forms.Clipboard]::SetText($lanUrl); Add-Log "คัดลอกลิงก์มือถือแล้ว: $lanUrl" })
    $b1o = New-Object System.Windows.Forms.Button; $b1o.Text = 'เปิดดู'; $b1o.Location = '790,374'; $b1o.Size = '96,34'; $b1o.FlatStyle = 'Flat'; $b1o.BackColor = $ColBlue; $b1o.ForeColor = $ColWhite
    $b1o.Add_Click({ Start-Process $lanUrl })

    $l2 = New-Object System.Windows.Forms.Label; $l2.Text = 'นอกบ้าน (VPN):'; $l2.Location = '20,422'; $l2.Size = '120,26'; $l2.Font = $boldFont
    $t2 = New-Object System.Windows.Forms.TextBox; $t2.Text = $vpnUrl; $t2.ReadOnly = $true; $t2.Location = '145,419'; $t2.Size = '635,30'
    $b2 = New-Object System.Windows.Forms.Button; $b2.Text = 'คัดลอก'; $b2.Location = '790,416'; $b2.Size = '96,34'; $b2.FlatStyle = 'Flat'
    $b2.Enabled = [bool]$tsIp
    $b2.Add_Click({ if ($tsIp) { [System.Windows.Forms.Clipboard]::SetText($vpnUrl); Add-Log "คัดลอกลิงก์ VPN แล้ว: $vpnUrl" } })

    $bFw = New-Object System.Windows.Forms.Button
    $bFw.Text = 'เปิดพอร์ต Firewall (8088) ให้มือถือสแกนโหลดและเชื่อมต่อได้'; $bFw.Location = '20,474'; $bFw.Size = '500,44'; $bFw.FlatStyle = 'Flat'
    $bFw.BackColor = $ColTeal; $bFw.ForeColor = $ColWhite; $bFw.Font = $boldFont
    $bFw.Add_Click({
        try {
            $p = Start-Process netsh -ArgumentList 'advfirewall firewall add rule name="CCTV Mobile App 8088" dir=in action=allow protocol=TCP localport=8088' -Verb RunAs -Wait -PassThru -WindowStyle Hidden
            if ($p.ExitCode -eq 0) {
                Add-Log 'เปิดพอร์ต Firewall 8088 เรียบร้อยแล้ว — มือถือสแกน QR โหลดและเชื่อมต่อได้เลย'
                [System.Windows.Forms.MessageBox]::Show('เปิดพอร์ต 8088 สำเร็จ! ตอนนี้สแกน QR สำหรับ Android หรือ iPhone ได้เลยค่ะ', 'สำเร็จ', 'OK', 'Information') | Out-Null
            }
        } catch {}
    })

    $bClose = New-Object System.Windows.Forms.Button; $bClose.Text = 'ปิดหน้าต่าง'; $bClose.Location = '766,474'; $bClose.Size = '120,44'; $bClose.FlatStyle = 'Flat'
    $bClose.Add_Click({ $d.Close() })

    $d.Controls.AddRange(@($h, $pnlQr1, $pnlQr2, $pnlQr3, $l1, $t1, $b1, $b1o, $l2, $t2, $b2, $bFw, $bClose))
    [void]$d.ShowDialog($form)
}

function Show-HelpDialog {
    $htmlManual = Join-Path $ScriptDir 'manual.html'
    if (Test-Path $htmlManual) {
        Add-Log 'เปิดคู่มือแบบมีภาพประกอบ (manual.html) ในเบราว์เซอร์แล้ว'
        Start-Process $htmlManual
        return
    }
    [System.Windows.Forms.MessageBox]::Show('ไม่พบไฟล์ manual.html ในโฟลเดอร์โปรแกรม', 'คู่มือใช้งาน') | Out-Null
}

# ---------- Auto-Update Engine (GitHub Releases, Zero Config Loss) ----------
function Compare-SemVer([string]$a, [string]$b) {
    $pa = ($a -replace '^[vV]', '') -split '[^0-9]+'
    $pb = ($b -replace '^[vV]', '') -split '[^0-9]+'
    $n = [Math]::Max($pa.Count, $pb.Count)
    for ($i = 0; $i -lt $n; $i++) {
        $va = if ($i -lt $pa.Count -and $pa[$i] -match '^\d+$') { [int]$pa[$i] } else { 0 }
        $vb = if ($i -lt $pb.Count -and $pb[$i] -match '^\d+$') { [int]$pb[$i] } else { 0 }
        if ($va -ne $vb) { return [Math]::Sign($va - $vb) }
    }
    return 0
}

function Parse-GitHubReleaseJson([string]$rawJson) {
    try {
        $obj = $rawJson | ConvertFrom-Json
        $tag = [string]$obj.tag_name
        $ver = ($tag -replace '^[vV]', '').Trim()
        $zipUrl = ''
        foreach ($a in @($obj.assets)) {
            if ([string]$a.name -ieq 'CCTV-Monitor-Windows.zip') {
                $zipUrl = [string]$a.browser_download_url
                break
            }
        }
        if (-not $zipUrl) { $zipUrl = $FallbackWinZipUrl }
        if ($ver) {
            return [pscustomobject]@{ Ok = $true; Version = $ver; Tag = $tag; ZipUrl = $zipUrl; Notes = [string]$obj.body }
        }
    } catch {}
    return [pscustomobject]@{ Ok = $false; Version = ''; Tag = ''; ZipUrl = ''; Notes = '' }
}

function Get-LatestReleaseAsync {
    $wc = New-Object System.Net.WebClient
    $wc.Encoding = [System.Text.Encoding]::UTF8
    $wc.Headers.Add('User-Agent', "CCTVMonitorWindows/$AppVersion")
    $wc.Headers.Add('Accept', 'application/vnd.github+json')
    $task = $wc.DownloadStringTaskAsync($UpdateApiUrl)
    return [pscustomobject]@{ Client = $wc; Task = $task }
}

function Start-SilentUpdateCheck {
    try {
        $req = Get-LatestReleaseAsync
        $tmrU = New-Object System.Windows.Forms.Timer
        $tmrU.Interval = 250
        $swU = [Diagnostics.Stopwatch]::StartNew()
        $tmrU.Add_Tick({
            if (-not $req.Task.IsCompleted -and $swU.ElapsedMilliseconds -lt 10000) { return }
            $tmrU.Stop()
            $tmrU.Dispose()
            $raw = ''
            try {
                if ($req.Task.Status -eq 'RanToCompletion') { $raw = $req.Task.Result }
            } catch {} finally {
                try { $req.Client.Dispose() } catch {}
            }
            if (-not $raw) { return }
            $rel = Parse-GitHubReleaseJson $raw
            if (-not $rel.Ok) { return }
            $script:latestRel = $rel
            if ((Compare-SemVer $rel.Version $AppVersion) -gt 0) {
                Add-Log "พบโปรแกรมเวอร์ชันใหม่ v$($rel.Version) (ปัจจุบัน v$AppVersion) — กดปุ่ม 'อัปเดตอัตโนมัติ' เพื่ออัปเดตได้เลย"
                if ($btnUpdate -and -not $btnUpdate.IsDisposed) {
                    $btnUpdate.Text = "อัปเดต v$($rel.Version)!"
                    $btnUpdate.BackColor = $ColGreen
                    $btnUpdate.ForeColor = $ColWhite
                }
                if ($script:autoUpdate -and -not $script:isExiting -and $form.Visible) {
                    Show-AutoUpdateDialog $true
                }
            }
        })
        $tmrU.Start()
    } catch {}
}

function Show-AutoUpdateDialog([bool]$autoCountdown = $false) {
    $d = New-Object System.Windows.Forms.Form
    $d.Text = "อัปเดตโปรแกรมอัตโนมัติ (เวอร์ชันปัจจุบัน v$AppVersion)"
    $d.Size = New-Object System.Drawing.Size(560, 315)
    $d.StartPosition = 'CenterParent'
    $d.FormBorderStyle = 'FixedDialog'
    $d.MaximizeBox = $false
    $d.BackColor = $ColWhite
    $d.Font = $font

    $lblT = New-Object System.Windows.Forms.Label
    $lblT.Text = "อัปเดต CCTV & Router Monitor อัตโนมัติ (ปัจจุบัน v$AppVersion)"
    $lblT.Location = '20,16'; $lblT.Size = '510,28'; $lblT.Font = $cardTitle; $lblT.ForeColor = $ColText

    $lblS = New-Object System.Windows.Forms.Label
    $lblS.Text = 'กำลังตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases...'
    $lblS.Location = '20,50'; $lblS.Size = '510,46'; $lblS.Font = $subFont; $lblS.ForeColor = $ColBlue

    $chkAuto = New-Object System.Windows.Forms.CheckBox
    $chkAuto.Text = 'อัปเดตอัตโนมัติเมื่อมีเวอร์ชันใหม่ (ค่ากล้อง, รหัสผ่าน, Telegram และคลิปเดิมอยู่ครบ)'
    $chkAuto.Location = '20,104'; $chkAuto.Size = '515,28'; $chkAuto.Font = $subFont; $chkAuto.Checked = [bool]$script:autoUpdate
    $chkAuto.Add_CheckedChanged({
        $script:autoUpdate = [bool]$chkAuto.Checked
        Save-Config
    })

    $pb = New-Object System.Windows.Forms.ProgressBar
    $pb.Location = '20,142'; $pb.Size = '510,22'; $pb.Minimum = 0; $pb.Maximum = 100; $pb.Value = 0

    $lblP = New-Object System.Windows.Forms.Label
    $lblP.Text = 'ไม่ต้องโหลดใหม่เอง — ระบบจะดาวน์โหลด อัปเดตไฟล์ และเปิดโปรแกรมใหม่ให้อัตโนมัติ'
    $lblP.Location = '20,170'; $lblP.Size = '510,36'; $lblP.Font = $subFont; $lblP.ForeColor = $ColSub

    $bNow = New-Object System.Windows.Forms.Button
    $bNow.Text = 'อัปเดตทันที'; $bNow.Location = '20,218'; $bNow.Size = '190,42'; $bNow.FlatStyle = 'Flat'
    $bNow.FlatAppearance.BorderSize = 0; $bNow.BackColor = $ColGreen; $bNow.ForeColor = $ColWhite; $bNow.Font = $boldFont
    $bNow.Enabled = $false

    $bRecheck = New-Object System.Windows.Forms.Button
    $bRecheck.Text = 'ตรวจหาใหม่'; $bRecheck.Location = '220,218'; $bRecheck.Size = '130,42'; $bRecheck.FlatStyle = 'Flat'
    $bRecheck.BackColor = $ColBtnBg; $bRecheck.ForeColor = $ColText; $bRecheck.FlatAppearance.BorderColor = $ColBorder; $bRecheck.Font = $font

    $bCancel = New-Object System.Windows.Forms.Button
    $bCancel.Text = 'ปิด / ไว้ทีหลัง'; $bCancel.Location = '380,218'; $bCancel.Size = '150,42'; $bCancel.FlatStyle = 'Flat'
    $bCancel.BackColor = $ColBtnBg; $bCancel.ForeColor = $ColText; $bCancel.FlatAppearance.BorderColor = $ColBorder; $bCancel.Font = $font

    $state = [pscustomobject]@{ Rel = $script:latestRel; Downloading = $false; Cancelled = $false; Countdown = 6; Timer = $null }

    $doInstall = {
        if ($state.Downloading) { return }
        if ($state.Timer) { try { $state.Timer.Stop(); $state.Timer.Dispose() } catch {}; $state.Timer = $null }
        $zipUrl = if ($state.Rel -and $state.Rel.ZipUrl) { $state.Rel.ZipUrl } else { $FallbackWinZipUrl }
        $targetVer = if ($state.Rel -and $state.Rel.Version) { $state.Rel.Version } else { 'ล่าสุด' }
        $state.Downloading = $true
        $bNow.Enabled = $false; $bRecheck.Enabled = $false
        $lblS.ForeColor = $ColBlue
        $lblS.Text = "กำลังดาวน์โหลดเวอร์ชัน v$targetVer จาก GitHub Releases..."
        $pb.Value = 5

        $tmpZip = Join-Path $env:TEMP 'cctv_win_auto_update.zip'
        $tmpStage = Join-Path $env:TEMP 'cctv_win_auto_update_stage'
        try {
            if (Test-Path $tmpZip) { Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue }
            if (Test-Path $tmpStage) { Remove-Item $tmpStage -Recurse -Force -ErrorAction SilentlyContinue }

            $hreq = [System.Net.HttpWebRequest]::Create($zipUrl)
            $hreq.UserAgent = "CCTVMonitorWindows/$AppVersion"
            $hreq.AllowAutoRedirect = $true
            $hreq.Timeout = 15000
            $hreq.ReadWriteTimeout = 20000
            $respTask = $hreq.GetResponseAsync()
            while (-not $respTask.IsCompleted) {
                if ($state.Cancelled -or $d.IsDisposed) { try { $hreq.Abort() } catch {}; break }
                Pump; Start-Sleep -Milliseconds 40
            }
            if ($state.Cancelled -or $d.IsDisposed) { return }
            if ($respTask.IsFaulted) { throw $respTask.Exception.InnerException }
            $resp = $respTask.Result
            $totalBytes = [long]$resp.ContentLength
            $inStream = $resp.GetResponseStream()
            $fs = [System.IO.File]::Create($tmpZip)
            try {
                $buf = New-Object byte[] 32768
                $doneBytes = 0L
                $lastUiTick = [Environment]::TickCount
                while ($true) {
                    if ($state.Cancelled -or $d.IsDisposed) { break }
                    $rt = $inStream.ReadAsync($buf, 0, $buf.Length)
                    while (-not $rt.IsCompleted) {
                        if ($state.Cancelled -or $d.IsDisposed) { break }
                        Pump; Start-Sleep -Milliseconds 20
                    }
                    if ($state.Cancelled -or $d.IsDisposed) { break }
                    if ($rt.IsFaulted) { throw $rt.Exception.InnerException }
                    $n = $rt.Result
                    if ($n -le 0) { break }
                    $fs.Write($buf, 0, $n)
                    $doneBytes += $n
                    if (([Environment]::TickCount - $lastUiTick) -ge 120) {
                        $lastUiTick = [Environment]::TickCount
                        if ($totalBytes -gt 0) {
                            $pct = [Math]::Min(90, [int](($doneBytes * 90L) / $totalBytes))
                            $pb.Value = $pct
                            $lblP.Text = ('กำลังดาวน์โหลด {0}% ({1:F2} / {2:F2} MB)' -f [int](($doneBytes * 100L) / $totalBytes), ($doneBytes / 1MB), ($totalBytes / 1MB))
                        } else {
                            $lblP.Text = ('กำลังดาวน์โหลด {0:F2} MB...' -f ($doneBytes / 1MB))
                        }
                        Pump
                    }
                }
            } finally {
                try { $fs.Dispose() } catch {}
                try { $inStream.Dispose() } catch {}
                try { $resp.Dispose() } catch {}
            }
            if ($state.Cancelled -or $d.IsDisposed) { return }
            if (-not (Test-Path $tmpZip) -or (Get-Item $tmpZip).Length -lt 100000) {
                throw 'ไฟล์ดาวน์โหลดไม่สมบูรณ์ กรุณาลองใหม่อีกครั้ง'
            }

            $pb.Value = 92
            $lblS.Text = 'กำลังแตกไฟล์และเตรียมติดตั้งทับ (เก็บ config.json และคลิปเดิมครบ 100%)...'
            $lblP.Text = 'โปรดรอสักครู่ โปรแกรมจะเปิดขึ้นมาใหม่เองโดยอัตโนมัติ'
            Pump

            [System.IO.Compression.ZipFile]::ExtractToDirectory($tmpZip, $tmpStage)
            $srcDir = Join-Path $tmpStage 'CCTV-Monitor'
            if (-not (Test-Path (Join-Path $srcDir 'CctvMonitor.ps1'))) {
                $foundPs = Get-ChildItem -Path $tmpStage -Filter 'CctvMonitor.ps1' -Recurse | Select-Object -First 1
                if ($foundPs) { $srcDir = $foundPs.DirectoryName } else { throw 'ไม่พบไฟล์โปรแกรมในชุดอัปเดต' }
            }

            $pb.Value = 100
            Add-Log "ดาวน์โหลด v$targetVer สำเร็จ — กำลังปิดโปรแกรมเดิมเพื่ออัปเดตและเปิดเวอร์ชันใหม่อัตโนมัติ..."
            Pump

            $applyPs = Join-Path $env:TEMP 'cctv_apply_update.ps1'
            $escSrc = $srcDir.Replace("'", "''")
            $escDst = $ScriptDir.Replace("'", "''")
            $escZip = $tmpZip.Replace("'", "''")
            $escStg = $tmpStage.Replace("'", "''")
            $helperCode = @"
`$ErrorActionPreference = 'SilentlyContinue'
try { Wait-Process -Id $PID -Timeout 6 } catch {}
Start-Sleep -Milliseconds 700
`$src = '$escSrc'
`$dst = '$escDst'
Get-ChildItem -Path `$src -File | ForEach-Object {
    if (`$_.Name -ieq 'config.json') { return }
    Copy-Item -Path `$_.FullName -Destination (Join-Path `$dst `$_.Name) -Force
}
Remove-Item -Path '$escZip' -Force -ErrorAction SilentlyContinue
Remove-Item -Path '$escStg' -Recurse -Force -ErrorAction SilentlyContinue
`$exe = Join-Path `$dst 'CctvMonitor.exe'
if (Test-Path `$exe) {
    Start-Process -FilePath `$exe -WorkingDirectory `$dst
} else {
    Start-Process -FilePath 'powershell.exe' -ArgumentList "-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File `"`$(Join-Path `$dst 'CctvMonitor.ps1')`"" -WorkingDirectory `$dst -WindowStyle Hidden
}
"@
            [System.IO.File]::WriteAllText($applyPs, $helperCode, [System.Text.UTF8Encoding]::new($true))

            $d.Close()
            Start-Process -FilePath 'powershell.exe' -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$applyPs`"" -WindowStyle Hidden
            Exit-Application $false
        } catch {
            $state.Downloading = $false
            if (-not $d.IsDisposed) {
                $bNow.Enabled = $true; $bRecheck.Enabled = $true
                $lblS.ForeColor = $ColRed
                $lblS.Text = "อัปเดตไม่สำเร็จ: $($_.Exception.Message)"
                $lblP.Text = 'กรุณาตรวจสอบการเชื่อมต่ออินเทอร์เน็ตแล้วลองกดอัปเดตใหม่อีกครั้ง'
                $pb.Value = 0
            }
        }
    }

    $doCheck = {
        param([bool]$allowCountdown)
        $bNow.Enabled = $false; $bRecheck.Enabled = $false
        $lblS.ForeColor = $ColBlue
        $lblS.Text = 'กำลังตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases...'
        Pump
        $req = Get-LatestReleaseAsync
        $sw = [Diagnostics.Stopwatch]::StartNew()
        while (-not $req.Task.IsCompleted -and $sw.ElapsedMilliseconds -lt 10000) {
            if ($state.Cancelled -or $d.IsDisposed) { break }
            Pump; Start-Sleep -Milliseconds 40
        }
        $raw = ''
        try { if ($req.Task.Status -eq 'RanToCompletion') { $raw = $req.Task.Result } } catch {}
        try { $req.Client.Dispose() } catch {}
        if ($state.Cancelled -or $d.IsDisposed) { return }
        $bRecheck.Enabled = $true
        $rel = Parse-GitHubReleaseJson $raw
        if (-not $rel.Ok) {
            $lblS.ForeColor = $ColRed
            $lblS.Text = 'เชื่อมต่อ GitHub ไม่ได้ในขณะนี้ — กรุณาเช็กอินเทอร์เน็ตแล้วกดตรวจหาใหม่'
            $bNow.Text = 'โหลดเวอร์ชันล่าสุด'
            $bNow.Enabled = $true
            return
        }
        $script:latestRel = $rel
        $state.Rel = $rel
        if ((Compare-SemVer $rel.Version $AppVersion) -gt 0) {
            $lblS.ForeColor = $ColGreen
            $lblS.Text = "พบเวอร์ชันใหม่ v$($rel.Version)! (ปัจจุบัน v$AppVersion)`nกด 'อัปเดตทันที' เพื่อดาวน์โหลดและเปิดเวอร์ชันใหม่อัตโนมัติ"
            $bNow.Text = "อัปเดตเป็น v$($rel.Version)"
            $bNow.BackColor = $ColGreen
            $bNow.Enabled = $true
            if ($allowCountdown -and $script:autoUpdate) {
                $state.Countdown = 6
                $lblP.Text = "โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน $($state.Countdown) วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)"
                $tmrC = New-Object System.Windows.Forms.Timer
                $tmrC.Interval = 1000
                $state.Timer = $tmrC
                $tmrC.Add_Tick({
                    if ($state.Cancelled -or $d.IsDisposed -or -not $script:autoUpdate) {
                        try { $tmrC.Stop(); $tmrC.Dispose() } catch {}
                        $state.Timer = $null
                        if (-not $d.IsDisposed) { $lblP.Text = 'ยกเลิกการนับถอยหลังแล้ว — กดปุ่มอัปเดตเมื่อพร้อมได้เลย' }
                        return
                    }
                    $state.Countdown--
                    if ($state.Countdown -le 0) {
                        try { $tmrC.Stop(); $tmrC.Dispose() } catch {}
                        $state.Timer = $null
                        & $doInstall
                    } else {
                        $lblP.Text = "โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน $($state.Countdown) วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)"
                    }
                })
                $tmrC.Start()
            }
        } else {
            $lblS.ForeColor = $ColGreen
            $lblS.Text = "โปรแกรมเป็นเวอร์ชันล่าสุดแล้ว (v$AppVersion)`nหากต้องการดาวน์โหลดติดตั้งซ้ำทับเวอร์ชันล่าสุด กดปุ่มด้านล่างได้"
            $bNow.Text = "ติดตั้งทับ v$($rel.Version)"
            $bNow.BackColor = $ColBlue
            $bNow.Enabled = $true
        }
    }

    $bNow.Add_Click({ & $doInstall })
    $bRecheck.Add_Click({ & $doCheck $false })
    $bCancel.Add_Click({
        $state.Cancelled = $true
        if ($state.Timer) { try { $state.Timer.Stop(); $state.Timer.Dispose() } catch {}; $state.Timer = $null }
        $d.Close()
    })
    $d.Add_FormClosing({
        $state.Cancelled = $true
        if ($state.Timer) { try { $state.Timer.Stop(); $state.Timer.Dispose() } catch {}; $state.Timer = $null }
    })
    $d.Add_Shown({
        if ($autoCountdown -and $state.Rel -and (Compare-SemVer $state.Rel.Version $AppVersion) -gt 0) {
            $bRecheck.Enabled = $true
            $lblS.ForeColor = $ColGreen
            $lblS.Text = "พบเวอร์ชันใหม่ v$($state.Rel.Version)! (ปัจจุบัน v$AppVersion)`nกด 'อัปเดตทันที' หรือรอสักครู่เพื่อให้ระบบอัปเดตเองอัตโนมัติ"
            $bNow.Text = "อัปเดตเป็น v$($state.Rel.Version)"
            $bNow.BackColor = $ColGreen
            $bNow.Enabled = $true
            $state.Countdown = 6
            $lblP.Text = "โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน $($state.Countdown) วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)"
            $tmrC = New-Object System.Windows.Forms.Timer
            $tmrC.Interval = 1000
            $state.Timer = $tmrC
            $tmrC.Add_Tick({
                if ($state.Cancelled -or $d.IsDisposed -or -not $script:autoUpdate) {
                    try { $tmrC.Stop(); $tmrC.Dispose() } catch {}
                    $state.Timer = $null
                    return
                }
                $state.Countdown--
                if ($state.Countdown -le 0) {
                    try { $tmrC.Stop(); $tmrC.Dispose() } catch {}
                    $state.Timer = $null
                    & $doInstall
                } else {
                    $lblP.Text = "โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน $($state.Countdown) วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)"
                }
            })
            $tmrC.Start()
        } else {
            & $doCheck $autoCountdown
        }
    })

    $d.Controls.AddRange(@($lblT, $lblS, $chkAuto, $pb, $lblP, $bNow, $bRecheck, $bCancel))
    [void]$d.ShowDialog($form)
}

# ---------- Floating Mini Background Status Pill + Tray ----------
function Update-BackgroundBadge([bool]$routerOk, [int]$onCams, [int]$totalCams, [int]$aiCnt) {
    $tip = "CCTV ทำงานอยู่: กล้อง $onCams/$totalCams | AI $aiCnt"
    if ($tip.Length -gt 62) { $tip = $tip.Substring(0, 62) }
    if ($tray) { $tray.Text = $tip }
    if ($lblMiniDot -and -not $lblMiniDot.IsDisposed) {
        $lblMiniDot.ForeColor = if ($routerOk) { [System.Drawing.Color]::FromArgb(34, 197, 94) } else { [System.Drawing.Color]::FromArgb(248, 113, 113) }
        $lblMiniTxt.Text = "CCTV ทำงานอยู่ • กล้อง $onCams/$totalCams • AI $aiCnt"
    }
}

function Hide-ToTray {
    if ($script:isExiting) { return }
    $form.Hide()
    $tray.Visible = $true
    if ($miniForm -and -not $miniForm.IsDisposed) {
        $wa = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
        $miniForm.Location = New-Object System.Drawing.Point(($wa.Right - $miniForm.Width - 14), ($wa.Bottom - $miniForm.Height - 12))
        $miniForm.TopMost = $true
        $miniForm.Show()
        $miniForm.BringToFront()
    }
    $tmrMonitor.Interval = 30000
    $tmrCable.Interval = 15000
    $tmrLogs.Interval = 4000
    [System.GC]::Collect()
    if (-not $script:trayShown) {
        $script:trayShown = $true
        $tray.ShowBalloonTip(3000, 'CCTV & Router Monitor ทำงานเบื้องหลัง', 'ดูป้ายสถานะสีเขียวมุมขวาล่างได้เลย กด "เปิด" เพื่อกลับมาหน้าต่างหลัก', [System.Windows.Forms.ToolTipIcon]::Info)
    }
}

function Restore-FromTray {
    if ($script:isExiting) { return }
    if ($miniForm -and -not $miniForm.IsDisposed) { $miniForm.Hide() }
    $tmrMonitor.Interval = 15000
    $tmrCable.Interval = 8000
    $tmrLogs.Interval = 1500
    $form.Show()
    if ($form.WindowState -eq 'Minimized') { $form.WindowState = 'Normal' }
    $form.BringToFront()
    $form.Activate()
    Poll-WorkerLogs
    Invoke-RefreshAll $true
}

function Exit-Application([bool]$fromClosing = $false) {
    if ($script:isExiting) { return }
    $script:isExiting = $true
    $script:realExit = $true
    try { $tmrMonitor.Stop(); $tmrCable.Stop(); $tmrLogs.Stop() } catch {}
    try { Stop-AllWorkers } catch {}
    try { Save-Config } catch {}
    try {
        if ($miniForm -and -not $miniForm.IsDisposed) {
            $miniForm.Hide()
            $miniForm.Close()
            $miniForm.Dispose()
        }
    } catch {}
    try {
        if ($tray) {
            $tray.Visible = $false
            $tray.Dispose()
        }
    } catch {}
    if (-not $fromClosing) {
        try {
            if ($form -and -not $form.IsDisposed) {
                $form.Hide()
                $form.Close()
                $form.Dispose()
            }
        } catch {}
    }
    try {
        if ($script:appCtx) { $script:appCtx.ExitThread() }
    } catch {}
    try { [System.Windows.Forms.Application]::Exit() } catch {}
}

# ---------- Build Clean, UX/UI Pro Max Desktop UI ----------
$cfg = Load-Config
$script:routerIp      = [string]$cfg.RouterIp
$script:recordDir     = [string]$cfg.RecordDir
$script:retentionDays = [int]$cfg.RetentionDays
$script:autoUpdate    = [bool]$cfg.AutoUpdate
$script:desktopTheme  = if ($cfg.DesktopTheme -eq 'dark') { 'dark' } else { 'light' }
Set-ThemeTokens $script:desktopTheme
$script:tgData        = $cfg.Telegram
foreach ($c in @($cfg.Cameras)) { [void]$script:camData.Add($c) }

$font       = New-Object System.Drawing.Font('Segoe UI', 10.5)
$boldFont   = New-Object System.Drawing.Font('Segoe UI', 10.5, [System.Drawing.FontStyle]::Bold)
$titleFont  = New-Object System.Drawing.Font('Segoe UI', 14.5, [System.Drawing.FontStyle]::Bold)
$cardTitle  = New-Object System.Drawing.Font('Segoe UI', 12, [System.Drawing.FontStyle]::Bold)
$subFont    = New-Object System.Drawing.Font('Segoe UI', 10)
$statusFont = New-Object System.Drawing.Font('Consolas', 11, [System.Drawing.FontStyle]::Bold)

$appIcon = $null
$icoPath = Join-Path $ScriptDir 'app.ico'
if (Test-Path $icoPath) { try { $appIcon = New-Object System.Drawing.Icon($icoPath) } catch {} }

$form = New-Object System.Windows.Forms.Form
$form.Text = "CCTV & Router Monitor v$AppVersion — ระบบดูและตรวจจับคนอัตโนมัติ (เพิ่มกล้องได้ไม่จำกัด)"
if ($appIcon) { $form.Icon = $appIcon }
$form.Size = New-Object System.Drawing.Size(1100, 790)
$form.MinimumSize = New-Object System.Drawing.Size(1060, 740)
$form.StartPosition = 'CenterScreen'
$form.BackColor = $script:ColBg
$form.Font = $font
$form.ForeColor = $script:ColText
$form.GetType().GetProperty('DoubleBuffered', [System.Reflection.BindingFlags]'Instance,NonPublic').SetValue($form, $true, $null)

# System Tray Icon & Context Menu
$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Text = 'CCTV ทำงานอยู่ (คลิกขวาหรือดับเบิลคลิกเพื่อเปิด)'
$tray.Icon = if ($appIcon) { $appIcon } else { [System.Drawing.SystemIcons]::Application }
$tray.Visible = $true

# Floating Mini Background Status Pill (มุมขวาล่าง — มองเห็นชัดตลอดว่าโปรแกรมยังรันอยู่!)
$miniForm = New-Object System.Windows.Forms.Form
$miniForm.FormBorderStyle = 'None'
$miniForm.ShowInTaskbar = $false
$miniForm.TopMost = $true
$miniForm.StartPosition = 'Manual'
$miniForm.Size = New-Object System.Drawing.Size(356, 46)
$miniForm.BackColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
$miniForm.Opacity = 0.94

$miniTip = New-Object System.Windows.Forms.ToolTip

$lblMiniDot = New-Object System.Windows.Forms.Label
$lblMiniDot.Text = $Dot; $lblMiniDot.Location = '10,8'; $lblMiniDot.Size = '24,28'
$lblMiniDot.Font = New-Object System.Drawing.Font('Segoe UI', 15, [System.Drawing.FontStyle]::Bold)
$lblMiniDot.ForeColor = [System.Drawing.Color]::FromArgb(34, 197, 94)
$lblMiniDot.Cursor = 'Hand'

$lblMiniTxt = New-Object System.Windows.Forms.Label
$lblMiniTxt.Text = 'CCTV ทำงานอยู่ • กล้อง 1/4 • AI 0'
$lblMiniTxt.Location = '34,12'; $lblMiniTxt.Size = '226,24'
$lblMiniTxt.Font = New-Object System.Drawing.Font('Segoe UI', 9.5, [System.Drawing.FontStyle]::Bold)
$lblMiniTxt.ForeColor = $ColWhite
$lblMiniTxt.Cursor = 'Hand'

$btnMiniOpen = New-Object System.Windows.Forms.Button
$btnMiniOpen.Text = 'เปิด'; $btnMiniOpen.Location = '264,8'; $btnMiniOpen.Size = '50,30'
$btnMiniOpen.BackColor = $ColBlue; $btnMiniOpen.ForeColor = $ColWhite; $btnMiniOpen.FlatStyle = 'Flat'; $btnMiniOpen.FlatAppearance.BorderSize = 0
$btnMiniOpen.Font = New-Object System.Drawing.Font('Segoe UI', 9, [System.Drawing.FontStyle]::Bold)
$btnMiniOpen.Cursor = 'Hand'
$btnMiniOpen.Add_Click({ Restore-FromTray })
$miniTip.SetToolTip($btnMiniOpen, 'เปิดหน้าต่างโปรแกรมหลักกลับมา')

$btnMiniClose = New-Object System.Windows.Forms.Button
$btnMiniClose.Text = 'X'; $btnMiniClose.Location = '318,8'; $btnMiniClose.Size = '30,30'
$btnMiniClose.BackColor = $ColRed; $btnMiniClose.ForeColor = $ColWhite; $btnMiniClose.FlatStyle = 'Flat'; $btnMiniClose.FlatAppearance.BorderSize = 0
$btnMiniClose.Font = New-Object System.Drawing.Font('Segoe UI', 10, [System.Drawing.FontStyle]::Bold)
$btnMiniClose.Cursor = 'Hand'
$btnMiniClose.Add_Click({
    $ans = [System.Windows.Forms.MessageBox]::Show(
        $miniForm,
        "ต้องการปิดโปรแกรมทั้งหมดเลยไหมคะ?`n`n• กด Yes = ปิดโปรแกรมและหยุดทำงานทั้งหมด`n• กด No = แค่ซ่อนป้ายนี้ไว้ในแถบมุมขวาล่าง (โปรแกรมยังทำงานเบื้องหลังต่อ)`n• กด Cancel = ยกเลิก",
        'ปิดโปรแกรม หรือ ซ่อนป้ายสถานะ?',
        'YesNoCancel',
        'Question'
    )
    if ($ans -eq 'Yes') { Exit-Application $false }
    elseif ($ans -eq 'No') { $miniForm.Hide() }
})
$miniTip.SetToolTip($btnMiniClose, 'ปิดโปรแกรมทั้งหมด หรือ ซ่อนป้ายสถานะนี้')

$lblMiniDot.Add_DoubleClick({ Restore-FromTray })
$lblMiniTxt.Add_DoubleClick({ Restore-FromTray })
$miniForm.Add_FormClosing({
    param($s, $e)
    if (-not $script:isExiting) {
        $e.Cancel = $true
        $miniForm.Hide()
    }
})
$miniForm.Controls.AddRange(@($lblMiniDot, $lblMiniTxt, $btnMiniOpen, $btnMiniClose))

$trayMenu = New-Object System.Windows.Forms.ContextMenuStrip
$miOpen = $trayMenu.Items.Add('เปิดหน้าต่างโปรแกรม')
$miMini = $trayMenu.Items.Add('แสดงป้ายสถานะมุมขวาล่าง')
$miRec  = $trayMenu.Items.Add('เปิดโฟลเดอร์ภาพและวิดีโอที่บันทึก')
$miScan = $trayMenu.Items.Add('ค้นหากล้องอัตโนมัติ')
$miUpdate = $trayMenu.Items.Add('ตรวจหาและอัปเดตอัตโนมัติ')
[void]$trayMenu.Items.Add('-')
$miExit = $trayMenu.Items.Add('ออกจากโปรแกรมทั้งหมด')
$miOpen.Add_Click({ Restore-FromTray })
$miMini.Add_Click({
    if ($miniForm -and -not $miniForm.IsDisposed) {
        $wa = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
        $miniForm.Location = New-Object System.Drawing.Point(($wa.Right - $miniForm.Width - 14), ($wa.Bottom - $miniForm.Height - 12))
        $miniForm.TopMost = $true
        $miniForm.Show()
        $miniForm.BringToFront()
    }
})
$miRec.Add_Click({ Start-Process explorer.exe (Get-ActiveRecordDir) })
$miScan.Add_Click({ Restore-FromTray; Invoke-AutoDiscover })
$miUpdate.Add_Click({ Restore-FromTray; Show-AutoUpdateDialog $false })
$miExit.Add_Click({ Exit-Application $false })
$tray.ContextMenuStrip = $trayMenu
$miniForm.ContextMenuStrip = $trayMenu
$tray.Add_DoubleClick({ Restore-FromTray })

# Header (UX/UI Pro Max Branded Security Bar: Forest Emerald Dark / Sky Blue Light)
$pnlHead = New-Object System.Windows.Forms.Panel
$pnlHead.Dock = 'Top'; $pnlHead.Height = 84; $pnlHead.BackColor = $script:ColHead
$form.Controls.Add($pnlHead)

$pnlHeadDiv = New-Object System.Windows.Forms.Panel
$pnlHeadDiv.Dock = 'Bottom'; $pnlHeadDiv.Height = 2; $pnlHeadDiv.BackColor = $script:ColBorder
$pnlHead.Controls.Add($pnlHeadDiv)

$lblHeaderTitle = New-Object System.Windows.Forms.Label
$lblHeaderTitle.Text = "ระบบกล้องวงจรปิดและเราเตอร์  v$AppVersion"; $lblHeaderTitle.Location = '20,12'; $lblHeaderTitle.Size = '415,32'; $lblHeaderTitle.Font = $titleFont; $lblHeaderTitle.ForeColor = $script:ColHeadInk

$lblHeaderSub = New-Object System.Windows.Forms.Label
$lblHeaderSub.Text = 'กำลังตรวจสอบเราเตอร์และค้นหากล้องให้อัตโนมัติ...'; $lblHeaderSub.Location = '20,47'; $lblHeaderSub.Size = '430,24'; $lblHeaderSub.Font = $subFont; $lblHeaderSub.ForeColor = $script:ColHeadSub

$btnAutoScan = New-Object System.Windows.Forms.Button
$btnAutoScan.Text = 'ค้นหากล้อง'; $btnAutoScan.Location = '468,20'; $btnAutoScan.Size = '118,42'; $btnAutoScan.Anchor = 'Top,Right'; $btnAutoScan.Font = $boldFont
Style-FlatBtn $btnAutoScan $script:ColHeadPriBg $script:ColHeadPriFg $null 0

$btnTelegram = New-Object System.Windows.Forms.Button
$btnTelegram.Text = 'Telegram'; $btnTelegram.Location = '594,20'; $btnTelegram.Size = '106,42'; $btnTelegram.Anchor = 'Top,Right'; $btnTelegram.Font = $boldFont
Style-FlatBtn $btnTelegram $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1

$btnRecs = New-Object System.Windows.Forms.Button
$btnRecs.Text = 'ไฟล์ที่บันทึก'; $btnRecs.Location = '708,20'; $btnRecs.Size = '112,42'; $btnRecs.Anchor = 'Top,Right'; $btnRecs.Font = $boldFont
Style-FlatBtn $btnRecs $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1

$btnTheme = New-Object System.Windows.Forms.Button
$btnTheme.Text = if ($script:desktopTheme -eq 'dark') { 'โหมดสว่าง' } else { 'โหมดมืด' }
$btnTheme.Location = '828,20'; $btnTheme.Size = '108,42'; $btnTheme.Anchor = 'Top,Right'; $btnTheme.Font = $boldFont
Style-FlatBtn $btnTheme $script:ColAmber $script:ColAmberInk $null 0

$btnTray = New-Object System.Windows.Forms.Button
$btnTray.Text = 'พับเก็บมุมจอ'; $btnTray.Location = '944,20'; $btnTray.Size = '120,42'; $btnTray.Anchor = 'Top,Right'; $btnTray.Font = $boldFont
Style-FlatBtn $btnTray $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1

$pnlHead.Controls.AddRange(@($lblHeaderTitle, $lblHeaderSub, $btnAutoScan, $btnTelegram, $btnRecs, $btnTheme, $btnTray))

# Router Card + Add Camera & Save Folder / VPN Buttons
$pnlRouter = New-Object System.Windows.Forms.Panel
$pnlRouter.Location = '20,98'; $pnlRouter.Size = '1044,78'; $pnlRouter.BackColor = $script:ColCard; $pnlRouter.Anchor = 'Top,Left,Right'
Enable-CardBorder $pnlRouter
$form.Controls.Add($pnlRouter)

$pnlRouterStrip = New-Object System.Windows.Forms.Panel
$pnlRouterStrip.Location = '1,1'; $pnlRouterStrip.Size = '6,76'; $pnlRouterStrip.BackColor = $script:ColGray

$lblRouterName = New-Object System.Windows.Forms.Label
$lblRouterName.Text = 'เราเตอร์หลัก (Router)'; $lblRouterName.Location = '20,12'; $lblRouterName.Size = '210,28'; $lblRouterName.Font = $cardTitle; $lblRouterName.ForeColor = $script:ColText

$lblRouterPill = New-Object System.Windows.Forms.Label
$lblRouterPill.Text = "$Dot กำลังเช็ก"; $lblRouterPill.Location = '235,11'; $lblRouterPill.Size = '118,28'
$lblRouterPill.TextAlign = 'MiddleCenter'; $lblRouterPill.Font = $boldFont; $lblRouterPill.BackColor = $script:ColGrayBg; $lblRouterPill.ForeColor = $script:ColSub

$lblRouterSub = New-Object System.Windows.Forms.Label
$lblRouterSub.Text = 'กำลังตรวจสอบการเชื่อมต่อกับเราเตอร์...'; $lblRouterSub.Location = '20,45'; $lblRouterSub.Size = '580,24'; $lblRouterSub.Font = $subFont; $lblRouterSub.ForeColor = $script:ColSub

$btnAddCam = New-Object System.Windows.Forms.Button
$btnAddCam.Text = '+ เพิ่มกล้อง'; $btnAddCam.Location = '616,19'; $btnAddCam.Size = '116,40'; $btnAddCam.Anchor = 'Top,Right'; $btnAddCam.Font = $boldFont
Style-FlatBtn $btnAddCam $script:ColGreen $script:ColGreenInk $null 0

$btnAdv = New-Object System.Windows.Forms.Button
$btnAdv.Text = 'VPN / สาย LAN'; $btnAdv.Location = '740,19'; $btnAdv.Size = '142,40'; $btnAdv.Anchor = 'Top,Right'; $btnAdv.Font = $boldFont
Style-FlatBtn $btnAdv $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1

$btnRouterWeb = New-Object System.Windows.Forms.Button
$btnRouterWeb.Text = 'เปิดหน้าเราเตอร์'; $btnRouterWeb.Location = '890,19'; $btnRouterWeb.Size = '138,40'; $btnRouterWeb.Anchor = 'Top,Right'; $btnRouterWeb.Font = $boldFont
Style-FlatBtn $btnRouterWeb $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1

$pnlRouter.Controls.AddRange(@($pnlRouterStrip, $lblRouterName, $lblRouterPill, $lblRouterSub, $btnAddCam, $btnAdv, $btnRouterWeb))

# Scrollable Camera Cards Container (Supports 4, 5, 8, 16+ cameras seamlessly!)
$pnlCams = New-Object System.Windows.Forms.Panel
$pnlCams.Location = '20,188'; $pnlCams.Size = '1044,380'; $pnlCams.BackColor = $script:ColBg
$pnlCams.AutoScroll = $true
$pnlCams.Anchor = 'Top,Bottom,Left,Right'
$form.Controls.Add($pnlCams)

Build-CameraCards

# Large Readable Bottom Status Section
$lblStatusHdr = New-Object System.Windows.Forms.Label
$lblStatusHdr.Text = "สถานะการทำงานล่าสุด (v$AppVersion)"
$lblStatusHdr.Location = '20,580'; $lblStatusHdr.Size = '335,28'; $lblStatusHdr.Font = $boldFont; $lblStatusHdr.ForeColor = $script:ColText
$lblStatusHdr.Anchor = 'Bottom,Left'
$form.Controls.Add($lblStatusHdr)

$btnUpdate = New-Object System.Windows.Forms.Button
$btnUpdate.Text = 'อัปเดตอัตโนมัติ'; $btnUpdate.Location = '386,574'; $btnUpdate.Size = '148,34'; $btnUpdate.Anchor = 'Bottom,Right'; $btnUpdate.Font = $boldFont
Style-FlatBtn $btnUpdate $script:ColGreen $script:ColGreenInk $null 0
$btnUpdate.Add_Click({ Show-AutoUpdateDialog $false })
$form.Controls.Add($btnUpdate)

$btnMobile = New-Object System.Windows.Forms.Button
$btnMobile.Text = 'เปิดดูบนมือถือ'; $btnMobile.Location = '542,574'; $btnMobile.Size = '148,34'; $btnMobile.Anchor = 'Bottom,Right'; $btnMobile.Font = $boldFont
Style-FlatBtn $btnMobile $script:ColAmber $script:ColAmberInk $null 0
$btnMobile.Add_Click({ Show-MobileDialog })
$form.Controls.Add($btnMobile)

$btnHelp = New-Object System.Windows.Forms.Button
$btnHelp.Text = 'คู่มือใช้งาน'; $btnHelp.Location = '698,574'; $btnHelp.Size = '128,34'; $btnHelp.Anchor = 'Bottom,Right'; $btnHelp.Font = $boldFont
Style-FlatBtn $btnHelp $script:ColBlue $script:ColBlueInk $null 0
$btnHelp.Add_Click({ Show-HelpDialog })
$form.Controls.Add($btnHelp)

$chkSound = New-Object System.Windows.Forms.CheckBox
$chkSound.Text = 'เตือนเสียงเมื่อกล้องหลุด'; $chkSound.Location = '836,577'; $chkSound.Size = '228,30'; $chkSound.Anchor = 'Bottom,Right'
$chkSound.Font = $font; $chkSound.ForeColor = $script:ColText; $chkSound.Checked = [bool]$cfg.SoundAlert
$form.Controls.Add($chkSound)

$txtStatus = New-Object System.Windows.Forms.TextBox
$txtStatus.Location = '20,614'; $txtStatus.Size = '1044,124'; $txtStatus.Anchor = 'Bottom,Left,Right'
$txtStatus.Multiline = $true; $txtStatus.ReadOnly = $true; $txtStatus.ScrollBars = 'Vertical'
$txtStatus.Font = $statusFont
$txtStatus.BackColor = $script:ColLogBg
$txtStatus.ForeColor = $script:ColLogFg
$txtStatus.BorderStyle = 'FixedSingle'
$form.Controls.Add($txtStatus)

function Apply-DesktopTheme([string]$mode) {
    Set-ThemeTokens $mode
    $form.SuspendLayout()
    try { [WinDwmTheme]::SetDarkTitleBar($form.Handle, ($script:desktopTheme -eq 'dark')) } catch {}
    $form.BackColor = $script:ColBg
    $form.ForeColor = $script:ColText
    $pnlHead.BackColor = $script:ColHead
    $pnlHeadDiv.BackColor = $script:ColBorder
    $lblHeaderTitle.ForeColor = $script:ColHeadInk
    $lblHeaderSub.ForeColor = $script:ColHeadSub
    Style-FlatBtn $btnAutoScan $script:ColHeadPriBg $script:ColHeadPriFg $null 0
    Style-FlatBtn $btnTelegram $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1
    Style-FlatBtn $btnRecs $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1
    Style-FlatBtn $btnTheme $script:ColAmber $script:ColAmberInk $null 0
    $btnTheme.Text = if ($script:desktopTheme -eq 'dark') { 'โหมดสว่าง' } else { 'โหมดมืด' }
    Style-FlatBtn $btnTray $script:ColHeadBtnBg $script:ColHeadBtnFg $script:ColBorder 1

    $pnlRouter.BackColor = $script:ColCard
    $lblRouterName.ForeColor = $script:ColText
    Style-FlatBtn $btnAddCam $script:ColGreen $script:ColGreenInk $null 0
    Style-FlatBtn $btnAdv $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1
    Style-FlatBtn $btnRouterWeb $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1

    $pnlCams.BackColor = $script:ColBg
    foreach ($ui in $script:cards) {
        if ($ui.Card) { $ui.Card.BackColor = $script:ColCard; $ui.Card.Invalidate() }
        if ($ui.LblName) { $ui.LblName.ForeColor = $script:ColText }
        if ($ui.BtnEdit) { Style-FlatBtn $ui.BtnEdit $script:ColBtnBg $script:ColBtnFg $script:ColBorder 1 }
    }
    $lblStatusHdr.ForeColor = $script:ColText
    $chkSound.ForeColor = $script:ColText
    Style-FlatBtn $btnUpdate $script:ColGreen $script:ColGreenInk $null 0
    Style-FlatBtn $btnMobile $script:ColAmber $script:ColAmberInk $null 0
    Style-FlatBtn $btnHelp $script:ColBlue $script:ColBlueInk $null 0
    $txtStatus.BackColor = $script:ColLogBg
    $txtStatus.ForeColor = $script:ColLogFg
    if ($miniForm -and -not $miniForm.IsDisposed) {
        $miniForm.BackColor = $script:ColHead
        $lblMiniTxt.ForeColor = $script:ColHeadInk
        Style-FlatBtn $btnMiniOpen $script:ColHeadPriBg $script:ColHeadPriFg $null 0
    }
    $pnlRouter.Invalidate()
    $form.ResumeLayout($true)
    Save-Config
    Invoke-RefreshAll $true
}

function Start-AutoContinuousWorkers {
    if (-not ((Test-Path $VenvPython) -and (Test-Path $WorkerPy))) { return }
    $started = 0
    for ($i = 0; $i -lt $script:camData.Count; $i++) {
        $cam = $script:camData[$i]
        if ([bool]$cam.ContinuousRecord -and $cam.Ip -and -not (Is-WorkerRunning $i)) {
            $logFile = Join-Path $LogDir "cam$($i + 1).log"
            [System.IO.File]::WriteAllText($logFile, '', [System.Text.UTF8Encoding]::new($false))
            $script:logPos[$i] = 0
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = $VenvPython
            $psi.Arguments = "`"$WorkerPy`" --config `"$ConfigPath`" --cam $i --mode record --continuous --seg-sec 600 --log `"$logFile`""
            $psi.WorkingDirectory = $ScriptDir
            $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
            $script:workers[$i] = [System.Diagnostics.Process]::Start($psi)
            $started++
        }
    }
    if ($started -gt 0) {
        Add-Log "เริ่มบันทึกต่อเนื่องตลอด 24 ชม. อัตโนมัติ (แบ่งไฟล์ทุก 10 นาที) จำนวน $started กล้อง"
    }
}

# Wire Events
$btnTheme.Add_Click({
    $next = if ($script:desktopTheme -eq 'dark') { 'light' } else { 'dark' }
    Apply-DesktopTheme $next
    Add-Log ("เปลี่ยนธีมหน้าจอเป็น: " + $(if ($next -eq 'dark') { 'โหมดกลางคืน (สีเขียวเข้มถนอมสายตา)' } else { 'โหมดสว่าง (สีฟ้าคมชัด)' }))
})
$btnAutoScan.Add_Click({ Invoke-AutoDiscover })
$btnTelegram.Add_Click({ Show-TelegramDialog })
$btnRecs.Add_Click({ Show-RecordingsDialog })
$btnTray.Add_Click({ Hide-ToTray })
$btnAddCam.Add_Click({ Add-CameraSlot ''; Invoke-RefreshAll $true })
$btnAdv.Add_Click({ Show-SettingsDialog })
$btnRouterWeb.Add_Click({ if ($script:routerIp) { Start-Process "http://$($script:routerIp)/" } })
$chkSound.Add_CheckedChanged({ Save-Config })

$form.Add_Resize({
    if (-not $script:isExiting -and $form.WindowState -eq 'Minimized') { Hide-ToTray }
})

$tmrMonitor = New-Object System.Windows.Forms.Timer; $tmrMonitor.Interval = 15000
$tmrMonitor.Add_Tick({ if (-not $script:busy) { Invoke-RefreshAll $true } })

$tmrCable = New-Object System.Windows.Forms.Timer; $tmrCable.Interval = 6000
$tmrCable.Add_Tick({ if (-not $script:busy) { Watch-NewCable } })

$tmrLogs = New-Object System.Windows.Forms.Timer; $tmrLogs.Interval = 1500
$tmrLogs.Add_Tick({ Poll-WorkerLogs })

$tmrBoot = New-Object System.Windows.Forms.Timer; $tmrBoot.Interval = 80
$tmrBoot.Add_Tick({
    $tmrBoot.Stop()
    $tmrBoot.Dispose()
    try { [WinDwmTheme]::SetDarkTitleBar($form.Handle, ($script:desktopTheme -eq 'dark')) } catch {}
    $form.TopMost = $true; $form.Activate(); $form.TopMost = $false
    foreach ($a in Get-LocalAdapters) { $script:lastNic[$a.Name] = "$($a.Up)|$($a.IP)" }
    Add-Log "เปิดระบบ CCTV & Router Monitor v$AppVersion แล้ว — ที่เก็บไฟล์: $(Get-ActiveRecordDir)"
    Start-MobileServer
    Start-AutoContinuousWorkers
    $tmrMonitor.Start()
    $tmrCable.Start()
    $tmrLogs.Start()
    Invoke-RefreshAll $true
    $hasAnyCam = @($script:camData | Where-Object { $_.Ip }).Count -gt 0
    if (-not $hasAnyCam) { Invoke-AutoDiscover }
    Start-SilentUpdateCheck
})

$form.Add_FormClosing({
    param($s, $e)
    if ($script:isExiting) { return }
    if ($e.CloseReason -in 'WindowsShutDown', 'TaskManagerClosing', 'ApplicationExitCall') {
        $script:realExit = $true
    }
    if (-not $script:realExit) {
        $running = @(0..($script:camData.Count - 1) | Where-Object { Is-WorkerRunning $_ }).Count
        $ans = [System.Windows.Forms.MessageBox]::Show(
            "ต้องการพับเก็บให้ทำงานเบื้องหลังต่อไหมคะ? (AI ทำงานอยู่ $running กล้อง + เซิร์ฟเวอร์มือถือพร้อมเชื่อม)`n`n• กด Yes = พับเก็บเบื้องหลัง (ทำงานต่อ + แสดงป้ายสีเขียวมุมขวาล่าง)`n• กด No = ปิดโปรแกรมและหยุดทำงานทั้งหมด`n• กด Cancel = ยกเลิก กลับไปหน้าต่างเดิม",
            'พับเก็บเบื้องหลัง หรือ ปิดโปรแกรมทั้งหมด?',
            'YesNoCancel',
            'Question'
        )
        if ($ans -eq 'Yes') { $e.Cancel = $true; Hide-ToTray; return }
        if ($ans -eq 'Cancel') { $e.Cancel = $true; return }
    }
    Exit-Application $true
})

$script:appCtx = New-Object System.Windows.Forms.ApplicationContext
$form.Show()
$tmrBoot.Start()
[System.Windows.Forms.Application]::Run($script:appCtx)
