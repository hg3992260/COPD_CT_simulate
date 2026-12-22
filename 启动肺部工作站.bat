@echo off
setlocal
set "ELECTRON_RUN_AS_NODE="
cd /d "%~dp0"
if exist "dist\LungStation-Offline-1.8.0-x64\LungStation.exe" (
  start "" "%~dp0dist\LungStation-Offline-1.8.0-x64\LungStation.exe" %*
) else (
  cd /d "%~dp0LungStation"
  start "" "%~dp0LungStation\node_modules\electron\dist\electron.exe" . %*
)
