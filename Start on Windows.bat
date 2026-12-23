@echo off
rem Double-click me. The first start installs everything into this folder; later starts take seconds.
cd /d "%~dp0"
if not exist .venv\Scripts\spectral-index-studio.exe (
  echo First start: installing. This takes a minute or two.
  py -3 -m venv .venv 2>nul || python -m venv .venv || (echo Please install Python 3.10 or newer from https://www.python.org/downloads/ and try again. & pause & exit /b 1)
  .venv\Scripts\python -m pip install --quiet --upgrade pip
  .venv\Scripts\python -m pip install --quiet . || (echo The installation failed. & pause & exit /b 1)
)
.venv\Scripts\spectral-index-studio.exe
pause
