@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Prototyp: fragt über den laufenden Steam-Client die Download-Links der letzten Matches ab.
rem Steam muss laufen, CS2 muss geschlossen sein. Optional: --raw
if not exist ".venv\Scripts\python.exe" (
  echo Bitte zuerst einmal start.bat ausfuehren, damit die Python-Umgebung eingerichtet wird.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" diagnose_download.py %*
pause
