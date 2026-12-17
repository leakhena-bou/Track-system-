@echo off
rem Double-click this file to start the Social Posts Tracker.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1"
pause
