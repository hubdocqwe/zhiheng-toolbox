@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "runtime\python3\pythonw.exe" (
  echo [!] 未找到 runtime\python3\pythonw.exe，请确认工具箱文件夹完整（包含 runtime）。
  pause
  exit /b 1
)
start "" "runtime\python3\pythonw.exe" "App\app.py"
exit /b 0
