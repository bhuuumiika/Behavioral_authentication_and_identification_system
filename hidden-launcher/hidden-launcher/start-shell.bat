@echo off
set SHELL_DIR=C:\Users\user\OneDrive\Desktop\final_vt_project\behavioral-auth-electron-shell
set LOG_DIR=%~dp0logs
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

cd /d "%SHELL_DIR%"
call npm start >> "%LOG_DIR%\shell.log" 2>&1
