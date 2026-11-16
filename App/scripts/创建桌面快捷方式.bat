@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
if not exist "runtime\python3\python.exe" (
  echo [!] 未找到 runtime\python3\python.exe，请确认工具箱文件夹完整。
  pause
  exit /b 1
)
"runtime\python3\python.exe" "App\scripts\create_shortcut.py"
if errorlevel 1 pause
