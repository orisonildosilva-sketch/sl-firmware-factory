#define MyAppName "SL Firmware Factory"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Sem Limite Telecom"
#define MyAppExeName "SLFirmwareFactory.exe"

[Setup]
AppId={{B91E3D6B-2A8D-4B70-9A3B-91F0B4A7D102}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Sem Limite Telecom\SL Firmware Factory
DefaultGroupName={#MyAppName}
OutputDir=..\dist-installer
OutputBaseFilename=SL_Firmware_Factory_Setup_Windows
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64
PrivilegesRequired=lowest
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}

[Files]
Source: "..\dist\SLFirmwareFactory\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir {#MyAppName}"; Flags: postinstall nowait skipifsilent
