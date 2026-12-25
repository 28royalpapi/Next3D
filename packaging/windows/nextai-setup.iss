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

[Icons]
Name: "{autoprograms}\NextAI"; Filename: "{app}\NextAI.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\NextAI"; Filename: "{app}\NextAI.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; One hidden per-user supervisor is shared by all four native applications.
; It waits while no supported host is open and never starts a remote service.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "NextAI Runtime Host"; ValueType: string; ValueData: """{app}\NextAI.RuntimeHost.exe"" --background"; Tasks: hostintegration; Flags: uninsdeletevalue

[Tasks]
Name: "hostintegration"; Description: "Install NextAI inside detected AutoCAD, Revit, FreeCAD and BIMCraft applications (recommended)"; GroupDescription: "Native CAD/BIM integration:"
Name: "desktopicon"; Description: "Create a NextAI desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Run]
Filename: "{app}\NextAI.RuntimeHost.exe"; Parameters: "--background"; WorkingDir: "{app}"; Tasks: hostintegration; Flags: runhidden nowait skipifsilent

[UninstallRun]
Filename: "{app}\NextAI.RuntimeHost.exe"; Parameters: "--stop"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated

[Code]
procedure ShowNextAISetupMessage(const MessageText: String);
begin
  if WizardSilent then
  begin
    Log(MessageText);
  end
  else
  begin
    MsgBox(MessageText, mbInformation, MB_OK);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  ScriptPath: String;
  PowerShellPath: String;
begin
  if CurStep = ssPostInstall then
  begin
    if not WizardIsTaskSelected('hostintegration') then
    begin
      ShowNextAISetupMessage('NextAI was installed without changing any CAD/BIM application. You can enable native connectors later from NextAI > Install connectors.');
    end
    else
    begin
      ScriptPath := ExpandConstant('{app}\Install-NextAI-Connectors.ps1');
      PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
      if not FileExists(ScriptPath) then
      begin
        ShowNextAISetupMessage('NextAI was installed, but the automatic connector installer is missing. Use NextAI Setup > Repair.');
      end
      else if not Exec(PowerShellPath, '-NoProfile -ExecutionPolicy Bypass -File "' + ScriptPath + '"', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      begin
        ShowNextAISetupMessage('NextAI was installed, but automatic connector setup could not start. Use NextAI Setup > Repair.');
      end
      else if ResultCode <> 0 then
      begin
        ShowNextAISetupMessage('NextAI was installed, but connector setup reported a problem. Use NextAI Setup > Repair. Exit code: ' + IntToStr(ResultCode) + '.');
      end
      else
      begin
        ShowNextAISetupMessage('NextAI is installed in your detected CAD/BIM applications. Open AutoCAD, Revit, FreeCAD or BIMCraft and the NextAI assistant will appear inside the application. You do not need to open a separate NextAI window.');
      end;
    end;
  end;
end;
