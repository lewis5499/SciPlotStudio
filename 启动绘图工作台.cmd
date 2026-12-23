@echo off
setlocal
if exist "%~dp0runtime\SciPlotStudio.exe" (
  start "" "%~dp0runtime\SciPlotStudio.exe"
  exit /b 0
)
if exist "%~dp0runtime\electron.exe" (
  start "" "%~dp0runtime\electron.exe" "%~dp0."
  exit /b 0
)
if exist "%~dp0node_modules\electron\dist\electron.exe" (
  start "" "%~dp0node_modules\electron\dist\electron.exe" "%~dp0."
  exit /b 0
)
echo Electron runtime not found. Install dev dependencies first.
pause
exit /b 1
