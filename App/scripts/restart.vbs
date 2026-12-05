Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
appDir = fso.GetParentFolderName(scriptDir)
root = fso.GetParentFolderName(appDir)
instance = root & "\data\instance.json"

' Give the caller time to remove the temporary tool entry before we restart.
WScript.Sleep 1500

If fso.FileExists(instance) Then
  Set f = fso.OpenTextFile(instance, 1)
  text = f.ReadAll
  f.Close
  Set re = New RegExp
  re.Pattern = """pid"":\s*(\d+)"
  Set m = re.Execute(text)
  If m.Count > 0 Then
    pid = m(0).SubMatches(0)
    Set sh = CreateObject("WScript.Shell")
    ' No /T here: this script itself is a child of the app, and /T would kill
    ' it before it can relaunch.  /api/restart already stopped the native
    ' WebView2 helper, so no orphan holds the data folder.
    sh.Run "taskkill /F /PID " & pid, 0, True
  End If
End If

WScript.Sleep 800
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & root & "\App\scripts\close-toolbox-window.ps1""", 0, True
WScript.Sleep 500
sh.CurrentDirectory = root
sh.Run """" & root & "\runtime\python3\pythonw.exe"" """ & root & "\App\app.py""", 0, False
