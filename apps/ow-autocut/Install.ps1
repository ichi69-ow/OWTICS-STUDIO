param([switch]$GpuForce, [switch]$CpuOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
Start-Transcript -Path (Join-Path $PSScriptRoot 'install.log') -Force
try {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw 'WinGet is missing. Install Microsoft App Installer from Microsoft Store, then retry.'
    }
    function Refresh-Path {
        $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
    }
    $python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
    if (-not (Test-Path $python)) {
        winget install --id Python.Python.3.11 --exact --source winget --accept-source-agreements --accept-package-agreements --disable-interactivity
        Refresh-Path
        if (-not (Test-Path $python)) {
            $py = Get-Command py -ErrorAction SilentlyContinue
            if ($py) { $python = (& py -3.11 -c 'import sys; print(sys.executable)' | Select-Object -Last 1) }
        }
    }
    if (-not $python -or -not (Test-Path $python)) { throw 'Python 3.11 was not found. Install Python 3.11 x64 from python.org, then retry.' }
    & $python -c 'import sys; assert sys.version_info[:2]==(3,11) and sys.maxsize>2**32'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 x64 is required.' }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
        winget install --id Gyan.FFmpeg --exact --source winget --accept-source-agreements --accept-package-agreements --disable-interactivity
        Refresh-Path
    }
    & $python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python virtual environment.' }
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip update failed.' }
    $nvidia = $false
    try { $nvidia = [bool](Get-CimInstance Win32_VideoController | Where-Object { $_.Name -match 'NVIDIA' }) } catch {}
    $torchIndex = 'https://download.pytorch.org/whl/cpu'
    if (($nvidia -or $GpuForce) -and -not $CpuOnly) { $torchIndex = 'https://download.pytorch.org/whl/cu128' }
    Write-Host ('PyTorch package source: ' + $torchIndex)
    & $venvPython -m pip install --upgrade --force-reinstall torch==2.8.0 torchvision==0.23.0 --index-url $torchIndex
    if ($LASTEXITCODE -ne 0) { throw 'PyTorch installation failed.' }
    & $venvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'AI dependencies installation failed.' }
    & $venvPython environment_check.py
    if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed. See install.log.' }
    Write-Host 'Ready. Open Start.cmd. AI models download on first use.'
} catch {
    Write-Host $_ -ForegroundColor Red
    Stop-Transcript
    exit 1
}
Stop-Transcript
