@echo off
"%~dp0.venv\Scripts\python.exe" -B "%~dp0scripts\tokenshare-controller.py" --web %*
if errorlevel 1 pause
