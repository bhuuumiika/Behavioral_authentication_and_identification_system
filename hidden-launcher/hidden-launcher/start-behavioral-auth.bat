@echo off
REM ============================================================
REM Behavioral Auth System — full startup launcher (LOGGED, no
REM visible console). Meant to be run via run-hidden.vbs, not
REM double-clicked directly (double-clicking this .bat itself
REM will still flash a window — that's expected, see README
REM note below).
REM
REM EDIT THE THREE PATHS BELOW to match your machine.
REM ============================================================

set BACKEND_DIR=C:\Users\user\OneDrive\Desktop\final_vt_project\behavioral-auth-system-full-backend\backend
set SHELL_DIR=C:\Users\user\OneDrive\Desktop\final_vt_project\behavioral-auth-electron-shell
set LOG_DIR=%~dp0logs

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo Starting backend (logged to %LOG_DIR%\backend.log)...
cmd /c "call conda activate behavioral && cd /d "%BACKEND_DIR%" && uvicorn app.api.main:app >> "%LOG_DIR%\backend.log" 2>&1"

REM NOTE: the line above runs synchronously and would block forever
REM (uvicorn never exits) — see run-hidden.vbs, which starts THIS
REM whole .bat as one hidden background process instead of waiting
REM on it. Do not add "start" calls here; that's what caused the
REM separate visible console windows before.
