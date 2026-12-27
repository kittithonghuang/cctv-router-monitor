# CCTV Scanner - หน้าต่างสแกนหากล้องวงจรปิดในวง LAN / ต่อตรงสาย LAN
# วิธีเปิด: ดับเบิลคลิก Start-CctvScanner.bat
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, Microsoft.VisualBasic
[System.Windows.Forms.Application]::EnableVisualStyles()

$CamPorts = [ordered]@{ 554 = 'RTSP'; 8899 = 'ONVIF'; 80 = 'HTTP'; 8000 = 'Hikvision'; 37777 = 'Dahua'; 34567 = 'XMEye'; 8080 = 'HTTP-alt'; 443 = 'HTTPS' }
$CamHint  = 554, 8899, 8000, 37777, 34567
$script:busy = $false
$script:lastState = @{}
$script:adapters = @()

# ---------- helpers ----------
function Pump { [System.Windows.Forms.Application]::DoEvents() }

function Wait-Tasks($tasks, [int]$timeoutMs = 3000) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while (@($tasks | Where-Object { -not $_.IsCompleted }).Count -gt 0 -and $sw.ElapsedMilliseconds -lt $timeoutMs) {
        Pump; Start-Sleep -Milliseconds 30
    }
}

function Log([string]$msg) {
    $txtLog.AppendText("[$((Get-Date).ToString('HH:mm:ss'))] $msg`r`n")
}

