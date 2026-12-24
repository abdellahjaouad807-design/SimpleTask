@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv
.venv\Scripts\python -m pip install -q -r requirements.txt || goto :erreur
.venv\Scripts\python build.py || goto :erreur
echo Termine : dist\SimpleTask\SimpleTask.exe
if not "%1"=="auto" pause
exit /b 0
:erreur
echo La construction a echoue.
if not "%1"=="auto" pause
exit /b 1
