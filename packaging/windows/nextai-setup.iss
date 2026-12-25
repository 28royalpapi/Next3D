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

[UninstallRun]
Filename: "{app}\NextAI.RuntimeHost.exe"; Parameters: "--stop"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated
Filename: "{sys}\reg.exe"; Parameters: "delete ""HKCU\Software\Microsoft\Windows\CurrentVersion\Run"" /v ""NextAI Runtime Host"" /f"; Flags: runhidden waituntilterminated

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

    if not FileExists(ScriptPath) then
      RaiseException('NextAI was copied, but its automatic host-integration installer is missing. Setup cannot finish safely.');

    if not Exec(PowerShellPath,
      '-NoProfile -ExecutionPolicy Bypass -File "' + ScriptPath + '"',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      RaiseException('NextAI could not start its automatic host-integration step. Check Windows PowerShell and run the NextAI installer again.');

    if ResultCode <> 0 then
      RaiseException('NextAI host integration failed (exit code ' + IntToStr(ResultCode) + '). Review %LOCALAPPDATA%\NextAI\Logs\connector-install.log and run the installer again after resolving the reported issue.');

    Log('NEXTAI_ZERO_TOUCH_HOST_INTEGRATION=PASS');
    if not WizardSilent then
      MsgBox(
        'NextAI setup and automatic host detection are complete.' + #13#10 + #13#10 +
        'Supported AutoCAD (2015–2027), Revit (2014–2027), FreeCAD and BIMCraft integrations were checked against the applications installed on this PC.' + #13#10 + #13#10 +
        'Open your CAD/BIM application to use its installed NextAI integration. Connector details are recorded in %LOCALAPPDATA%\NextAI\Logs\connector-install.log.',
        mbInformation, MB_OK);
  end;
end;
