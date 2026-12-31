@echo off
cd /d "%~dp0"
set "PYTHONUTF8=1"
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo تعذر تثبيت المتطلبات. تحقق من اتصال الإنترنت أو ثبّتها مسبقاً.
  pause
  exit /b 1
)
python -X utf8 desktop.py
if errorlevel 1 (
  echo.
  echo فشل التشغيل. راجع desktop_startup.log داخل مجلد بيانات GMFollowup.
  pause
)
