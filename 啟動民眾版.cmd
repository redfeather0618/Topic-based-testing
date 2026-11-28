@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0open-portal.ps1" -Portal citizen
if errorlevel 1 pause
