Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
appDir = fso.GetParentFolderName(scriptDir)
root = fso.GetParentFolderName(appDir)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = root
sh.Run """" & root & "\runtime\python3\pythonw.exe"" """ & root & "\App\app.py"" --dev --port 61999", 0, False
