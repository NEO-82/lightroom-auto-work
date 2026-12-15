[Setup]
AppId=LightroomAIEditor
AppName=Lightroom AI Editor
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
Name: "{userdesktop}\Lightroom AI Editor"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"""; WorkingDir: "{app}\runtime"
Name: "{userprograms}\Lightroom AI Editor"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"""; WorkingDir: "{app}\runtime"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B -E -s ""{app}\runtime\editor.py"" --probe"; Flags: waituntilterminated
