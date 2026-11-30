@echo off
cd /d "%~dp0"
rem Eigener Fenstertitel, damit man den Live-Server in der Taskleiste erkennt (Python ergaenzt Port und Zustand)
title CS2-Tracker LIVE-SERVER - startet ...
call start.bat --serve %*
