; Instalátor SC Telemetry (Inno Setup 6). Sestavuje build.ps1 – verzi předává parametrem /DAppVer=…
#ifndef AppVer
  #define AppVer "0.0.0"
#endif
#define AppName "SC Telemetry"
#define AppExe "SC Telemetry.exe"

[Setup]
AppId={{6A0F2C4E-7D1B-4C55-9B7E-3E1A8C2F5D90}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=SC Telemetry (fanouškovský projekt)
; instalace jen pro aktuálního uživatele – bez práv správce
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\dist
OutputBaseFilename=SC-Telemetry-Setup-{#AppVer}
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; proměnná prostředí pro RSI Launcher -> dát vědět ostatním programům
ChangesEnvironment=yes
; při aktualizaci ukončit běžící aplikaci
CloseApplications=force
RestartApplications=no

[Languages]
Name: "cs"; MessagesFile: "compiler:Languages\Czech.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
cs.TaskAutostart=Spouštět SC Telemetry po přihlášení do Windows
en.TaskAutostart=Start SC Telemetry when I sign in to Windows
cs.TaskTelemetry=Proměnná GRPC_CLIENT_SERVER_ENABLED (pro starší verze hry 4.x)
en.TaskTelemetry=GRPC_CLIENT_SERVER_ENABLED variable (for older game versions 4.x)
cs.RunApp=Spustit SC Telemetry
en.RunApp=Launch SC Telemetry
cs.DeleteData=Smazat i nasbíraná data (historie zůstatku, transakce, TDD, zálohy)?%n%n%1%n%nPokud budeš aplikaci ještě někdy používat, zvol Ne – data zůstanou a nová instalace na ně naváže.
en.DeleteData=Also delete the collected data (balance history, transactions, TDD, backups)?%n%n%1%n%nIf you might use the app again, choose No – the data stays and a new install will pick it up.

[Messages]
cs.FinishedLabel=SC Telemetry je nainstalovaná a běží na pozadí (ikona v liště u hodin).%n%nDŮLEŽITÉ (Star Citizen 5.0+): ve hře zapni Options → Comms, FOIP, VR & Head Tracking → Game Telemetry. Heslo si aplikace načte sama; kdyby ne, ukáže žlutý pruh, kam ho vložit.
en.FinishedLabel=SC Telemetry is installed and runs in the background (tray icon).%n%nIMPORTANT (Star Citizen 5.0+): in the game turn on Options → Comms, FOIP, VR & Head Tracking → Game Telemetry. The app reads the passphrase by itself; if not, a yellow bar shows where to paste it.

[Tasks]
Name: "autostart"; Description: "{cm:TaskAutostart}"
Name: "telemetry"; Description: "{cm:TaskTelemetry}"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs

[InstallDelete]
; čistá aktualizace knihoven (uživatelská data jsou jinde – %LOCALAPPDATA%\SC Telemetry)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: autostart

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: string; ValueName: "GRPC_CLIENT_SERVER_ENABLED"; ValueData: "true"; Tasks: telemetry; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:RunApp}"; Flags: nowait postinstall

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ""{#AppExe}"""; Flags: runhidden; RunOnceId: "KillApp"
; Nasbíraná data (%LOCALAPPDATA%\SC Telemetry) se mažou jen na výslovný dotaz (výchozí = Ne, tichá odinstalace nemaže).

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\SC Telemetry');
    if DirExists(DataDir) and
       (SuppressibleMsgBox(FmtMessage(CustomMessage('DeleteData'), [DataDir]),
                           mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then
      DelTree(DataDir, True, True, True);
  end;
end;
