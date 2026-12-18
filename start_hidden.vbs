Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = dir & "\.venv\Scripts\pythonw.exe"
script = dir & "\flop_server.py"

If Not fso.FileExists(pythonw) Then
  pythonw = "pythonw.exe"
End If

' 0 = Penceresiz (gizli) arka plan çalışma, False = beklemeden devam et
shell.CurrentDirectory = dir
shell.Run """" & pythonw & """ """ & script & """", 0, False
WScript.Sleep 1200
shell.Run "http://127.0.0.1:8787"
