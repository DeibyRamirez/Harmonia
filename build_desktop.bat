@echo off
rem Compila el escritorio sin depender de la ExecutionPolicy de PowerShell.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_desktop.ps1" %*
if errorlevel 1 (
  echo.
  echo El build fallo. Revisa el mensaje anterior.
  exit /b 1
)
