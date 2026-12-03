Option Explicit
Dim shell, fso, root, pythonw, app, command
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = root & "\.venv\Scripts\pythonw.exe"
app = root & "\app.py"
If Not fso.FileExists(pythonw) Then
  MsgBox "Python runtime is missing. Run Install.cmd first.", vbExclamation, "OW AutoCut"
  WScript.Quit 1
End If
shell.CurrentDirectory = root
command = Chr(34) & pythonw & Chr(34) & " " & Chr(34) & app & Chr(34)
shell.Run command, 0, False
