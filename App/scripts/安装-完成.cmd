@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $root = (Get-Location).Path; $lnk = $ws.CreateShortcut((Join-Path $root '启动工具箱.lnk')); $lnk.TargetPath = (Join-Path $root 'runtime\python3\pythonw.exe'); $lnk.Arguments = '"App\app.py"'; $lnk.WorkingDirectory = $root; $lnk.IconLocation = (Join-Path $root 'App\web\assets\icon-black.ico') + ',0'; $lnk.Save(); $desk = [Environment]::GetFolderPath('Desktop'); $d = $ws.CreateShortcut((Join-Path $desk '智恒工具箱.lnk')); $d.TargetPath = $lnk.TargetPath; $d.Arguments = $lnk.Arguments; $d.WorkingDirectory = $root; $d.IconLocation = $lnk.IconLocation; $d.Save()"
exit
