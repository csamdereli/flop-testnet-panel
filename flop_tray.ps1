Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$root = "D:\Claude\flop-agent"
$url  = "http://127.0.0.1:8787"

function New-FlopIcon([System.Drawing.Color]$bg) {
$bmp = New-Object System.Drawing.Bitmap 32, 32
$g   = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.Clear([System.Drawing.Color]::FromArgb(255, 15, 23, 42))
$brush = New-Object System.Drawing.SolidBrush $bg
$g.FillEllipse($brush, 3, 3, 26, 26)
$font  = New-Object System.Drawing.Font("Segoe UI", 14, [System.Drawing.FontStyle]::Bold)
$fg    = [System.Drawing.Brushes]::White
$rect  = New-Object System.Drawing.RectangleF 0, 1, 32, 30
$sf    = New-Object System.Drawing.StringFormat
$sf.Alignment = [System.Drawing.StringAlignment]::Center
$sf.LineAlignment = [System.Drawing.StringAlignment]::Center
$g.DrawString("F", $font, $fg, $rect, $sf)
$hIcon = $bmp.GetHicon()
$icon  = [System.Drawing.Icon]::FromHandle($hIcon)
$g.Dispose()
$brush.Dispose()
$font.Dispose()
return $icon
}

function Test-ServerUp {
try {
    $r = Invoke-WebRequest -Uri "$url/api/status" -UseBasicParsing -TimeoutSec 2
    return ($r.StatusCode -eq 200)
} catch {
    return $false
}
}

$notify = New-Object System.Windows.Forms.NotifyIcon
$notify.Icon = New-FlopIcon ([System.Drawing.Color]::FromArgb(255, 16, 185, 129))
$notify.Text = "FLOP Agent (8787)"
$notify.Visible = $true

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$menu.Font = New-Object System.Drawing.Font("Segoe UI", 9)

$itemOpen = $menu.Items.Add("Paneli A" + [char]0x00E7)
$itemOpen.Add_Click({ Start-Process $url })

$itemStart = $menu.Items.Add("Sunucuyu Ba" + [char]0x015F + "lat")
$itemStart.Add_Click({ wscript.exe "$root\start_server_task.vbs" })

$itemRestart = $menu.Items.Add("Yeniden Ba" + [char]0x015F + "lat")
$itemRestart.Add_Click({
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
    Where-Object { $_.CommandLine -like "*flop_server.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 2
wscript.exe "$root\start_server_task.vbs"
})

$itemStop = $menu.Items.Add("Sunucuyu Durdur")
$itemStop.Add_Click({
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
    Where-Object { $_.CommandLine -like "*flop_server.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
})

$menu.Items.Add("-") | Out-Null
$itemExit = $menu.Items.Add([string][char]0x00C7 + [char]0x0131 + "k" + [char]0x0131 + [char]0x015F)
$itemExit.Add_Click({
$notify.Visible = $false
$notify.Dispose()
[System.Windows.Forms.Application]::Exit()
})

$notify.ContextMenuStrip = $menu
$notify.Add_DoubleClick({ Start-Process $url })

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 10000
$timer.Add_Tick({
$up = Test-ServerUp
$old = $notify.Icon
if ($up) {
    $notify.Icon = New-FlopIcon ([System.Drawing.Color]::FromArgb(255, 16, 185, 129))
    $notify.Text = "FLOP Agent: Aktif (8787)"
} else {
    $notify.Icon = New-FlopIcon ([System.Drawing.Color]::FromArgb(255, 245, 158, 11))
    $notify.Text = "FLOP Agent: Kapal" + [char]0x0131
}
if ($old) { $old.Dispose() }
})
$timer.Start()

[System.Windows.Forms.Application]::Run()