@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Prüft, ob die erwarteten Felder in einer echten Demo vorhanden sind.
rem Optional: Demo per Drag & Drop auf diese Datei ziehen.
if not exist ".venv\Scripts\python.exe" (
  echo Bitte zuerst einmal start.bat ausfuehren, damit die Python-Umgebung eingerichtet wird.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" diagnose.py %*
pause
