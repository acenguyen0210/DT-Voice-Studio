; By folder: a path that mixes / and \ does not compile on Windows.
!addincludedir "${__FILEDIR__}"
!include "keep-user-files.nsh"

; Bound silent PATH helpers. A settings broadcast can wait on each open window.
!macro customInstall
  ${If} ${FileExists} "$INSTDIR\resources\cli\path.ps1"
    StrCpy $0 "User"
    ${If} $installMode == "all"
      StrCpy $0 "Machine"
    ${EndIf}
    nsExec::ExecToLog /TIMEOUT=30000 '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\resources\cli\path.ps1" -Action Install -Scope $0'
    Pop $0
    ${If} $0 == "timeout"
      MessageBox MB_OK|MB_ICONEXCLAMATION "DT Voice Studio was installed, but setup could not confirm the PATH update in time. Open Environment Variables and add $INSTDIR\resources\cli to PATH only if missing. Sign out and back in to refresh PATH." /SD IDOK
    ${ElseIf} $0 != 0
      ; /SD IDOK: a silent (/S) install must never wait on a dialog.
      MessageBox MB_OK|MB_ICONEXCLAMATION "DT Voice Studio was installed, but its terminal command could not be added to PATH. Add $INSTDIR\resources\cli to PATH manually." /SD IDOK
    ${EndIf}
  ${EndIf}
!macroend

!macro customUnInstall
  ; An update runs the old uninstaller first; if the update then rolls back, the
  ; restored files must still be on PATH. The new install re-adds the entry.
  ${IfNot} ${isUpdated}
    ${If} ${FileExists} "$INSTDIR\resources\cli\path.ps1"
      StrCpy $0 "User"
      ${If} $installMode == "all"
        StrCpy $0 "Machine"
      ${EndIf}
      nsExec::ExecToLog /TIMEOUT=30000 '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\resources\cli\path.ps1" -Action Uninstall -Scope $0'
      Pop $0
      ${If} $0 != 0
        MessageBox MB_OK|MB_ICONEXCLAMATION "Setup could not confirm removal of $INSTDIR\resources\cli from PATH. In Environment Variables, remove that entry if present." /SD IDOK
      ${EndIf}
    ${EndIf}
    ; Downloaded runtime and models are not user data, but they are gigabytes
    ; (#3911). Ask, default No (also for a silent /S uninstall). Voices and
    ; projects live in user data folders and are never touched here.
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete DT Voice Studio's downloaded runtime and models to free disk space?$\r$\n$\r$\nThis removes $APPDATA\DT Voice Studio\runtime and $LOCALAPPDATA\OmniVoice\hf_cache. Your voices and projects are kept.$\r$\n$\r$\nChoose No to keep them (for example, to reinstall without downloading again)." /SD IDNO IDNO voicestudio_keep_downloads
      ClearErrors
      RMDir /r "$APPDATA\DT Voice Studio\runtime"
      ${If} ${Errors}
        MessageBox MB_OK|MB_ICONEXCLAMATION "Some files in $APPDATA\DT Voice Studio\runtime could not be removed. Delete that folder manually to free the space." /SD IDOK
      ${EndIf}
      ClearErrors
      RMDir /r "$LOCALAPPDATA\OmniVoice\hf_cache"
      ${If} ${Errors}
        MessageBox MB_OK|MB_ICONEXCLAMATION "Some files in $LOCALAPPDATA\OmniVoice\hf_cache could not be removed. Delete that folder manually to free the space." /SD IDOK
      ${EndIf}
    voicestudio_keep_downloads:
  ${EndIf}
!macroend