function Get-Adapters {
    [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object {
            $_.NetworkInterfaceType.ToString() -in 'Ethernet', 'Wireless80211', 'GigabitEthernet' -and
            $_.Description -notmatch 'Virtual|Hyper-V|Bluetooth|VPN|WSL|Loopback|Wi-Fi Direct'
        } |
        ForEach-Object {
            $ip = $_.GetIPProperties().UnicastAddresses |
                Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1
            [pscustomobject]@{
                Name = $_.Name
                Type = if ($_.NetworkInterfaceType.ToString() -eq 'Wireless80211') { 'Wi-Fi' } else { 'LAN' }
                Up   = ($_.OperationalStatus.ToString() -eq 'Up')
                IP   = if ($ip) { $ip.Address.ToString() } else { '' }
            }
        }
}

function Get-SelectedAdapter {
    if ($cmbAdapter.SelectedIndex -ge 0 -and $cmbAdapter.SelectedIndex -lt $script:adapters.Count) {
        return $script:adapters[$cmbAdapter.SelectedIndex]
    }
}

function Refresh-Adapters([string]$preferName) {
    $script:adapters = @(Get-Adapters)
    $cmbAdapter.Items.Clear()
    $sel = 0
    for ($i = 0; $i -lt $script:adapters.Count; $i++) {
        $a = $script:adapters[$i]
        $state = if ($a.Up) { 'เชื่อมต่อแล้ว' } else { 'ไม่ได้เสียบ/ไม่ได้ต่อ' }
        $ipTxt = if ($a.IP) { $a.IP } else { 'ไม่มี IP' }
        [void]$cmbAdapter.Items.Add("[$($a.Type)] $($a.Name)  -  $ipTxt  ($state)")
        if ($preferName -and $a.Name -eq $preferName) { $sel = $i }
        elseif (-not $preferName -and $a.Up -and $a.Type -eq 'LAN') { $sel = $i }
        elseif (-not $preferName -and $a.Up -and $a.IP -and -not $script:adapters[$sel].Up) { $sel = $i }
    }
    if ($cmbAdapter.Items.Count -gt 0) { $cmbAdapter.SelectedIndex = $sel }
}

function Set-SubnetFromAdapter {
    $a = Get-SelectedAdapter
    if ($a -and $a.IP) { $txtSubnet.Text = ($a.IP.Split('.')[0..2] -join '.') }
}

function Set-Busy([bool]$on) {
    $script:busy = $on
    foreach ($b in $btnScan, $btnOnvif, $btnStatic, $btnDhcp, $btnRefresh) { $b.Enabled = -not $on }
    $form.Cursor = if ($on) { [System.Windows.Forms.Cursors]::WaitCursor } else { [System.Windows.Forms.Cursors]::Default }
}

function Get-Arp([string]$prefix) {
    $map = @{}
    try {
        arp -a 2>$null | ForEach-Object {
            if ($_ -match '^\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f-]{17})\s+dynamic' -and $matches[1].StartsWith("$prefix.")) {
                $map[$matches[1]] = $matches[2]
            }
        }
    } catch {}
    $map
}

function Test-Ports([string]$ip) {
    $conns = @()
    foreach ($port in $CamPorts.Keys) {
        $c = New-Object System.Net.Sockets.TcpClient
        $conns += , @($port, $c, $c.ConnectAsync($ip, $port))
    }
    Wait-Tasks ($conns | ForEach-Object { $_[2] }) 800
    $open = @()
    foreach ($x in $conns) {
        if ($x[2].Status -eq 'RanToCompletion' -and $x[1].Connected) { $open += $x[0] }
        try { $x[1].Close() } catch {}
    }
    $open
}

function Add-OrUpdateRow($ip, $mac, $ports, $type, $note) {
    foreach ($existing in $list.Items) {
        if ($existing.Text -eq $ip) {
            if ($mac -and -not $existing.SubItems[1].Text) { $existing.SubItems[1].Text = [string]$mac }
            if ($ports -and $existing.SubItems[2].Text -notlike "*$ports*") {
                $existing.SubItems[2].Text = (@($existing.SubItems[2].Text, $ports) | Where-Object { $_ }) -join ', '
            }
            if ($type -like '*กล้อง*') {
                $existing.SubItems[3].Text = [string]$type
                $existing.BackColor = [System.Drawing.Color]::FromArgb(220, 255, 220)
                $existing.Font = $boldFont
            }
            if ($note) { $existing.SubItems[4].Text = [string]$note }
            return
        }
    }
    $it = New-Object System.Windows.Forms.ListViewItem($ip)
    [void]$it.SubItems.Add([string]$mac)
    [void]$it.SubItems.Add([string]$ports)
    [void]$it.SubItems.Add([string]$type)
    [void]$it.SubItems.Add([string]$note)
    if ($type -like '*กล้อง*') {
        $it.BackColor = [System.Drawing.Color]::FromArgb(220, 255, 220)
        $it.Font = $boldFont
    }
    [void]$list.Items.Add($it)
}

# ---------- actions ----------
function Invoke-Scan {
    if ($script:busy) { return }
    $prefix = $txtSubnet.Text.Trim().TrimEnd('.')
    if ($prefix -notmatch '^\d{1,3}\.\d{1,3}\.\d{1,3}$') { Log 'รูปแบบวง IP ไม่ถูกต้อง ตัวอย่าง: 192.168.0 หรือ 192.168.1'; return }
    Set-Busy $true
    try {
        $list.Items.Clear()
        if ($prefix.StartsWith('169.254')) {
            Log 'พอร์ต LAN ได้ IP ชั่วคราว (169.254.x.x) เพราะต่อตรงโดยไม่มีเราเตอร์ — ลองกด "ค้นหา ONVIF" หรือ "ตั้ง IP ให้ตรงกล้อง" (เช่น 192.168.1.100)'
        }
        Log "เริ่มสแกน $prefix.1 - $prefix.254 ..."
        $pings = @{}
        foreach ($i in 1..254) {
            $p = New-Object System.Net.NetworkInformation.Ping
            $pings["$prefix.$i"] = $p.SendPingAsync("$prefix.$i", 800)
        }
        Wait-Tasks $pings.Values 4000
        $alive = foreach ($k in $pings.Keys) {
            $t = $pings[$k]
            if ($t.Status -eq 'RanToCompletion' -and $t.Result.Status -eq 'Success') { $k }
        }
        $arp = Get-Arp $prefix
        $hosts = @(@($alive) + @($arp.Keys) | Where-Object { $_ } | Sort-Object { [int]($_.Split('.')[3]) } -Unique)
        Log "พบอุปกรณ์ $($hosts.Count) เครื่อง กำลังเช็กพอร์ตกล้อง..."
        $myIps = @($script:adapters | ForEach-Object { $_.IP })
        $cams = 0
        foreach ($h in $hosts) {
            $open = @(Test-Ports $h)
            $portTxt = ($open | ForEach-Object { "$_($($CamPorts[$_]))" }) -join ', '
            $isCam = @($open | Where-Object { $CamHint -contains $_ }).Count -gt 0
            $type = if ($myIps -contains $h) { 'คอมเครื่องนี้' } elseif ($h.EndsWith('.1') -and -not $isCam) { 'เราเตอร์ (น่าจะใช่)' } elseif ($isCam) { 'กล้องวงจรปิด' } else { 'อุปกรณ์อื่น' }
            $note = if ($open -contains 554) { "rtsp://${h}:554/" } elseif ($open -contains 80) { "http://${h}/" } else { '' }
            if ($isCam) { $cams++ }
            Add-OrUpdateRow $h $arp[$h] $portTxt $type $note
            Pump
        }
        Log "สแกนเสร็จแล้ว: อุปกรณ์ $($hosts.Count) เครื่อง, กล้อง $cams ตัว"
    } catch { Log "เกิดข้อผิดพลาด: $($_.Exception.Message)" }
    finally { Set-Busy $false }
}

function Invoke-OnvifDiscovery {
    if ($script:busy) { return }
    Set-Busy $true
    try {
        Log 'กำลังค้นหากล้องแบบ ONVIF (ใช้ได้แม้ต่อตรงสาย LAN หรืออยู่คนละวง IP)...'
        $probe = @"
<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<e:Header><w:MessageID>uuid:$([guid]::NewGuid())</w:MessageID><w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04/discovery</w:To><w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>
<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>
"@
        $bytes = [Text.Encoding]::UTF8.GetBytes($probe)
        $found = @{}
        $localIps = @($script:adapters | Where-Object { $_.Up -and $_.IP } | ForEach-Object { $_.IP })
        foreach ($lip in $localIps) {
            $udp = $null
            try {
                $udp = New-Object System.Net.Sockets.UdpClient((New-Object System.Net.IPEndPoint([Net.IPAddress]::Parse($lip), 0)))
                [void]$udp.Send($bytes, $bytes.Length, '239.255.255.250', 3702)
                $sw = [Diagnostics.Stopwatch]::StartNew()
                while ($sw.ElapsedMilliseconds -lt 3000) {
                    while ($udp.Available -gt 0) {
                        $ep = New-Object System.Net.IPEndPoint([Net.IPAddress]::Any, 0)
                        $xml = [Text.Encoding]::UTF8.GetString($udp.Receive([ref]$ep))
                        $found[$ep.Address.ToString()] = [regex]::Match($xml, 'XAddrs>([^<]+)<').Groups[1].Value
                    }
                    Pump; Start-Sleep -Milliseconds 50
                }
            } catch { Log "ส่งผ่าน $lip ไม่ได้: $($_.Exception.Message)" }
            finally { if ($udp) { $udp.Close() } }
        }
        if ($found.Count -eq 0) {
            Log 'ไม่พบกล้อง ONVIF — เช็กว่าเสียบสายและเปิดไฟกล้องแล้ว หรือถ้าต่อตรงกับโน้ตบุ๊ก ลองกด "ตั้ง IP ให้ตรงกล้อง" เป็น 192.168.1.100 แล้วกด "สแกน LAN"'
        } else {
            foreach ($ip in $found.Keys) {
                Add-OrUpdateRow $ip '' 'ONVIF' 'กล้องวงจรปิด (ONVIF)' $found[$ip]
                Log "เจอกล้อง ONVIF: $ip  ->  $($found[$ip])"
            }
            $a = Get-SelectedAdapter
            foreach ($ip in $found.Keys) {
                if ($a -and $a.IP -and ($ip.Split('.')[0..2] -join '.') -ne ($a.IP.Split('.')[0..2] -join '.')) {
                    Log "กล้อง $ip อยู่คนละวงกับคอม ($($a.IP)) — คลิกที่แถวกล้องแล้วกดปุ่ม 'ตั้ง IP ให้ตรงกล้อง' เพื่อให้คุยกันได้"
                }
            }
        }
    } finally { Set-Busy $false }
}

function Set-StaticIp {
    $a = Get-SelectedAdapter
    if (-not $a) { return }
    if ($a.Type -eq 'Wi-Fi') {
        $r = [System.Windows.Forms.MessageBox]::Show("คุณเลือก Wi-Fi อยู่ การตั้ง IP เองอาจทำให้เน็ตใช้ไม่ได้`nแนะนำให้เลือกช่อง LAN ที่ต่อกับกล้องแทน`n`nทำต่อหรือไม่?", 'ยืนยัน', 'YesNo', 'Warning')
        if ($r -ne 'Yes') { return }
    }
    $suggest = '192.168.1.100'
    $cam = $list.SelectedItems | Select-Object -First 1
    if ($cam) { $suggest = ($cam.Text.Split('.')[0..2] -join '.') + '.200' }
    $ip = [Microsoft.VisualBasic.Interaction]::InputBox("ใส่ IP ให้คอม (ต้องอยู่วงเดียวกับกล้อง แต่ห้ามเลขซ้ำกับกล้อง)`nกล้องส่วนใหญ่จากโรงงานใช้ 192.168.1.x (เว้น Gateway ว่างให้อัตโนมัติ)", 'ตั้ง IP ให้ตรงกล้อง', $suggest)
    if ($ip -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { return }
    Log "กำลังตั้ง IP $ip ให้ '$($a.Name)' (Windows จะถามสิทธิ์ผู้ดูแล กด Yes)..."
    try {
        $p = Start-Process netsh -ArgumentList "interface ipv4 set address name=`"$($a.Name)`" static $ip 255.255.255.0" -Verb RunAs -Wait -PassThru -WindowStyle Hidden
        if ($p.ExitCode -eq 0) { Log "ตั้ง IP $ip สำเร็จ — กำลังพร้อมสแกนวง $($ip.Split('.')[0..2] -join '.')" ; $txtSubnet.Text = ($ip.Split('.')[0..2] -join '.') }
        else { Log "ตั้ง IP ไม่สำเร็จ (รหัส $($p.ExitCode))" }
    } catch { Log 'ยกเลิกการตั้ง IP' }
    Start-Sleep -Seconds 2; Refresh-Adapters $a.Name
}

function Set-Dhcp {
    $a = Get-SelectedAdapter
    if (-not $a) { return }
    Log "กำลังคืนค่า '$($a.Name)' เป็นรับ IP อัตโนมัติ (DHCP)..."
    try {
        $p = Start-Process netsh -ArgumentList "interface ipv4 set address name=`"$($a.Name)`" source=dhcp" -Verb RunAs -Wait -PassThru -WindowStyle Hidden
        if ($p.ExitCode -eq 0) { Log 'คืนค่าเป็นอัตโนมัติแล้ว' } else { Log "คืนค่าไม่สำเร็จ (รหัส $($p.ExitCode))" }
    } catch { Log 'ยกเลิกการคืนค่า' }
    Start-Sleep -Seconds 3; Refresh-Adapters $a.Name
}

function Open-WebConfig {
    $it = $list.SelectedItems | Select-Object -First 1
    if (-not $it) { Log 'กรุณาคลิกเลือกแถวกล้องหรืออุปกรณ์ในตารางก่อนค่ะ'; return }
    $ip = $it.Text
    Log "เปิดหน้าตั้งค่าเว็บ http://$ip/ ในเบราว์เซอร์..."
    Start-Process "http://$ip/"
}

function Open-Rtsp {
    $it = $list.SelectedItems | Select-Object -First 1
    if (-not $it) { Log 'กรุณาคลิกเลือกแถวกล้องในตารางก่อนค่ะ'; return }
    $ip = $it.Text
    $url = "rtsp://${ip}:554/"
    $vlc = @("$env:ProgramFiles\VideoLAN\VLC\vlc.exe", "${env:ProgramFiles(x86)}\VideoLAN\VLC\vlc.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($vlc) {
        Log "เปิดภาพกล้อง $url ด้วย VLC (VLC จะถามชื่อผู้ใช้และรหัสผ่านของกล้อง)"
        Start-Process $vlc $url
    } else {
        [System.Windows.Forms.Clipboard]::SetText($url)
        Log "คัดลอกลิงก์ $url ไว้ในคลิปบอร์ดแล้ว (เครื่องนี้ยังไม่ได้ติดตั้ง VLC)"
    }
}

function Open-Selected {
    $it = $list.SelectedItems | Select-Object -First 1
    if (-not $it) { return }
    if ($it.SubItems[2].Text -match '554') { Open-Rtsp }
    elseif ($it.SubItems[2].Text -match '\b80\(') { Open-WebConfig }
    else { Open-WebConfig }
}

function Check-Connections {
    $now = @(Get-Adapters)
    foreach ($a in $now) {
        $sig = "$($a.Up)|$($a.IP)"
        $old = $script:lastState[$a.Name]
        if ($null -ne $old -and $old -ne $sig) {
            if ($a.Up -and $a.IP) {
                Log "เชื่อมต่อแล้ว: [$($a.Type)] $($a.Name) ได้ IP $($a.IP)"
                Refresh-Adapters $a.Name
                Set-SubnetFromAdapter
                if ($chkAuto.Checked -and -not $script:busy) {
                    if ($a.IP.StartsWith('169.254.')) { Invoke-OnvifDiscovery } else { Invoke-Scan }
                }
            } elseif (-not $a.Up) {
                Log "หลุดการเชื่อมต่อ: [$($a.Type)] $($a.Name)"
                Refresh-Adapters
            } else {
                Log "[$($a.Type)] $($a.Name) เสียบสายแล้ว กำลังรอ IP..."
            }
        }
        $script:lastState[$a.Name] = $sig
    }
}

# ---------- UI ----------
$font = New-Object System.Drawing.Font('Segoe UI', 10)
$boldFont = New-Object System.Drawing.Font($font, [System.Drawing.FontStyle]::Bold)
$form = New-Object System.Windows.Forms.Form
$form.Text = 'CCTV Scanner - สแกนหากล้องวงจรปิด'
$form.Size = New-Object System.Drawing.Size(1000, 690)
$form.StartPosition = 'CenterScreen'
$form.Font = $font
$form.MinimumSize = New-Object System.Drawing.Size(860, 520)

function New-Ctl($type, $text, $x, $y, $w, $h) {
    $c = New-Object "System.Windows.Forms.$type"
    if ($text) { $c.Text = $text }
    $c.Location = New-Object System.Drawing.Point($x, $y)
    $c.Size = New-Object System.Drawing.Size($w, $h)
    $form.Controls.Add($c); $c
}

[void](New-Ctl Label 'ช่องเชื่อมต่อ:' 12 16 100 24)
$cmbAdapter = New-Ctl ComboBox '' 115 12 620 28
$cmbAdapter.DropDownStyle = 'DropDownList'
$cmbAdapter.Anchor = 'Top,Left,Right'
$btnRefresh = New-Ctl Button 'รีเฟรช' 745 11 90 30
$btnRefresh.Anchor = 'Top,Right'
$chkAuto = New-Ctl CheckBox 'สแกนอัตโนมัติเมื่อเสียบสาย' 12 50 240 26
$chkAuto.Checked = $true

[void](New-Ctl Label 'วง IP:' 260 53 50 24)
$txtSubnet = New-Ctl TextBox '192.168.0' 315 50 130 28
$btnScan   = New-Ctl Button 'สแกน LAN' 455 48 110 32
$btnOnvif  = New-Ctl Button 'ค้นหา ONVIF' 572 48 120 32
$btnStatic = New-Ctl Button 'ตั้ง IP ให้ตรงกล้อง' 700 48 150 32
$btnDhcp   = New-Ctl Button 'คืนค่า IP อัตโนมัติ' 856 48 120 32
$btnScan.BackColor = [System.Drawing.Color]::FromArgb(0, 120, 215); $btnScan.ForeColor = 'White'

$btnWeb    = New-Ctl Button 'เปิดหน้าตั้งค่า (เว็บ)' 12 88 160 30
$btnRtsp   = New-Ctl Button 'ดูภาพสด (RTSP)' 180 88 140 30
$lblHint   = New-Ctl Label 'ต่อตรงกับโน้ตบุ๊ก: เสียบสาย LAN -> กด "ค้นหา ONVIF" หรือ "ตั้ง IP ให้ตรงกล้อง" -> กด "สแกน LAN"' 330 93 645 24
$lblHint.ForeColor = 'DimGray'

$list = New-Ctl ListView '' 12 126 960 330
$list.View = 'Details'; $list.FullRowSelect = $true; $list.GridLines = $true
$list.Anchor = 'Top,Bottom,Left,Right'
foreach ($col in @(@('IP', 130), @('MAC', 150), @('พอร์ตที่เปิด', 230), @('ประเภท', 175), @('ลิงก์ / หมายเหตุ', 260))) { [void]$list.Columns.Add($col[0], $col[1]) }

$txtLog = New-Ctl TextBox '' 12 466 960 170
$txtLog.Multiline = $true; $txtLog.ReadOnly = $true; $txtLog.ScrollBars = 'Vertical'
$txtLog.Anchor = 'Bottom,Left,Right'
$txtLog.Font = New-Object System.Drawing.Font('Consolas', 9.5)
$txtLog.BackColor = [System.Drawing.Color]::FromArgb(30, 30, 30); $txtLog.ForeColor = [System.Drawing.Color]::FromArgb(200, 255, 200)

$btnRefresh.Add_Click({ Refresh-Adapters; Set-SubnetFromAdapter; Log 'รีเฟรชรายการช่องเชื่อมต่อแล้ว' })
$cmbAdapter.Add_SelectedIndexChanged({ Set-SubnetFromAdapter })
$btnScan.Add_Click({ Invoke-Scan })
$btnOnvif.Add_Click({ Invoke-OnvifDiscovery })
$btnStatic.Add_Click({ Set-StaticIp })
$btnDhcp.Add_Click({ Set-Dhcp })
$btnWeb.Add_Click({ Open-WebConfig })
$btnRtsp.Add_Click({ Open-Rtsp })
$list.Add_DoubleClick({ Open-Selected })

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 3000
$timer.Add_Tick({ if (-not $script:busy) { Check-Connections } })

$form.Add_Shown({
    $form.TopMost = $true
    $form.Activate()
    $form.TopMost = $false
    Refresh-Adapters
    Set-SubnetFromAdapter
    foreach ($a in Get-Adapters) { $script:lastState[$a.Name] = "$($a.Up)|$($a.IP)" }
    Log 'พร้อมใช้งาน: กำลังเฝ้าดูการเสียบสาย LAN / การเชื่อมต่อ Wi-Fi ทุก 3 วินาที'
    $timer.Start()
    if ($chkAuto.Checked) { Invoke-Scan }
})
$form.Add_FormClosing({ $timer.Stop() })

[void]$form.ShowDialog()
