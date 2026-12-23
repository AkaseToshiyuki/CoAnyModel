@echo off
call "%~dp0run-python.cmd" plugins\coanymodel\scripts\resume_external.py
if errorlevel 1 pause
