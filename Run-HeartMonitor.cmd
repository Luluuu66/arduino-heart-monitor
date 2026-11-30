@echo off
setlocal
set "PYTHONPATH=%~dp0..\..\work\lesson10-deps;%~dp0.python-deps;%PYTHONPATH%"
python -c "import serial, matplotlib, numpy, tkinter" >nul 2>&1
if errorlevel 1 (
    python -m pip install --target "%~dp0.python-deps" pyserial matplotlib numpy
    if errorlevel 1 goto failed
)
python "%~dp0heart_monitor.py" %*
if not errorlevel 1 exit /b 0
:failed
pause
exit /b 1
