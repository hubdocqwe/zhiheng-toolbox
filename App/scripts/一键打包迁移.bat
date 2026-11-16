@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
set PYTHONUTF8=1
echo 正在启动打包脚本...
cmd /k ""%~dp0..\..\runtime\python3\python.exe" "%~dp0make_migration.py""
