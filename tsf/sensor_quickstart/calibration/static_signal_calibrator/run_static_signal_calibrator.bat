@echo off
rem TSF static signal calibrator, Windows. Uses the quickstart's Python
rem environment (sensor_quickstart\.venvSimpleCheck), and sets it up when it is
rem missing or out of date: the quickstart's requirements.txt, then the
rem calibrator's own (requirements_calibrator.txt: Phidget22, for the load cell
rem of the Force profile tab). Only the first run needs the internet.
setlocal
set "HERE=%~dp0"
for %%Q in ("%HERE%..\..") do set "QS=%%~fQ"
set "VENV=%QS%\.venvSimpleCheck"
set "PY=%VENV%\Scripts\python.exe"

rem --- the virtual environment -------------------------------------------
if exist "%PY%" goto :have_venv
echo Setting up the Python environment in %VENV% ...
set "SYSPY="
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "SYSPY=python"
if not defined SYSPY py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "SYSPY=py -3"
if not defined SYSPY (
    echo [ERROR] Python 3.10 or newer was not found.
    echo Run sensor_quickstart\run_web_viewer.bat once: it can install Python. Then run this again.
    pause
    exit /b 1
)
%SYSPY% -m venv "%VENV%"
if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment in %VENV%.
    pause
    exit /b 1
)
:have_venv

rem --- the quickstart's requirements -------------------------------------
rem The same stamp as the quickstart launcher: a copy of the requirements.txt
rem last installed. pip runs only when it changed or a package is missing.
set "REQ=%QS%\requirements.txt"
set "STAMP=%VENV%\requirements.installed"
fc /b "%REQ%" "%STAMP%" >nul 2>&1 || goto :install_req
"%PY%" -c "import importlib.util as u, sys; sys.exit(any(u.find_spec(m) is None for m in ('serial', 'websockets', 'pyrobotiqgripper', 'numpy')))" >nul 2>&1 || goto :install_req
goto :req_done
:install_req
echo Installing the requirements...
"%PY%" -m pip install --upgrade pip --quiet
"%PY%" -m pip install -r "%REQ%" --quiet
if errorlevel 1 (
    echo [ERROR] Could not install the requirements. The first run needs an internet connection.
    pause
    exit /b 1
)
copy /y "%REQ%" "%STAMP%" >nul
:req_done

rem --- the calibrator's own requirements ---------------------------------
rem Not fatal: without Phidget22 only the Force profile tab is unavailable.
set "CREQ=%HERE%requirements_calibrator.txt"
set "CSTAMP=%VENV%\requirements_calibrator.installed"
fc /b "%CREQ%" "%CSTAMP%" >nul 2>&1 || goto :install_creq
"%PY%" -c "import importlib.util as u, sys; sys.exit(u.find_spec('Phidget22') is None)" >nul 2>&1 || goto :install_creq
goto :creq_done
:install_creq
echo Installing the calibrator's requirements (Phidget22)...
"%PY%" -m pip install -r "%CREQ%" --quiet
if errorlevel 1 (
    echo [WARNING] Could not install Phidget22: the Force profile tab will not find the load cell.
) else (
    copy /y "%CREQ%" "%CSTAMP%" >nul
)
:creq_done

"%PY%" "%HERE%static_signal_calibrator.py" %*
if errorlevel 1 pause
