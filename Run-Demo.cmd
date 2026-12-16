@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
call ".\Run-HeartMonitor.cmd" --demo %*
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%
