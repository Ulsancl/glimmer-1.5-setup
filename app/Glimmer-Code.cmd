@echo off
setlocal
set "PYTHONIOENCODING=utf-8"
for /f "tokens=2 delims=:" %%i in ('chcp') do set "oldpage=%%i"
chcp 65001 >nul
set "python=%~dp0py\python.exe"
if not exist "%python%" set "python=%~dp0..\Mistral-5-Nano-Fast\py\python.exe"
if not exist "%python%" set "python=%~dp0..\Glimmer-Qwen4-벤치마크\venv\Scripts\python.exe"
if not exist "%python%" set "python=python.exe"
if "%~1"=="" goto useCurrent
"%python%" -I -B -X utf8 -u "%~dp0session.py" --project "%~f1"
goto finish
:useCurrent
"%python%" -I -B -X utf8 -u "%~dp0session.py" --project "%CD%"
:finish
set "status=%ERRORLEVEL%"
if defined oldpage chcp %oldpage% >nul
if not "%status%"=="0" pause
exit /b %status%
