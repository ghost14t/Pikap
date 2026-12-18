; Pikap - Inno Setup Kurulum Sihirbazı Betiği
; Derlemek için Inno Setup Compiler (ISCC.exe) ile açıp Compile'a basın.

#define MyAppName "Pikap"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Pikap Audio"
#define MyAppExeName "Pikap.exe"

[Setup]
AppId={{8F4C2A1B-9E34-4D7A-B102-9D6E8A2F7741}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=installer_out
OutputBaseFilename=Pikap_Setup_2.0.0
SetupIconFile=pikap.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequired=lowest

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "associateaudio"; Description: "Ses dosyalarını (.mp3, .flac, .m4a, .wav, .ogg) Pikap ile ilişkilendir"; GroupDescription: "Dosya İlişkilendirme:"

[Files]
Source: "Pikap.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "styles.qss"; DestDir: "{app}"; Flags: ignoreversion
Source: "styles_light.qss"; DestDir: "{app}"; Flags: ignoreversion
Source: "pikap.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\pikap.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\pikap.ico"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\Pikap.AudioFile"; ValueType: string; ValueName: ""; ValueData: "Pikap Ses Dosyası"; Flags: uninsdeletekey; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\Pikap.AudioFile\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\Pikap.AudioFile\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.mp3"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.flac"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.m4a"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.wav"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.ogg"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.opus"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio
Root: HKA; Subkey: "Software\Classes\.aac"; ValueType: string; ValueName: ""; ValueData: "Pikap.AudioFile"; Flags: uninsdeletevalue; Tasks: associateaudio

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
