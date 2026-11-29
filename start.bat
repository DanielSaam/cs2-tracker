@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"
if exist "%VPY%" goto check

rem --- Windows-Python (python.org) ueber den py-Starter suchen, MSYS2-Python wird ignoriert
set "PY="
where py >nul 2>nul || goto nopy
for %%V in (3.13 3.12 3.11 3.14 3) do (
  if not defined PY py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
)
if not defined PY goto nopy

echo Richte die Python-Umgebung ein, das passiert nur beim ersten Start ...
%PY% -m venv .venv || goto venvfail

:check
"%VPY%" -c "import demoparser2" >nul 2>nul && goto run
echo Installiere demoparser2 ...
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto pipfail

:run
"%VPY%" cs2tracker.py %*
pause
exit /b 0

:nopy
echo.
echo Es wurde kein Windows-Python gefunden. Das MSYS2-Python funktioniert hier nicht.
echo Bitte Python 3.13 von https://www.python.org/downloads/windows/ installieren
echo und dabei "Add python.exe to PATH" und den "py launcher" anhaken.
echo Danach start.bat erneut starten.
pause
exit /b 1

:venvfail
echo Die Python-Umgebung konnte nicht angelegt werden.
pause
exit /b 1

:pipfail
echo.
echo Die Installation von demoparser2 ist fehlgeschlagen. Bitte die Meldung oben an Claude schicken.
echo Danach den Ordner .venv loeschen und start.bat neu starten.
pause
exit /b 1
