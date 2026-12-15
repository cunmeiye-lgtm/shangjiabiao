@echo off
setlocal DisableDelayedExpansion
if not "%~2"=="" exit /b 2
if not "%~1"=="" if not "%~1"=="--check" if not "%~1"=="--update" if not "%~1"=="--rollback" exit /b 2
set "JZ_INSTALL=%~dp0scripts\install_workbuddy.py"
set "JZ_OPTION=%~1"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $paths=@(); $fallback=$null;" ^
  "$versions=Join-Path $env:USERPROFILE '.workbuddy\binaries\python\versions'; $current=Join-Path $versions 'current';" ^
  "if (Test-Path -LiteralPath $current -PathType Leaf) {" ^
  "  $version=([string](Get-Content -LiteralPath $current -Raw -Encoding UTF8)).Trim();" ^
  "  if ($version -match '^[0-9]+(\.[0-9]+){1,2}$') { $paths+= Join-Path $versions ($version+'\python.exe') }" ^
  "};" ^
  "foreach ($name in 'py.exe','python.exe','python3.exe') {" ^
  "  $paths+= @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)" ^
  "};" ^
  "$options=@(); if ($env:JZ_OPTION) { $options+=$env:JZ_OPTION };" ^
  "foreach ($path in ($paths | Select-Object -Unique)) {" ^
  "  if (!(Test-Path -LiteralPath $path -PathType Leaf) -or $path -like '*\WindowsApps\python*.exe') { continue };" ^
  "  $flags=@(); if ([IO.Path]::GetFileName($path) -eq 'py.exe') { $flags+='-3' };" ^
  "  try { & $path @flags -I -B -X utf8 $env:JZ_INSTALL --probe } catch { continue };" ^
  "  if ($LASTEXITCODE -eq 0) { & $path @flags -I -B -X utf8 $env:JZ_INSTALL @options; exit $LASTEXITCODE };" ^
  "  if ($LASTEXITCODE -eq 10 -and !$fallback) { $fallback=$path; $savedFlags=$flags }" ^
  "};" ^
  "if (!$fallback) { throw 'Please install Python 3.11+ with pip or initialize Python in WorkBuddy.' };" ^
  "& $fallback @savedFlags -I -B -X utf8 $env:JZ_INSTALL @options; exit $LASTEXITCODE"
exit /b %errorlevel%
