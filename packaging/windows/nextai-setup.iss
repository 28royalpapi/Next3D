#define AppName "NextAI"
#define AppVersion "0.1.0"
#ifndef SourceDir
  #define SourceDir "..\\..\\dist\\NextAI-Windows"
#endif
#ifndef OutputDir
  #define OutputDir "..\\..\\dist"
#endif

[Setup]
AppId={{6D3B4B75-8F56-4B7C-9A8A-2D4B74D5A6F1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Next3D
DefaultDirName={localappdata}\Programs\NextAI
DefaultGroupName=NextAI
UninstallDisplayIcon={app}\NextAI.exe
OutputDir={#OutputDir}
OutputBaseFilename=NextAI-Setup-Windows
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=yes
SetupLogging=yes

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
Root: HKCU; Subkey: "Software\Next3D\NextAI"; ValueName: "InstallDir"; ValueType: string; ValueData: "{app}"; Flags: uninsdeletevalue

[Icons]
Name: "{autoprograms}\NextAI"; Filename: "{app}\NextAI.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\NextAI"; Filename: "{app}\NextAI.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autostartup}\NextAI Runtime"; Filename: "{app}\NextAI.exe"; Parameters: "--runtime-only"; WorkingDir: "{app}"
Name: "{autoprograms}\Beamcraft (BIMCraft)"; Filename: "{app}\Beamcraft\bimcraft.exe"; WorkingDir: "{app}\Beamcraft"; Check: FileExists(ExpandConstant('{app}\Beamcraft\bimcraft.exe'))

[Tasks]
Name: "desktopicon"; Description: "Create a NextAI desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Run]
Filename: "{app}\NextAI.exe"; Description: "Launch NextAI"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  ScriptPath: String;
  PowerShellPath: String;
begin
  if CurStep = ssPostInstall then
  begin
    ScriptPath := ExpandConstant('{app}\Install-NextAI-Connectors.ps1');
    PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    if FileExists(ScriptPath) then
    begin
      if not Exec(PowerShellPath, '-NoProfile -ExecutionPolicy Bypass -File "' + ScriptPath + '"', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      begin
        MsgBox('NextAI was installed, but automatic connector setup could not start. Open NextAI and select Install connectors.', mbInformation, MB_OK);
      end
      else if ResultCode <> 0 then
      begin
        MsgBox('NextAI was installed, but connector setup reported a problem. Open NextAI and select Install connectors to retry. Exit code: ' + IntToStr(ResultCode) + '.', mbInformation, MB_OK);
      end
      else
      begin
        MsgBox('NextAI and the detected connectors have been installed. Restart any CAD/BIM applications that were already open.', mbInformation, MB_OK);
      end;
    end;
  end;
end;
