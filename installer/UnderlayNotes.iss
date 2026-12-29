; Underlay Notes installer (Inno Setup 6). build.bat compiles this after building the exe:
;   ISCC.exe /DMyAppVersion=2.0.0 installer\UnderlayNotes.iss
; and, when a code signing certificate is set up, also passes /DSIGN and a "signtool" command.
;
; - Installs for the current Windows user only (no administrator needed), in
;   %LOCALAPPDATA%\Programs\Underlay Notes, with a Start menu entry.
; - Notes are NOT in the program folder (they live in %APPDATA%\UnderlayNotes), so installing,
;   updating and uninstalling never touch them. Uninstalling asks whether to delete them too
;   (default: No).
; - Updates from inside the app run this quietly with /UPDATE=1: it waits for the app to close,
;   replaces it, and starts it again.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#define MyAppName "Underlay Notes"
#define MyAppExe "UnderlayNotes.exe"

[Setup]
; never change AppId: it is how Windows (and the app's updater) recognise this program
AppId={{8F2A6C1E-4B7D-4C1E-9E3A-2D5B7F9A1C42}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Entropical
AppPublisherURL=https://entropical86.github.io/underlay-notes/
AppSupportURL=https://github.com/entropical86/underlay-notes/issues
AppUpdatesURL=https://github.com/entropical86/underlay-notes/releases
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=UnderlayNotes-Setup-{#MyAppVersion}
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=no
#ifdef SIGN
SignTool=signtool
SignedUninstaller=yes
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
en.CloseAppFirst=Underlay Notes is running. Close it first: right-click its yellow icon next to the clock and choose Quit. Then click Retry.
nl.CloseAppFirst=Underlay Notes draait nog. Sluit het eerst: klik met de rechtermuisknop op het gele pictogram naast de klok en kies Afsluiten. Klik daarna op Opnieuw.
fr.CloseAppFirst=Underlay Notes est ouvert. Fermez-le d'abord : clic droit sur son icône jaune près de l'horloge, puis Quitter. Cliquez ensuite sur Réessayer.
de.CloseAppFirst=Underlay Notes läuft noch. Beenden Sie es zuerst: Rechtsklick auf das gelbe Symbol neben der Uhr und Beenden wählen. Klicken Sie dann auf Wiederholen.
en.DeleteNotes=Also delete your notes and settings?%n%n%1%n%nChoose No to keep them (for example to install Underlay Notes again later).
nl.DeleteNotes=Ook uw notities en instellingen verwijderen?%n%n%1%n%nKies Nee om ze te bewaren (bijvoorbeeld om Underlay Notes later opnieuw te installeren).
fr.DeleteNotes=Supprimer aussi vos notes et réglages ?%n%n%1%n%nChoisissez Non pour les garder (par exemple pour réinstaller Underlay Notes plus tard).
de.DeleteNotes=Auch Ihre Notizen und Einstellungen löschen?%n%n%1%n%nWählen Sie Nein, um sie zu behalten (zum Beispiel, um Underlay Notes später wieder zu installieren).

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; "Start with Windows" is switched on and off by the app itself; uninstalling removes it
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "UnderlayNotes"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall

[Code]
const
  RunningMutex = 'UnderlayNotesRunning';

function SetEnvironmentVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall setuponly';

function AppRunning(): Boolean;
begin
  Result := CheckForMutexes(RunningMutex);
end;

{ The app quits right after starting an update; give it up to Seconds to be gone. }
function WaitForAppToClose(Seconds: Integer): Boolean;
var
  I: Integer;
begin
  I := 0;
  while AppRunning() and (I < Seconds * 2) do
  begin
    Sleep(500);
    I := I + 1;
  end;
  Result := not AppRunning();
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  { Versions up to 2.2.1 hand us the name of their temporary folder, which is gone once they quit.
    This makes the app we start at the end unpack its own files instead of looking there. }
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  if ExpandConstant('{param:UPDATE|0}') = '1' then
    WaitForAppToClose(30);
  while AppRunning() do
  begin
    if WizardSilent() then
    begin
      Result := False;   { never replace the program while it runs }
      Exit;
    end;
    if MsgBox(CustomMessage('CloseAppFirst'), mbInformation, MB_RETRYCANCEL) = IDCANCEL then
    begin
      Result := False;
      Exit;
    end;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  while AppRunning() do
  begin
    if UninstallSilent() then
    begin
      Result := False;
      Exit;
    end;
    if MsgBox(CustomMessage('CloseAppFirst'), mbInformation, MB_RETRYCANCEL) = IDCANCEL then
    begin
      Result := False;
      Exit;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir, LocalDir: String;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent() then
    Exit;
  DataDir := ExpandConstant('{userappdata}\UnderlayNotes');
  LocalDir := ExpandConstant('{localappdata}\UnderlayNotes');
  if not DirExists(DataDir) then
    Exit;
  if MsgBox(FmtMessage(CustomMessage('DeleteNotes'), [DataDir]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
  begin
    DelTree(DataDir, True, True, True);
    if DirExists(LocalDir) then
      DelTree(LocalDir, True, True, True);
  end;
end;
