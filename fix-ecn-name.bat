@echo off
cd /d C:\
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fix-ecn-name.ps1"
pause
