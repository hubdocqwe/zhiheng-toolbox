Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
appDir = fso.GetParentFolderName(scriptDir)
root = fso.GetParentFolderName(appDir)
python = root & "\runtime\python3\python.exe"
script = scriptDir & "\make_migration.py"
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = root
cmd = "cmd.exe /k ""chcp 65001 >nul && set PYTHONUTF8=1 && " & Chr(34) & python & Chr(34) & " " & Chr(34) & script & Chr(34)
sh.Run cmd, 1, False
