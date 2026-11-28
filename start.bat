@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv (
    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
)
if not exist .env (
    copy .env.example .env >nul
    echo Впиши BOT_TOKEN в файл .env и запусти снова
    notepad .env
    exit /b
)
.venv\Scripts\python -m musicbot
pause
