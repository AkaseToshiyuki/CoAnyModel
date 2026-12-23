@echo off
setlocal
cd /d "%~dp0"
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%PY%" goto bundled
where py.exe >nul 2>nul
if errorlevel 1 goto standard
py.exe -3 -X utf8 -I -B "%~dp0%~1"
exit /b %errorlevel%
:bundled
"%PY%" -X utf8 -I -B "%~dp0%~1"
exit /b %errorlevel%
:standard
python.exe -X utf8 -I -B "%~dp0%~1"
exit /b %errorlevel%
