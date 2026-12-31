@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONUTF8=1"
set "REDIST=packaging\redist\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"

echo [1/5] Checking 64-bit Python...
python -c "import sys,struct; sys.exit(0 if struct.calcsize('P')==8 and sys.version_info>=(3,10) else 1)"
if errorlevel 1 goto :no_python

echo [2/5] Preparing build environment (needs internet)...
if not exist ".buildenv\Scripts\python.exe" python -m venv .buildenv
if errorlevel 1 goto :failed
set "PY=.buildenv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt "pyinstaller>=6,<7"
if errorlevel 1 goto :failed

echo [3/5] Building the application...
"%PY%" -m PyInstaller --noconfirm --clean --onedir --windowed --name GMFollowup ^
  --icon "%CD%\packaging\app.ico" ^
  --distpath dist --workpath build --specpath build ^
  --add-data "%CD%\web;web" ^
  --add-data "%CD%\general_manager_followup_schema_v1_6.sql;." ^
  --collect-all hijridate ^
  desktop.py
if errorlevel 1 goto :failed

echo [4/5] Testing the built application...
del selftest.log 2>nul
start "" /wait "dist\GMFollowup\GMFollowup.exe" --selftest "%CD%\selftest.log"
if errorlevel 1 goto :selftest_failed
type selftest.log

echo [5/5] Creating the installer...
if not exist "%REDIST%" goto :no_redist
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC goto :no_inno
"%ISCC%" packaging\installer.iss
if errorlevel 1 goto :failed

echo.
echo DONE. The installer is: packaging\output\GMFollowup_Setup.exe
pause
exit /b 0

:no_python
echo 64-bit Python 3.10 or newer was not found. Install Python 3.13 (64-bit) and tick "Add to PATH".
goto :failed
:no_redist
echo Missing file: %REDIST%
echo Download "Evergreen Standalone Installer (x64)" from
echo https://developer.microsoft.com/microsoft-edge/webview2/
echo and put it in packaging\redist, then run this file again.
goto :failed
:no_inno
echo Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php then run again.
goto :failed
:selftest_failed
echo The built application failed its self test:
type selftest.log
:failed
echo.
echo BUILD FAILED.
pause
exit /b 1
