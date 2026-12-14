@echo off
setlocal
if not "%~2"=="" exit /b 2
if not "%~1"=="" if not "%~1"=="--check" exit /b 2
set "JZ_INSTALL=%~dp0scripts\install_workbuddy.py"
set "JZ_OPTION=%~1"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $py = Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' | Sort-Object { [version]$_.Version } -Descending | ForEach-Object { Join-Path $_.InstallLocation 'dependencies\python\python.exe' } | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1; if (!$py) { throw 'Missing Codex Desktop runtime. Initialize Spreadsheets in Codex for this Windows user.' }; $options=@(); if ($env:JZ_OPTION) { $options+= $env:JZ_OPTION }; & $py -I -B -X utf8 $env:JZ_INSTALL @options; exit $LASTEXITCODE"
exit /b %errorlevel%
