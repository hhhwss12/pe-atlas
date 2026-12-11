# 다른 PC 에서 PE Atlas 수집을 이어받을 수 있게 설정합니다. (이 폴더에서 한 번 실행)
#   준비: Python 3.9 이상, Git 설치 → git clone https://github.com/hhhwss12/pe-atlas.git → cd pe-atlas
#   실행: powershell -ExecutionPolicy Bypass -File .\setup-pc.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

foreach ($cmd in "python", "git") {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd 가 설치되어 있지 않습니다. 먼저 설치해 주세요." }
}

# 1. 관리자 비밀번호: 공유된 동맹체 목록·추적 기록을 푸는 데 씁니다. 이 PC 에만 저장됩니다.
$pwFile = Join-Path $PSScriptRoot "admin-password.txt"
if (-not (Test-Path $pwFile)) {
    $sec = Read-Host "관리자 비밀번호" -AsSecureString
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    [IO.File]::WriteAllText($pwFile, $plain)
}

# 2. 공유된 관리자 파일을 받아 비밀번호가 맞는지 확인
python sync.py
if ($LASTEXITCODE -eq 2) {
    Remove-Item $pwFile
    throw "비밀번호가 맞지 않습니다. 다시 실행해 주세요."
}

# 3. GitHub 에 올릴 수 있는지 확인 (처음이면 GitHub 로그인 창이 뜹니다)
git push --dry-run origin main
if ($LASTEXITCODE -ne 0) { throw "GitHub 에 올릴 권한이 없습니다. 저장소 주인 계정으로 로그인해 주세요." }

# 4. 10분마다 자동 실행 + 바탕 화면 바로 가기
& (Join-Path $PSScriptRoot "install-task.ps1")
Write-Host ""
Write-Host "설정 끝. 이 PC 도 수집할 수 있습니다. 다른 PC 가 방금 수집했으면 자동으로 건너뜁니다."
