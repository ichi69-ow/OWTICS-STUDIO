param([switch]$SetupOnly, [switch]$Repair, [switch]$Check, [switch]$Background)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
$required = @('app.py','requirements.txt','studio/store.py','studio/batch.py','studio/worker.py','web/index.html','web/app.js','web/review.js','web/app.css','assets/fonts/NanumGothic-ExtraBold.ttf','assets/fonts/NanumGothic-Regular.ttf','assets/design/premiere2607.json')
$missing = @($required | Where-Object { !(Test-Path -LiteralPath (Join-Path $PSScriptRoot $_)) })
if ($missing.Count) {
    Write-Host '이 폴더에는 프로그램 본체가 없습니다. 수정파일만 단독으로 실행한 상태입니다.' -ForegroundColor Red
    Write-Host ('빠진 파일: ' + ($missing -join ', '))
    Write-Host '전체 설치본을 모두 압축 해제한 폴더에서 START.cmd를 실행하세요.'
    Write-Host '인터넷 연결 문제가 아니며, REPAIR로 본체 파일을 내려받는 방식이 아닙니다.'
    exit 1
}
try {
    if ($Check) {
        if (!(Test-Path -LiteralPath $python)) { throw 'Python environment is not installed. Run START.cmd first.' }
        & $python -c "import PIL,numpy,requests,playwright,imageio_ffmpeg; from pathlib import Path; assert Path('app.py').is_file(); assert Path('assets/fonts/NanumGothic-ExtraBold.ttf').is_file(); assert Path('bin/ffmpeg.exe').is_file(); print('CHECK_OK')"
        if ($LASTEXITCODE) { throw 'The installed environment needs repair. Run REPAIR.cmd.' }
        exit 0
    }
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try { $requirementsHash = [BitConverter]::ToString($hasher.ComputeHash([IO.File]::ReadAllBytes((Join-Path $PSScriptRoot 'requirements.txt')))).Replace('-', '') } finally { $hasher.Dispose() }
    $stampFile = Join-Path $PSScriptRoot '.venv/requirements.sha256'
    $requirementsMatch = (Test-Path -LiteralPath $stampFile) -and ((Get-Content -LiteralPath $stampFile -Raw).Trim() -eq $requirementsHash)
    $ready = $false
    if ((Test-Path -LiteralPath $python) -and !$Repair -and $requirementsMatch) {
        try {
            & $python -c "import PIL,numpy,requests,playwright,imageio_ffmpeg" 2>$null
            $ready = $LASTEXITCODE -eq 0
        } catch { $ready = $false }
    }
    if (!$ready -or $Repair -or $SetupOnly) {
        & (Join-Path $PSScriptRoot 'setup.ps1') -Repair:$Repair
        [IO.File]::WriteAllText($stampFile, $requirementsHash)
    }
    if ($SetupOnly) { Write-Host '설치 완료. START.cmd 또는 숏츠생성기.cmd를 실행하세요.'; exit 0 }
    $logFolder = Join-Path $PSScriptRoot 'data'
    New-Item -ItemType Directory -Force -Path $logFolder | Out-Null
    $maintenanceFlag = Join-Path $PSScriptRoot 'data/maintenance.flag'
    if (Test-Path -LiteralPath $maintenanceFlag) { Remove-Item -LiteralPath $maintenanceFlag }
    $running = $false
    try { $info = Invoke-RestMethod 'http://127.0.0.1:8766/api/state' -TimeoutSec 2; $running = $info.app_id -eq 'dc-shorts-studio' } catch {}
    if (!$running) {
        Start-Process -FilePath $python -ArgumentList ('"' + (Join-Path $PSScriptRoot 'app.py') + '" --no-browser') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logFolder 'server.stdout.log') -RedirectStandardError (Join-Path $logFolder 'server.stderr.log') | Out-Null
        for ($attempt = 0; $attempt -lt 40; $attempt++) {
            Start-Sleep -Milliseconds 500
            try { $info = Invoke-RestMethod 'http://127.0.0.1:8766/api/state' -TimeoutSec 2; if ($info.app_id -eq 'dc-shorts-studio') { $running = $true; break } } catch {}
        }
    }
    if (!$running) { throw 'Program did not start. See data/server.stderr.log.' }
    if (!$Background) { Start-Process 'http://127.0.0.1:8766' }
    Write-Host '프로그램을 열었습니다. 이 창을 닫아도 작업은 계속됩니다.'
    exit 0
} catch {
    Write-Host ''
    Write-Host ('실행 준비 중 문제가 생겼습니다: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'REPAIR.cmd를 실행해 복구하거나 이 화면을 알려주세요.'
    exit 1
}
