@echo off
rem Sicherung zurueckspielen. Eine ZIP-Datei kann per Drag ^& Drop uebergeben werden.
cd /d "%~dp0"
call start.bat --restore %1
