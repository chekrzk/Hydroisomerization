@echo off
setlocal
set "HYDRO_MODEL=%~dp0..\config.yaml"
set "HYDRO_RESULTS=%~dp0..\results"
if not exist "%~dp0..\build\Hydroiso\Hydroiso.exe" (
  echo Run .\local\build.ps1 from the project root first.
  pause
  exit /b 1
)
"%~dp0..\build\Hydroiso\Hydroiso.exe" %*
if errorlevel 1 (
  echo Hydroiso failed.
  if "%~1"=="" pause
  exit /b 1
)
