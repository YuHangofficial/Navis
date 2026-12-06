@echo off
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1" %*
