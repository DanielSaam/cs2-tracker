@echo off
chcp 65001 >nul
rem Baut das Programm wie im Release: dist\CS2-Tracker\ (Ordner) und, falls Inno Setup installiert ist,
rem den Installer dist\CS2-Tracker-Setup-<Version>.exe. Nutzt die Python-Umgebung von start.bat.
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo Bitte zuerst einmal start.bat ausfuehren, das legt die Python-Umgebung an.
  pause
  exit /b 1
)
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt -r packaging\build-requirements.txt || goto fail
"%VPY%" -m PyInstaller --noconfirm packaging\cs2tracker.spec || goto fail
dist\CS2-Tracker\CS2-Tracker.exe --selftest || goto fail
for /f "delims=" %%V in ('"%VPY%" packaging\version.py') do set "VER=%%V"
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
  "%ISCC%" /Q /DAppVersion=%VER% packaging\installer.iss || goto fail
  echo Installer: dist\CS2-Tracker-Setup-%VER%.exe
) else (
  echo Inno Setup 6 nicht gefunden, nur der Programmordner wurde gebaut: dist\CS2-Tracker\
)
pause
exit /b 0

:fail
echo Build fehlgeschlagen.
pause
exit /b 1
