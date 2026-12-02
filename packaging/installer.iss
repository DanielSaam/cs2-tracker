; Inno-Setup-Skript für den Windows-Installer des CS2-Trackers.
; Bauen (nach PyInstaller):  iscc /DAppVersion=1.0.0 packaging\installer.iss   -> dist\CS2-Tracker-Setup-1.0.0.exe
; Installiert ohne Adminrechte nach %LOCALAPPDATA%\Programs\CS2-Tracker. Die Daten (Datenbank, Replays,
; config.json …) liegen getrennt unter %LOCALAPPDATA%\CS2-Tracker und bleiben bei Update und Deinstallation erhalten.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "CS2-Tracker"
#define AppExe "CS2-Tracker.exe"

[Setup]
; Feste ID: daran erkennt Windows Updates und die Deinstallation. Nie ändern.
AppId={{7E3F37FE-42DA-4193-9C51-E67F76D53A1D}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=DanielSaam
AppPublisherURL=https://github.com/DanielSaam/cs2-tracker
AppUpdatesURL=https://github.com/DanielSaam/cs2-tracker/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
; Läuft der Tracker noch (Live-Server), wird er für das Update geschlossen
CloseApplications=force
RestartApplications=no

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Alte Programmdateien entfernen, damit nach einem Update keine verwaisten Bibliotheken übrig bleiben
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\CS2-Tracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "Demos auswerten und Live-Ansicht öffnen"
Name: "{group}\{#AppName} – Datenordner öffnen"; Filename: "{app}\{#AppExe}"; Parameters: "--data-dir"
Name: "{group}\{#AppName} – Sicherung anlegen"; Filename: "{app}\{#AppExe}"; Parameters: "--backup"
Name: "{group}\{#AppName} – Sicherung zurückspielen"; Filename: "{app}\{#AppExe}"; Parameters: "--restore"
Name: "{group}\{#AppName} deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; Update aus dem Dashboard (stilles Setup mit /relaunch=1): Tracker wieder starten, der offene Browser-Tab lädt neu
Filename: "{app}\{#AppExe}"; Parameters: "--serve --no-open"; Flags: nowait; Check: ShouldRelaunch

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:relaunch|0}') = '1');
end;

[Messages]
german.FinishedLabel=Der CS2-Tracker ist installiert. Deine Daten liegen unter %LOCALAPPDATA%\CS2-Tracker und bleiben auch bei einer Deinstallation erhalten.
