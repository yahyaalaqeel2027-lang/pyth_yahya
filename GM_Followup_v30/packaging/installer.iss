; Inno Setup 6.3+
#define AppName "متابعة التوجيهات"
#define AppVersion "30.0"

[Setup]
AppId={{7C1B5E0A-4D2F-4B8E-9A61-3F5D8C2E9B14}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\GMFollowup
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=output
OutputBaseFilename=GMFollowup_Setup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\GMFollowup.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
#if FileExists(CompilerPath + "Languages\Arabic.isl")
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; remove old program files before an upgrade (user data is stored elsewhere)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\GMFollowup\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "redist\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\GMFollowup.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\GMFollowup.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; Parameters: "/silent /install"; StatusMsg: "WebView2..."; Check: NeedsWebView2; Flags: waituntilterminated
Filename: "{app}\GMFollowup.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  Client = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function NeedsWebView2: Boolean;
begin
  Result := not (HasVersion(HKLM32, 'SOFTWARE\' + Client) or HasVersion(HKCU, 'Software\' + Client));
end;

// pywebview needs .NET Framework 4.6.2 or newer (Release >= 394802)
function InitializeSetup: Boolean;
var
  Release: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM, 'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', Release)
    and (Release >= 394802);
  if not Result then
    SuppressibleMsgBox('يلزم .NET Framework 4.8 على هذا الجهاز. ثبّته (أو حدّث Windows) ثم أعد تشغيل المثبّت.',
      mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssDone) and NeedsWebView2 then
    SuppressibleMsgBox('تعذر تثبيت WebView2 Runtime، ولن يعمل البرنامج دونه. ثبّته يدويًا ثم شغّل البرنامج.',
      mbError, MB_OK, IDOK);
end;
