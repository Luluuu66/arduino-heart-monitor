@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYQTGRAPH_QT_LIB=PyQt6"
set "PYTHONHOME="
set "PYTHONPATH="
set "VIRTUAL_ENV="
set "APP_PY=.venv\Scripts\python.exe"
set "UV_PYTHON_INSTALL_DIR=%CD%\.runtime\python"
set "UV_PYTHON_BIN_DIR=%CD%\.runtime\bin"
set "UV_CACHE_DIR=%CD%\.runtime\cache"
set "UV=.runtime\uv.exe"

if exist "%APP_PY%" (
    "%APP_PY%" -c "import serial, numpy, PyQt6.QtWidgets, pyqtgraph" >nul 2>&1
    if not errorlevel 1 goto run
)

echo [1/3] Preparing local setup tools...
if not exist "%UV%" (
    if not exist .runtime mkdir .runtime
    curl.exe -fS --retry 2 --connect-timeout 15 --max-time 180 -o .runtime/uv.zip https://files.pythonhosted.org/packages/38/82/94f08992eeb193dc3d5baac437d1867cd37f040f34c7b1a4b1bde2bc4b4b/uv-0.8.22-py3-none-win_amd64.whl
    if errorlevel 1 goto failed
    powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $zip=[IO.Path]::GetFullPath('.runtime/uv.zip'); $hash=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($zip))).Replace('-',''); if ($hash -ne 'cda349c9ea53644d8d9ceae30db71616b733eb5330375ab4259765aef494b74e') { throw 'Unexpected uv checksum' }; Add-Type -AssemblyName System.IO.Compression.FileSystem; $archive=[IO.Compression.ZipFile]::OpenRead($zip); try { $exe=$archive.GetEntry('uv-0.8.22.data/scripts/uv.exe'); [IO.Compression.ZipFileExtensions]::ExtractToFile($exe,(Join-Path (Get-Location) '.runtime\uv.exe')) } finally { $archive.Dispose() }"
    if errorlevel 1 goto failed
)
echo [2/3] Preparing Python 3.12 in this folder...
if not exist "%APP_PY%" (
    "%UV%" --no-config venv --managed-python --python 3.12 .venv
    if errorlevel 1 goto failed
)
echo [3/3] Installing required packages...
"%UV%" --no-config pip install --python "%APP_PY%" -r requirements.txt
if errorlevel 1 goto failed

:run
"%APP_PY%" "heart_monitor.py" %*
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo Startup failed. Check network access and write permission, then try again.
popd
pause
exit /b 1
