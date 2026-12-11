# publish.py 를 10분마다 실행하는 Windows 예약 작업을 등록합니다.
#   등록:  .\install-task.ps1
#   해제:  .\install-task.ps1 -Remove
# PC 가 켜져 있고 로그인한 동안 실행됩니다. 실행 기록은 publish.log 에 남습니다.
param([switch]$Remove)
$ErrorActionPreference = "Stop"
$name = "PE Atlas"
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "PE Atlas 지금 업데이트.lnk"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Remove-Item $lnk -ErrorAction SilentlyContinue
    Write-Host "예약 작업을 삭제했습니다: $name"
    return
}

# 콘솔 창 없이 실행되는 pythonw.exe 를 찾는다.
$py = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $py) {
    $python = (Get-Command python.exe -ErrorAction Stop).Source
    $py = Join-Path (Split-Path $python) "pythonw.exe"
}
if (-not (Test-Path $py)) { throw "pythonw.exe 를 찾을 수 없습니다. Python 을 설치해 주세요." }

$action = New-ScheduledTaskAction -Execute $py -Argument "`"$PSScriptRoot\publish.py`"" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 9)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "PlanetEarth API 를 수집해 PE Atlas 사이트(GitHub Pages)를 갱신합니다" -Force | Out-Null
Write-Host "예약 작업을 등록했습니다: $name (10분마다, Python: $py)"

# 바탕 화면 "PE Atlas 지금 업데이트" 바로 가기 (진행 과정을 앱 창으로 보여줌)
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $py
$s.Arguments = "`"$PSScriptRoot\update-now.py`""
$s.WorkingDirectory = $PSScriptRoot
$s.IconLocation = "$PSScriptRoot\static\pe-atlas.ico,0"
$s.Description = "PE Atlas 데이터를 지금 수집해서 올립니다"
$s.Save()
Write-Host "바탕 화면에 바로 가기를 만들었습니다: PE Atlas 지금 업데이트"
