; Inno Setup: the Windows installer of Texture Pack Merger (built by build.ps1 in CI).
; Installs for the person who runs it, so Windows doesn't ask for an administrator.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#ifdef Arm64
  #define Arch "arm64"
  #define Suffix "-windows-arm64-setup"
#else
  #define Arch "x64compatible"
  #define Suffix "-windows-setup"
#endif

[Setup]
AppId={{9B96B495-8B45-50BD-8308-8F109B413F26}
AppName=Texture Pack Merger
AppVersion={#AppVersion}
AppPublisher=MC OS
AppPublisherURL=https://github.com/MCOperatingSystem/texture-pack-merger
DefaultDirName={autopf}\Texture Pack Merger
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\..\out
OutputBaseFilename=texture-pack-merger-{#AppVersion}{#Suffix}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed={#Arch}
ArchitecturesInstallIn64BitMode={#Arch}
PrivilegesRequired=lowest
WizardStyle=modern
UninstallDisplayName=Texture Pack Merger
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put Texture Pack Merger on the desktop"; Flags: unchecked

[InstallDelete]
; an update must not leave the older version's files behind
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\Texture Pack Merger\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Texture Pack Merger"; Filename: "{app}\Texture Pack Merger.exe"
Name: "{autodesktop}\Texture Pack Merger"; Filename: "{app}\Texture Pack Merger.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Texture Pack Merger.exe"; Description: "Open Texture Pack Merger"; Flags: nowait postinstall skipifsilent
