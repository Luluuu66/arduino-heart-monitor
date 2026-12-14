@echo off
setlocal
set "PYQTGRAPH_QT_LIB=PyQt6"
set "HEART_DEPS=%~dp0.python-deps"
set "HEART_WORK_DEPS=%~dp0..\..\work\lesson10-deps"
set "HEART_BOOTSTRAP=import os, sys; sys.path.extend([os.environ['HEART_DEPS'], os.environ['HEART_WORK_DEPS']])"

python -c "import sys" >nul 2>&1
if errorlevel 1 (
    echo Python is required. Make sure python is on PATH.
    goto failed
)
call :ensure serial pyserial || goto failed
call :ensure numpy numpy || goto failed
call :ensure PyQt6.QtWidgets PyQt6 || goto failed
call :ensure pyqtgraph pyqtgraph || goto failed

python -c "%HEART_BOOTSTRAP%; import runpy; sys.argv=sys.argv[1:]; sys.path.insert(0,os.path.dirname(sys.argv[0])); runpy.run_path(sys.argv[0], run_name='__main__')" "%~dp0heart_monitor.py" %*
if errorlevel 1 goto failed
exit /b 0

:ensure
python -c "%HEART_BOOTSTRAP%; import importlib; importlib.import_module(sys.argv[1])" "%~1" >nul 2>&1
if not errorlevel 1 exit /b 0
python -m pip install --target "%HEART_DEPS%" "%~2"
if errorlevel 1 exit /b 1
python -c "%HEART_BOOTSTRAP%; import importlib; importlib.import_module(sys.argv[1])" "%~1"
exit /b %errorlevel%

:failed
pause
exit /b 1
