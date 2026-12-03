param([switch]$Repair)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'requirements.txt')) -or !(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'app.py'))) {
    throw '프로그램 본체가 빠져 있습니다. 전체 설치본을 모두 압축 해제한 폴더에서 실행하세요. 인터넷 오류가 아닙니다.'
}

function Test-Python([string]$Path) {
    if (!$Path -or !(Test-Path -LiteralPath $Path)) { return $false }
    try {
        & $Path -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Python {
    $candidates = @(
        (Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs/Python/Python313/python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs/Python/Python312/python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs/Python/Python311/python.exe')
    )
    foreach ($name in @('python.exe', 'python3.exe')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) { $candidates += $command.Source }
    }
    foreach ($candidate in $candidates) {
        if (Test-Python $candidate) { return $candidate }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($version in @('-3.13','-3.12','-3.11')) {
            try {
                $candidate = (& $launcher.Source $version -c "import sys;print(sys.executable)" 2>$null | Select-Object -Last 1)
                if (Test-Python $candidate) { return [string]$candidate }
            } catch {}
        }
    }
    return $null
}

$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Python $python)) {
    $runtime = Find-Python
    if (!$runtime) {
        $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
        if (!$winget) { throw 'Python 3.11 이상을 설치한 뒤 다시 실행하세요.' }
        Write-Host 'Python 실행 환경을 설치합니다.'
        & $winget.Source install --id Python.Python.3.12 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
        $runtime = Find-Python
        if (!$runtime) { throw 'Python 설치를 확인하지 못했습니다. Python 설치 후 다시 실행하세요.' }
    }
    $venv = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '.venv'))
    if (Test-Path -LiteralPath $venv) {
        $saved = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ('.venv.before-repair-' + [Guid]::NewGuid().ToString('N'))))
        $boundary = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\') + '\'
        if (!$venv.StartsWith($boundary,[StringComparison]::OrdinalIgnoreCase) -or !$saved.StartsWith($boundary,[StringComparison]::OrdinalIgnoreCase)) {
            throw '실행 환경 경로가 프로그램 폴더 밖입니다.'
        }
        Move-Item -LiteralPath $venv -Destination $saved
    }
    Write-Host '프로그램 전용 실행 환경을 준비합니다.'
    & $runtime -m venv $venv
    if ($LASTEXITCODE -or !(Test-Path -LiteralPath $python)) { throw '실행 환경 생성에 실패했습니다.' }
}

Write-Host '필요한 구성요소를 확인하고 설치합니다.'
& $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) { throw '구성요소 설치 실패. 인터넷 연결을 확인하세요.' }
$chrome = @(
    (Join-Path $env:PROGRAMFILES 'Google/Chrome/Application/chrome.exe'),
    (Join-Path ${env:PROGRAMFILES(X86)} 'Google/Chrome/Application/chrome.exe'),
    (Join-Path $env:LOCALAPPDATA 'Google/Chrome/Application/chrome.exe')
)
if (!($chrome | Where-Object { Test-Path -LiteralPath $_ })) {
    & $python -m playwright install chromium
    if ($LASTEXITCODE) { throw '수집용 브라우저 설치에 실패했습니다.' }
}
$bin = Join-Path $PSScriptRoot 'bin'
New-Item -ItemType Directory -Path $bin -Force | Out-Null
if (!(Test-Path -LiteralPath (Join-Path $bin 'ffmpeg.exe'))) {
    & $python -c "import imageio_ffmpeg,shutil; shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(),'bin/ffmpeg.exe')"
    if ($LASTEXITCODE) { throw '영상 엔진 준비에 실패했습니다.' }
}
& $python -c "import PIL,numpy,requests,playwright,imageio_ffmpeg; print('설치 확인 완료')"
if ($LASTEXITCODE) { throw '설치 후 확인에 실패했습니다.' }
