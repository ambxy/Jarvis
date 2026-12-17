; JARVIS Phase 2 hotkey helper (AutoHotkey v2)
; Ctrl+Alt+J: copy selection → compile via jv --clipboard → leave result on clipboard
;
; Prerequisites:
;   - AutoHotkey v2 installed
;   - `jv` on PATH (pip install -e .)
;   - Optional: `jv --daemon` running, then set useDaemon := true

#Requires AutoHotkey v2.0
#SingleInstance Force

useDaemon := false
jvExe := "jv"

^!j::{
    savedClip := A_Clipboard
    Send "^c"
    if !ClipWait(1) {
        TrayTip "JARVIS", "Nothing selected to copy", "Icon!"
        return
    }
    args := "--clipboard --no-ai"
    if useDaemon
        args .= " --use-daemon"
    try {
        RunWait jvExe " " args, , "Hide"
        TrayTip "JARVIS", "Compiled prompt is on the clipboard", "Iconi"
    } catch as err {
        A_Clipboard := savedClip
        TrayTip "JARVIS", "Compile failed: " err.Message, "Iconx"
    }
}
