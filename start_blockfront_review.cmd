@echo off
setlocal
cd /d "%~dp0"
py -3.12 "%~dp0scripts\start_review.py" %*
if errorlevel 1 pause
