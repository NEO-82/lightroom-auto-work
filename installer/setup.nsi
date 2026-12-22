Unicode True
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
Name "Lightroom AI Editor 0.2.0"
OutFile "..\dist\Lightroom_AI_Editor_v0.2.0_Windows_x64_Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\LightroomAIEditor"
RequestExecutionLevel user
SetCompressor zlib
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\LightroomAIEditor"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Korean"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Windows 10 / 11 x64"
    Abort
  ${EndIf}
FunctionEnd

Section
  SetOutPath "$INSTDIR\runtime"
  File /r "..\build\runtime\*"
  CreateShortcut "$DESKTOP\Lightroom AI Editor.lnk" "$INSTDIR\runtime\pythonw.exe" '-B -E -s "$INSTDIR\runtime\editor.py"'
  CreateShortcut "$SMPROGRAMS\Lightroom AI Editor.lnk" "$INSTDIR\runtime\pythonw.exe" '-B -E -s "$INSTDIR\runtime\editor.py"'
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Lightroom AI Editor"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "0.2.0"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  ExecWait '"$INSTDIR\runtime\pythonw.exe" -B -E -s "$INSTDIR\runtime\editor.py" --probe' $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION "실행 환경 검사 실패. Windows 업데이트 및 Microsoft VC++ 2015–2022 x64 런타임을 확인하세요." /SD IDOK
  ${EndIf}
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\Lightroom AI Editor.lnk"
  Delete "$SMPROGRAMS\Lightroom AI Editor.lnk"
  DeleteRegKey HKCU "${KEY}"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

