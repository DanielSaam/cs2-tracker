@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Regressionstest mit simulierten Demos (Attrappe). Fasst die eigenen Daten nicht an.
if not exist ".venv\Scripts\python.exe" (
  echo Bitte zuerst einmal start.bat ausfuehren, damit die Python-Umgebung eingerichtet wird.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" tests\run_tests.py %*
pause
