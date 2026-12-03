$ErrorActionPreference = 'Stop'
$studioRoot = Split-Path -Parent $PSScriptRoot
$desktopRoot = [Environment]::GetFolderPath('Desktop')
$userRoot = [Environment]::GetFolderPath('UserProfile')
$oldWorkspace = Join-Path $userRoot 'Desktop\git\owtics-da\workspace'
$gatewayRoot = Join-Path $oldWorkspace '숏츠_자동실행'
$gatewayApps = @(Get-Content -LiteralPath (Join-Path $gatewayRoot 'apps.json') -Raw -Encoding UTF8 | ConvertFrom-Json)
$pythonw = Join-Path $userRoot '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe'
$python = Join-Path (Split-Path -Parent $pythonw) 'python.exe'
$launcher = Join-Path $PSScriptRoot 'launch_studio_app.py'
$gatewayPython = Join-Path $oldWorkspace '숏츠생성기_실행수정파일\.venv\Scripts\pythonw.exe'
$config = [ordered]@{}
foreach ($pair in @(@('editor','short-studio'),@('generator','dc-shorts-studio'))) {
    $app = @($gatewayApps | Where-Object { $_.name -eq $pair[0] })
    if ($app.Count -ne 1 -or -not (Test-Path -LiteralPath $app[0].python)) { throw 'Existing Shorts launcher not found.' }
    $config[$pair[1]] = @{ command=@($gatewayPython,(Join-Path $gatewayRoot 'gateway.py')); cwd=$gatewayRoot; port=$app[0].front; url=('http://127.0.0.1:' + $app[0].front + '/') }
}
$config['studio-hub'] = @{ command=@($python,(Join-Path $studioRoot 'apps\studio-hub\app.py'),'--port','8770'); cwd=$studioRoot; port=8770; url='http://127.0.0.1:8770/' }
$entries = @(
    @{name='쇼츠 편집실';target=$pythonw;args=('"' + $launcher + '" short-studio');cwd=$studioRoot;note='방송 쇼츠 편집실 · 기존 설치본 실행 및 열기'},
    @{name='숏츠생성기';target=$pythonw;args=('"' + $launcher + '" dc-shorts-studio');cwd=$studioRoot;note='커뮤니티 숏츠 · 현재 사용 중인 설치본'},
    @{name='OW AutoCut';target=(Join-Path $env:WINDIR 'System32\wscript.exe');args=('//nologo "' + (Join-Path $env:LOCALAPPDATA 'OWAutoCut\Program\Start.vbs') + '"');cwd=(Join-Path $env:LOCALAPPDATA 'OWAutoCut\Program');note='대회편집기 · OW AutoCut 설치본'},
    @{name='미드시즌 스튜디오';target=(Join-Path $oldWorkspace '미드시즌_영상편집기\미드시즌 스튜디오.exe');args='';cwd=(Join-Path $oldWorkspace '미드시즌_영상편집기');note='개인 영상 편집기 · 미드시즌 스튜디오'},
    @{name='OBS 트래커 Lite';target=(Join-Path $studioRoot 'apps\obs-tracker\OBS 트래커 Lite.exe');args='';cwd=(Join-Path $studioRoot 'apps\obs-tracker');note='독립 OBS 방송·녹화 상태 추적'},
    @{name='OWTICS-STUDIO 작업실';target=$pythonw;args=('"' + $launcher + '" studio-hub');cwd=$studioRoot;note='통합 상황판 · 소스함 · 교정 사전'},
    @{name='Premiere Pro 2026';target='C:\Program Files\Adobe\Adobe Premiere Pro 2026\Adobe Premiere Pro.exe';args='';cwd='C:\Program Files\Adobe\Adobe Premiere Pro 2026';note='Premiere Pro · 스튜디오 패널은 프로그램 안에서 사용'}
)
# Validate all destinations before changing any shortcuts.
foreach ($entry in $entries) {
    if (-not (Test-Path -LiteralPath $entry.target -PathType Leaf) -or -not (Test-Path -LiteralPath $entry.cwd -PathType Container)) { throw ('Missing program: ' + $entry.name) }
}
foreach ($item in $config.Values) {
    foreach ($path in @($item.command[0],$item.command[1])) { if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw ('Missing launcher: ' + $path) } }
}
$localRoot = Join-Path $studioRoot 'local\studio'
New-Item -ItemType Directory -Path $localRoot -Force | Out-Null
[IO.File]::WriteAllText((Join-Path $localRoot 'desktop-launchers.json'),($config | ConvertTo-Json -Depth 6),[Text.UTF8Encoding]::new($false))
$shell = New-Object -ComObject WScript.Shell
$report = @()
foreach ($entry in $entries) {
    $path = Join-Path $desktopRoot ($entry.name + '.lnk')
    if (Test-Path -LiteralPath $path) {
        $backup = Join-Path $localRoot ('shortcut-backups\' + (Get-Date -Format 'yyyyMMdd_HHmmss_fff'))
        New-Item -ItemType Directory -Path $backup -Force | Out-Null
        Copy-Item -LiteralPath $path -Destination $backup
    }
    $link = $shell.CreateShortcut($path)
    $link.TargetPath=$entry.target; $link.Arguments=$entry.args; $link.WorkingDirectory=$entry.cwd
    $link.Description=$entry.note; $link.WindowStyle=1
    if ($entry.target.EndsWith('.exe') -and $entry.target -notmatch 'pythonw|wscript') { $link.IconLocation=$entry.target + ',0' }
    $link.Save()
    $verified=$shell.CreateShortcut($path)
    if ($verified.TargetPath -ne $entry.target -or $verified.Arguments -ne $entry.args -or $verified.WorkingDirectory -ne $entry.cwd) { throw ('Shortcut verification failed: ' + $entry.name) }
    $report += [pscustomobject]@{name=$entry.name;shortcut=$path;target=$verified.TargetPath;arguments=$verified.Arguments;working_directory=$verified.WorkingDirectory}
}
[IO.File]::WriteAllText((Join-Path $localRoot 'desktop-shortcuts.json'),($report | ConvertTo-Json -Depth 5),[Text.UTF8Encoding]::new($false))
$report | Select-Object name,shortcut | Format-List
