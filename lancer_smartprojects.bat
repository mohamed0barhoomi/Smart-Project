@echo off
title SmartProjects
cd /d "%~dp0"

set PY=.venv\Scripts\python.exe
if not exist "%PY%" set PY=venv\Scripts\python.exe

echo === 1/3 Installation des dependances ===
"%PY%" -m pip install -r requirements.txt > lancement.log 2>&1
if errorlevel 1 (
  type lancement.log
  echo.
  echo ERREUR pendant pip install. Voir lancement.log
  pause
  exit /b 1
)

echo === 2/3 Migrations de la base ===
"%PY%" manage.py migrate --noinput >> lancement.log 2>&1
if errorlevel 1 (
  type lancement.log
  echo.
  echo ERREUR pendant migrate. Voir lancement.log
  pause
  exit /b 1
)

echo === 3/3 Demarrage du serveur ===
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000/"
"%PY%" manage.py runserver 127.0.0.1:8000 2>&1
pause
