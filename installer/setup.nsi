Unicode True
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
Name "강남스냅 AI Lightroom Editor by 정광 0.3.3"
Icon "..\build\runtime\gangnamsnap.ico"
UninstallIcon "..\build\runtime\gangnamsnap.ico"
OutFile "..\dist\Lightroom_AI_Editor_v0.3.3_Windows_x64_Setup.exe"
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
  CreateShortcut "$DESKTOP\강남스냅 AI Lightroom Editor by 정광.lnk" "$INSTDIR\runtime\pythonw.exe" '-B -E -s "$INSTDIR\runtime\editor.py"' "$INSTDIR\runtime\gangnamsnap.ico" 0
  CreateShortcut "$SMPROGRAMS\강남스냅 AI Lightroom Editor by 정광.lnk" "$INSTDIR\runtime\pythonw.exe" '-B -E -s "$INSTDIR\runtime\editor.py"' "$INSTDIR\runtime\gangnamsnap.ico" 0
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "강남스냅 AI Lightroom Editor by 정광"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "0.3.3"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  ExecWait '"$INSTDIR\runtime\pythonw.exe" -B -E -s "$INSTDIR\runtime\editor.py" --probe' $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION "실행 환경 검사 실패. Windows 업데이트 및 Microsoft VC++ 2015–2022 x64 런타임을 확인하세요." /SD IDOK
  ${EndIf}
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\강남스냅 AI Lightroom Editor by 정광.lnk"
  Delete "$SMPROGRAMS\강남스냅 AI Lightroom Editor by 정광.lnk"
  DeleteRegKey HKCU "${KEY}"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

