[Setup]
AppId=LightroomAIEditor
AppName=강남스냅 AI Lightroom Editor by 정광
SetupIconFile=..\build\runtime\gangnamsnap.ico
UninstallDisplayIcon={app}\runtime\gangnamsnap.ico
AppVersion={#ReleaseVersion}
DefaultDirName={localappdata}\Programs\LightroomAIEditor
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=..\dist
OutputBaseFilename=Lightroom_AI_Editor_v{#ReleaseVersion}_Windows_x64_Setup
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
DisableDirPage=yes
WizardStyle=modern

[Files]
Source: "..\build\runtime\*"; DestDir: "{app}\runtime"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userdesktop}\강남스냅 AI Lightroom Editor by 정광"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"""; WorkingDir: "{app}\runtime"; IconFilename: "{app}\runtime\gangnamsnap.ico"; AppUserModelID: "GangnamSnap.AILightroomEditor"
Name: "{userprograms}\강남스냅 AI Lightroom Editor by 정광"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"""; WorkingDir: "{app}\runtime"; IconFilename: "{app}\runtime\gangnamsnap.ico"; AppUserModelID: "GangnamSnap.AILightroomEditor"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"" --probe"; Flags: waituntilterminated

