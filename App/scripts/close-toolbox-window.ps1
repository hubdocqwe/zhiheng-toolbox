$ErrorActionPreference = "SilentlyContinue"
Get-Process msedge | Where-Object { $_.MainWindowTitle -like "*ZHSS Toolbox*" } | Stop-Process -Force
