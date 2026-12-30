@echo off
rem Right-click this file and choose "Run as administrator".
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0allow_firewall.ps1"
if errorlevel 1 pause
