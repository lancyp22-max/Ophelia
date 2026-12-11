@echo off
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 goto missingnode
if exist .venv\Scripts\python.exe goto install
where py >nul 2>nul
if errorlevel 1 goto usepython
py -3 -m venv .venv
if errorlevel 1 goto failed
goto install
:usepython
python -m venv .venv
if errorlevel 1 goto failed
:install
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -B research\check_runtime.py
if errorlevel 1 goto failed
call START-LUMEN-2.cmd
exit /b %errorlevel%
:missingnode
echo Install Node.js 24 or newer, then run this file again.
pause
exit /b 1
:failed
echo Setup failed. Install Python 3.10 or newer and check the error above.
pause
exit /b 1
