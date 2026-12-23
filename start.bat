@echo off
setlocal
cd /d "%~dp0"
title Everything Open Piano
set "VPY=.venv\Scripts\python.exe"

rem .venv\ready.txt is a copy of requirements.txt, written after a successful setup.
rem A missing or different copy means: set up (again).
if not exist ".venv\ready.txt" goto setup
fc /b requirements.txt ".venv\ready.txt" >nul 2>&1
if errorlevel 1 goto setup
"%VPY%" -c "" >nul 2>&1
if errorlevel 1 goto setup

:run
"%VPY%" server.py %*
echo.
echo Everything Open Piano has stopped.
pause
exit /b 0

:setup
echo.
echo First start: everything is set up once. This takes a few minutes.
echo.
"%VPY%" -m pip --version >nul 2>&1
if not errorlevel 1 goto venv_ok
call :find_python
if defined PY goto make_venv

echo Python 3.12 is missing.
where winget >nul 2>&1
if errorlevel 1 goto no_winget
echo It can be installed now from the official winget source, for your user only.
choice /c YN /m "Install Python 3.12 and accept its license terms"
if errorlevel 2 goto no_python
if not errorlevel 1 goto no_python
call winget install -e --id Python.Python.3.12 --source winget --scope user --accept-source-agreements --accept-package-agreements
call :find_python
if defined PY goto make_venv
echo.
echo Python 3.12 could not be installed.
goto no_python

:no_winget
echo winget is not available on this PC.
:no_python
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo and then double-click start.bat again.
goto stop

:make_venv
echo [1/5] Creating a separate Python environment ...
%PY% -m venv --clear .venv
if errorlevel 1 goto failed

:venv_ok
set "INDEX=https://download.pytorch.org/whl/cpu"
where nvidia-smi >nul 2>&1
if not errorlevel 1 set "INDEX=https://download.pytorch.org/whl/cu128"
echo [2/5] Downloading PyTorch. With an NVIDIA card this is several GB ...
"%VPY%" -m pip install --disable-pip-version-check torch==2.11.0 torchaudio==2.11.0 --index-url %INDEX%
if errorlevel 1 goto failed

echo [3/5] Downloading the other packages ...
"%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
"%VPY%" -m pip install --disable-pip-version-check --no-deps transkun==2.0.1 moduleconf==0.1.4
if errorlevel 1 goto failed

echo [4/5] Downloading the finger number model ...
"%VPY%" models.py
if errorlevel 1 goto failed

echo [5/5] Self-test ...
"%VPY%" selftest.py
if errorlevel 1 goto failed
copy /y requirements.txt ".venv\ready.txt" >nul
goto run

:failed
echo.
echo STOPPED. The last lines above say why. Double-click start.bat to try again.
:stop
echo.
pause
exit /b 1

:find_python
set "PY="
py -3.12 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3.12"
if defined PY exit /b 0
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY exit /b 0
if exist "%ProgramFiles%\Python312\python.exe" set PY="%ProgramFiles%\Python312\python.exe"
exit /b 0
