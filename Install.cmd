@echo off
call "%~dp0run-python.cmd" install.py
if errorlevel 1 (
  echo Check Python 3.9+ and Codex CLI.
  pause
  exit /b 1
)
