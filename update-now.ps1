# 바탕 화면 "PE Atlas 지금 업데이트" 바로 가기가 실행하는 스크립트.
# 예약 작업을 지금 실행하고, 이미 실행 중이면 그 실행이 끝나기를 기다린 뒤 결과를 알림 창으로 보여준다.
$ErrorActionPreference = 'Stop'
$TaskName = 'PE Atlas'
$Log = Join-Path $PSScriptRoot 'publish.log'
$shell = New-Object -ComObject WScript.Shell

function Show-Msg($text, $icon = 64) { [void]$shell.Popup($text, 0, 'PE Atlas', $icon) }
function Get-State { (Get-ScheduledTask -TaskName $TaskName).State }
function Get-LogLines { if (Test-Path $Log) { @(Get-Content $Log -Encoding UTF8) } else { @() } }

try { $null = Get-ScheduledTask -TaskName $TaskName }
catch { Show-Msg "예약 작업 '$TaskName' 을 찾지 못했습니다.`ninstall-task.ps1 을 먼저 실행해 주세요." 16; exit 1 }

$before = (Get-LogLines).Count
$wasRunning = (Get-State) -eq 'Running'
if (-not $wasRunning) {
    Start-ScheduledTask -TaskName $TaskName
    $t = 0
    while ((Get-State) -ne 'Running' -and $t -lt 20) { Start-Sleep 1; $t++ }
}

# 끝날 때까지 기다린다(최대 9분: 예약 작업의 실행 시간 한도와 같음).
$waited = 0
while ((Get-State) -eq 'Running' -and $waited -lt 540) { Start-Sleep 3; $waited += 3 }

$new = @(Get-LogLines | Select-Object -Skip $before)
$done = $new | Where-Object { $_ -like '*올리기 완료*' } | Select-Object -Last 1
$note = if ($wasRunning) { "이미 진행 중이던 업데이트가 끝났습니다.`n" } else { '' }
if ($done) {
    Show-Msg "${note}업데이트 완료: $($done.Substring(1, 19))`n사이트에는 1~2분 뒤 반영됩니다."
} elseif ((Get-State) -eq 'Running') {
    Show-Msg "업데이트가 아직 끝나지 않았습니다. 잠시 뒤 사이트를 확인해 주세요." 48
} else {
    $tail = ($new | Select-Object -Last 5) -join "`n"
    if (-not $tail) { $tail = '(기록 없음)' }
    Show-Msg "업데이트에 실패했습니다.`n`n$tail`n`n자세한 내용은 publish.log 를 확인하세요." 16
}
