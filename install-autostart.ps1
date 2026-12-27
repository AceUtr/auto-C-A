# auto-C&A 截图收件服务：一键注册「开机自启 + 看门狗」计划任务（Windows）
# 作用：登录后自动以无窗口方式启动 receiver/receiver.py（监听 127.0.0.1:17890），
#       之后每 5 分钟检查一次，进程退出了自动拉起；已在运行则不会重复启动。
# 用法（在仓库根目录的 PowerShell 里执行）：
#   powershell -ExecutionPolicy Bypass -File install-autostart.ps1
# 取消自启：
#   Unregister-ScheduledTask -TaskName "auto-C-A Receiver" -Confirm:$false
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$taskName = 'auto-C-A Receiver'

# 找 pythonw.exe：优先 WorkBuddy 自带（versions/current 文本指向版本目录），
# 其次 anaconda、用户目录下的 Python，避免写死某个版本号。
$candidates = @()
$wb = Join-Path $env:USERPROFILE '.workbuddy-ai\binaries\python\versions'
if (Test-Path $wb) {
    $cur = Join-Path $wb 'current'
    if (Test-Path $cur) {
        $ver = (Get-Content $cur -TotalCount 1).Trim()
        if ($ver) { $candidates += (Join-Path $wb "$ver\pythonw.exe") }
    }
    $candidates += (Get-ChildItem $wb -Directory -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'pythonw.exe' })
}
$candidates += 'E:\anaconda\anaconda_anaconda\pythonw.exe'
$candidates += (Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Directory -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'pythonw.exe' })
$candidates += (Get-Command pythonw.exe -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
$pyw = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $pyw) { throw '找不到 pythonw.exe，请先安装 Python 3（安装时勾选 Add python.exe to PATH）' }
Write-Host "使用解释器: $pyw"

$action = New-ScheduledTaskAction -Execute $pyw -Argument 'receiver\receiver.py' -WorkingDirectory $root
$tLogon = New-ScheduledTaskTrigger -AtLogOn -User "$env:COMPUTERNAME\$env:USERNAME"
$tRepeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden -StartWhenAvailable

Register-ScheduledTask -TaskName $taskName -Description 'auto-C&A 截图收件服务（127.0.0.1:17890）常驻；每 5 分钟看护一次，挂了自动拉起' -Action $action -Trigger $tLogon, $tRepeat -Settings $settings -User "$env:COMPUTERNAME\$env:USERNAME" -RunLevel Limited -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 3
try {
    $p = Invoke-RestMethod 'http://127.0.0.1:17890/ping' -TimeoutSec 4
    Write-Host "服务已在线: 目标=$($p.target_label) 自动发送=$($p.autosend) 版本=$($p.version)"
} catch {
    Write-Host '任务已注册，但 /ping 未响应，请查看 receiver.log'
}
