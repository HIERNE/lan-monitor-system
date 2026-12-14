@echo off
setlocal
set "PYTHONUTF8=1"
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

cd /d "%ROOT%"
"%PYTHON%" -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1

"%PYTHON%" -m PyInstaller --clean --noconfirm --onefile --windowed ^
  --name LANMonitorAgent ^
  --specpath "%ROOT%\build" ^
  --paths "%ROOT%" ^
  --collect-all pystray ^
  --collect-all PIL ^
  "%ROOT%\backend\agent\main.py"
if errorlevel 1 exit /b 1

if not exist "%ROOT%\dist\LANMonitorAgent.exe" exit /b 1
echo Agent executable: %ROOT%\dist\LANMonitorAgent.exe
