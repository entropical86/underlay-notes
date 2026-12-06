@echo off
REM Runs Underlay Notes straight from the source, without building the exe.
setlocal
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv || exit /b 1
  .venv\Scripts\python -m pip install --disable-pip-version-check -q -r requirements.txt || exit /b 1
)
start "" .venv\Scripts\pythonw.exe run.py
