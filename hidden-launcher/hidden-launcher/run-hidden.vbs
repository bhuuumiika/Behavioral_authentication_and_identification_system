' ============================================================
' Runs the backend and the Electron shell completely hidden —
' no console window, nothing in the taskbar. This is what you
' put a shortcut to in shell:startup, NOT the .bat files
' directly (a .bat, even with "start /min", still flashes a
' window briefly; a .vbs launched with window style 0 does not).
'
' EDIT THE TWO PATHS BELOW to match where you put the .bat files.
' ============================================================

Set objShell = CreateObject("WScript.Shell")

backendBat = "C:\Users\user\OneDrive\Desktop\final_vt_project\hidden-launcher\hidden-launcher\start-behavioral-auth.bat"
shellBat   = "C:\Users\user\OneDrive\Desktop\final_vt_project\hidden-launcher\hidden-launcher\start-shell.bat"

' Start the backend hidden, don't wait for it to finish (it never does).
objShell.Run """" & backendBat & """", 0, False

' Give the backend a few seconds to actually be listening.
WScript.Sleep 6000

' Start the Electron shell hidden too.
objShell.Run """" & shellBat & """", 0, False
