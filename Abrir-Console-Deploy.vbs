Option Explicit
Dim shell, fs, root, pythonw, version, candidate, command
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(WScript.ScriptFullName)
pythonw = ""
For Each version In Array("Python314", "Python313", "Python312", "Python311", "Python310")
  candidate = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\" & version & "\pythonw.exe"
  If fs.FileExists(candidate) Then
    pythonw = candidate
    Exit For
  End If
  candidate = shell.ExpandEnvironmentStrings("%ProgramFiles%") & "\" & version & "\pythonw.exe"
  If fs.FileExists(candidate) Then
    pythonw = candidate
    Exit For
  End If
Next
If pythonw = "" Then
  MsgBox "Python com pythonw.exe não encontrado. Instale Python 3 no DEV.", vbExclamation, "SAGRA · Central de releases"
  WScript.Quit 1
End If
command = """" & pythonw & """ """ & root & "\tools\dev-deploy-console\server.py"""
shell.Run command, 0, False
