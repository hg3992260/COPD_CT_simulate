@echo off
setlocal
cd /d "%~dp0LungStation"
set "ELECTRON_RUN_AS_NODE="
python -X utf8 build_offline.py
exit /b %errorlevel%
