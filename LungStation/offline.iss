#ifndef BuildRoot
#define BuildRoot "..\dist"
#endif
[Setup]
AppId=org.lungstation.offline.1.8
AppName=LungStation Offline 1.8
AppVersion=1.8.1
AppPublisher=LungStation
DefaultDirName={localappdata}\LungStation-1.8
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#BuildRoot}
OutputBaseFilename=LungStation-Offline-1.8.1-x64
SetupIconFile=build\icon.ico
UninstallDisplayIcon={app}\LungStation.exe
Compression=lzma2/fast
LZMANumBlockThreads=5
LZMAUseSeparateProcess=yes
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
UsePreviousAppDir=no
Uninstallable=not IsVerificationInstall
CreateUninstallRegKey=not IsVerificationInstall

[Files]
Source: "{#BuildRoot}\LungStation-Offline-1.8.1-x64\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\LungStation Offline 1.8"; Filename: "{app}\LungStation.exe"; Check: not WizardSilent
Name: "{userdesktop}\LungStation Offline 1.8"; Filename: "{app}\LungStation.exe"; Check: not WizardSilent

[Run]
Filename: "{app}\LungStation.exe"; Description: "Launch LungStation"; Flags: nowait postinstall skipifsilent

[Code]
function IsVerificationInstall: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:VerifyPayload|0}') = '1');
end;
