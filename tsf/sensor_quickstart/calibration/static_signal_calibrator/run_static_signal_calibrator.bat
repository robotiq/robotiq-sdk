@echo off
rem TSF static signal calibrator, Windows. Uses the Python environment the
rem quickstart launchers set up (sensor_quickstart\.venvSimpleCheck).
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venvSimpleCheck\Scripts\python.exe"
if not exist "%PY%" (
    echo The quickstart's Python environment is not set up yet.
    echo Run sensor_quickstart\run_web_viewer.bat once, close it, then run this again.
    pause
    exit /b 1
)
"%PY%" "%HERE%static_signal_calibrator.py" %*
if errorlevel 1 pause
