#define AppName "BinZate"
#define AppVersion "0.4.0"
#define AppPublisher "BinZate"
#define AppExe "BinZate.exe"

[Setup]
AppId={{7EC0C3F5-4BAA-4C4E-B42E-249A36E83AB1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\BinZate
DefaultGroupName=BinZate
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=BinZate-Setup
SetupIconFile=..\backend\assets\binzate.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
Uninstallable=yes

[Tasks]
Name: "startup"; Description: "Start BinZate with Windows (minimized to tray)"; GroupDescription: "Startup:"; Flags: unchecked
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\backend\dist\BinZate\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\BinZate"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\BinZate"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BinZate"; ValueData: """{app}\{#AppExe}"" --minimized"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch BinZate"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--unregister-startup --remove-ca"; Flags: runhidden waituntilterminated; RunOnceId: "BinZateCleanupUserSettings"
