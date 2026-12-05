@echo off
rem Autopilot entry point for Windows Task Scheduler (once a day)
chcp 65001 >nul
cd /d "%~dp0"
python -X utf8 autopilot.py %* >> run_output.log 2>&1
exit
