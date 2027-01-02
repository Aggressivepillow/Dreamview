; Installs for the current Windows user only, so it needs no administrator. Build: ISCC /DAppVersion=1.2.3 installer\dreamview.iss
; Settings and the passphrase are in %LOCALAPPDATA%\Dreamview. Nothing here touches them, on update or removal.
#ifndef AppVersion
  #error Give the version with /DAppVersion=
#endif

[Setup]
AppId={{6C0E1B52-6B0B-4B7B-9F0C-5B0B1B1D7A35}
AppName=Dreamview
AppVersion={#AppVersion}
AppVerName=Dreamview {#AppVersion}
AppPublisher=Dreamview
AppPublisherURL=https://github.com/Aggressivepillow/Dreamview
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Dreamview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
WizardStyle=modern
SetupIconFile=..\dreamview\icon.ico
UninstallDisplayIcon={app}\Dreamview.exe
OutputDir=..\dist
OutputBaseFilename=Dreamview-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=no

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\pc-engine"

[Files]
Source: "..\dist\Dreamview\*"; DestDir: "{app}"; Excludes: "\pc-engine\uninstall.bat,\pc-engine\tools\startup_task.ps1"; Flags: ignoreversion recursesubdirs createallsubdirs
; The PC engine stays installed when Dreamview is removed, so what removes it stays too.
Source: "..\dist\Dreamview\pc-engine\uninstall.bat"; DestDir: "{app}\pc-engine"; Flags: ignoreversion uninsneveruninstall
Source: "..\dist\Dreamview\pc-engine\tools\startup_task.ps1"; DestDir: "{app}\pc-engine\tools"; Flags: ignoreversion uninsneveruninstall

[Icons]
Name: "{autoprograms}\Dreamview"; Filename: "{app}\Dreamview.exe"
Name: "{autodesktop}\Dreamview"; Filename: "{app}\Dreamview.exe"; Tasks: desktopicon

; Dreamview writes this value itself (startup.py); here it is only removed with the program.
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Dreamview"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\Dreamview.exe"; Description: "Open Dreamview"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Dreamview.exe"; Flags: nowait skipifnotsilent; Check: Updating

[Code]
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

{ The app holds this mutex while it is open (window.py). Wait for it to close, then ask. }
function Closed(Quiet: Boolean): Boolean;
var
  Waited: Integer;
begin
  Result := False;
  repeat
    Waited := 0;
    while CheckForMutexes('Dreamview-running') and (Waited < 20000) and (Quiet or (Waited < 1000)) do
    begin
      Sleep(200);
      Waited := Waited + 200;
    end;
    if not CheckForMutexes('Dreamview-running') then
    begin
      Result := True;
      Exit;
    end;
    if Quiet then
      Exit;
  until MsgBox('Dreamview is open. Right-click its icon next to the clock, choose Quit, then press Retry.', mbError, MB_RETRYCANCEL) = IDCANCEL;
end;

function InitializeSetup: Boolean;
begin
  Result := Closed(WizardSilent);
end;

function InitializeUninstall: Boolean;
begin
  Result := Closed(UninstallSilent);
end;
