' Zamanlanmis gorev "FLOP Agent Server" icin: sunucuyu penceresiz baslatir.
' 8787 zaten aciksa hicbir sey yapmaz (tek kopya). pythonw yeni PC'de acilmadigi icin python.exe gizli calisir.
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
py = dir & "\.venv\Scripts\python.exe"
If Not fso.FileExists(py) Then py = "python.exe"

On Error Resume Next
Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
http.setTimeouts 1000, 1000, 2000, 2000
http.Open "GET", "http://127.0.0.1:8787/api/status", False
http.Send
If Err.Number = 0 Then
  If http.Status = 200 Then WScript.Quit 0
End If
Err.Clear
On Error GoTo 0

shell.CurrentDirectory = dir
shell.Run """" & py & """ """ & dir & "\flop_server.py""", 0, False
