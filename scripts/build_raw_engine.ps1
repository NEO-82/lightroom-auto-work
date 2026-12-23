# Build a separately linked decoder using the exact upstream commit, not a moving branch.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$root = (Get-Location).Path
$revision = '2dba47617082c23ac149d4840457c468f0f5e632'
$source = Join-Path $root 'build\libraw-src'
$engine = Join-Path $root 'build\raw-engine'
if (Test-Path $source) { throw 'Move build/libraw-src before rebuilding' }
if (Test-Path $engine) { throw 'Move build/raw-engine before rebuilding' }
New-Item -ItemType Directory -Force $source, $engine | Out-Null
git -C $source init -q
if ($LASTEXITCODE -ne 0) { throw 'git init failed' }
git -C $source fetch --depth=1 https://github.com/LibRaw/LibRaw.git $revision
if ($LASTEXITCODE -ne 0) { throw 'LibRaw fetch failed' }
git -C $source checkout --detach FETCH_HEAD
if ($LASTEXITCODE -ne 0 -or ((git -C $source rev-parse HEAD).Trim() -ne $revision)) { throw 'LibRaw revision mismatch' }
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'Visual Studio 2022 x64 C++ tools required' }
$devcmd = Join-Path $vs 'Common7\Tools\VsDevCmd.bat'
New-Item -ItemType Directory -Force (Join-Path $source 'bin'), (Join-Path $source 'lib'), (Join-Path $source 'object') | Out-Null
$cmd = Join-Path $root 'build\build-raw.cmd'
@"
@echo off
call "$devcmd" -arch=x64 -host_arch=x64
if errorlevel 1 exit /b 1
cd /d "$source"
nmake /nologo /f Makefile.msvc bin\libraw.dll
if errorlevel 1 exit /b 1
cl /nologo /EHsc /MD /O2 /DWIN32 /I. /Fo"object\raw_decode.obj" /Fe"$engine\raw_decode.exe" "$root\native\raw_decode.cpp" lib\libraw.lib
if errorlevel 1 exit /b 1
exit /b 0
"@ | Set-Content -Encoding ASCII $cmd
& cmd.exe /d /c $cmd
if ($LASTEXITCODE -ne 0) { throw 'Native LibRaw build failed' }
Copy-Item (Join-Path $source 'bin\libraw.dll') $engine
foreach ($file in @('LICENSE.CDDL','LICENSE.LGPL','COPYRIGHT')) { Copy-Item (Join-Path $source $file) $engine }
git -C $source archive --format=zip --output="$engine\LibRaw-source.zip" HEAD
if ($LASTEXITCODE -ne 0) { throw 'LibRaw source archive failed' }
Set-Content -Encoding ASCII (Join-Path $engine 'revision.txt') $revision
