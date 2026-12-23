$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$version = (Get-Content -Raw VERSION).Trim()
if ($version -cnotmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$') { throw 'Invalid VERSION' }
$filename = "Lightroom_AI_Editor_v${version}_Windows_x64_Setup.exe"
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $compiler)) { throw "Missing Inno Setup 6 compiler: $compiler" }
if (Test-Path "dist\$filename") { throw 'Use a clean build directory to preserve prior installers' }
if (Test-Path 'dist\SHA256SUMS.txt') { throw 'Move the previous checksum file before building' }

& ./scripts/build_raw_engine.ps1
python scripts/stage.py
if ($LASTEXITCODE -ne 0) { throw 'Staging failed' }
& .\build\runtime\python.exe -B -E -s .\build\runtime\editor.py --smoke
if ($LASTEXITCODE -ne 0) { throw 'Staged app failed' }
& .\build\runtime\python.exe -B -E -s ./scripts/verify_raw_engine.py
if ($LASTEXITCODE -ne 0) { throw 'RAW engine verification failed' }
& $compiler "/DReleaseVersion=$version" installer\setup.iss
if ($LASTEXITCODE -ne 0) { throw 'ISCC failed' }
$file = Get-Item "dist\$filename"
if ($file.Length -lt 1MB) { throw 'Incomplete installer' }
$hash = (Get-FileHash -Algorithm SHA256 $file.FullName).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $file.DirectoryName 'SHA256SUMS.txt'), "$hash  $filename`n", [Text.Encoding]::ASCII)
if ($env:GITHUB_OUTPUT) {
    "version=$version" >> $env:GITHUB_OUTPUT
    "installer=$filename" >> $env:GITHUB_OUTPUT
    "digest=$hash" >> $env:GITHUB_OUTPUT
}

