@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
echo [Conda] Arduino Heart Monitor
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYQTGRAPH_QT_LIB=PyQt6"
set "APP_ENV=%CD%\.runtime\conda"
set "CONDA_CMD="
if defined CONDA_EXE if exist "%CONDA_EXE%" set "CONDA_CMD=%CONDA_EXE%"
for %%I in (conda.exe conda.bat) do if not defined CONDA_CMD set "CONDA_CMD=%%~$PATH:I"
for %%D in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%" "%ProgramFiles%") do (
    for %%N in (anaconda3 miniconda3 miniforge3) do (
        if not defined CONDA_CMD if exist "%%~D\%%N\Scripts\conda.exe" set "CONDA_CMD=%%~D\%%N\Scripts\conda.exe"
    )
)
if not defined CONDA_CMD (
    echo [Conda] Not found. Install Miniconda or run this file from Anaconda Prompt.
    goto failed
)

if exist "%APP_ENV%\python.exe" goto check
echo [Conda] Creating the project environment. Internet access is required.
call "%CONDA_CMD%" create -y -p "%APP_ENV%" --override-channels -c conda-forge --repodata-fn current_repodata.json python=3.12 pip
if errorlevel 1 goto failed
goto install

:check
echo [Conda] Checking packages...
call "%CONDA_CMD%" run --no-capture-output -p "%APP_ENV%" python -c "import serial, numpy, PyQt6.QtWidgets, pyqtgraph"
if not errorlevel 1 goto run
:install
echo [Conda] Installing project dependencies...
call "%CONDA_CMD%" run --no-capture-output -p "%APP_ENV%" python -m pip install -r requirements.txt
if errorlevel 1 goto failed

:run
echo [Conda] Starting Arduino Heart Monitor...
call "%CONDA_CMD%" run --no-capture-output -p "%APP_ENV%" python heart_monitor.py %*
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo [Conda] Startup failed. Check the message above, internet access and folder permissions.
popd
pause
exit /b 1
