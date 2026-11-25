; Inno Setup 6 script untuk YT Clipper (Windows 10/11 x64).
;
; Biasanya dipanggil oleh scripts\build_windows.ps1:
;   ISCC.exe /DAppVersion=0.1.0 packaging\installer.iss
; Input : dist\YTClipper\  (hasil PyInstaller)
; Output: dist\installer\YTClipper-Setup-<versi>.exe

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "YT Clipper"
#define AppExe "YTClipper.exe"
#define AppDataName "YTClipper"
#define SourceDir "..\dist\YTClipper"
; Terjemahan Indonesia (tidak resmi, tidak dibundel Inno Setup) dipakai kalau file-nya ada.
#define HaveIndonesian FileExists(AddBackslash(SourcePath) + "Indonesian.isl")

[Setup]
; AppId jangan diubah setelah rilis pertama (dipakai untuk upgrade & uninstall).
AppId={{8C1F3B2A-5E4D-4A7B-9C61-2D7E0F4B9A13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=YT Clipper
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist\installer
OutputBaseFilename=YTClipper-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
; Kompresor dijalankan sebagai proses terpisah (64-bit di Windows x64). ISCC sendiri 32-bit, dan
; kamus ultra64 x beberapa thread melebihi ruang alamatnya ("Out of memory").
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=2
WizardStyle=modern
; Tolak install/uninstall saat aplikasi masih berjalan (mutex dibuat di app/main.py).
AppMutex=YTClipperAppMutex
CloseApplications=yes
RestartApplications=no

[Languages]
#if HaveIndonesian
Name: "indonesian"; MessagesFile: "Indonesian.isl"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.WebView2Installing=Installing Microsoft Edge WebView2 Runtime...
english.WebView2Failed=Microsoft Edge WebView2 Runtime could not be installed automatically:%n%n%1%n%nYT Clipper needs it to run. You can install it later from https://go.microsoft.com/fwlink/p/?LinkId=2124703
english.RemoveUserData=Also delete YT Clipper data (download cache, logs, and settings)?%n%nClips in your output folder will NOT be deleted.
#if HaveIndonesian
indonesian.WebView2Installing=Memasang Microsoft Edge WebView2 Runtime...
indonesian.WebView2Failed=Microsoft Edge WebView2 Runtime tidak bisa dipasang otomatis:%n%n%1%n%nYT Clipper membutuhkan komponen ini. Anda bisa memasangnya nanti dari https://go.microsoft.com/fwlink/p/?LinkId=2124703
indonesian.RemoveUserData=Hapus juga data YT Clipper (cache unduhan, log, dan pengaturan)?%n%nKlip di folder output TIDAK akan dihapus.
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Saat upgrade, buang file lama dari versi sebelumnya supaya tidak tercampur.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; runasoriginaluser: jangan jalankan aplikasi sebagai admin.
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
const
  WebView2ClientKey = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Bootstrapper = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

function WebView2VersionAt(RootKey: Integer; SubKey: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(RootKey, SubKey, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function IsWebView2Installed: Boolean;
begin
  Result := WebView2VersionAt(HKLM, 'SOFTWARE\WOW6432Node\' + WebView2ClientKey)
         or WebView2VersionAt(HKLM, 'SOFTWARE\' + WebView2ClientKey)
         or WebView2VersionAt(HKCU, 'Software\' + WebView2ClientKey);
end;

{ Jalan di semua mode (termasuk /SILENT): pasang WebView2 kalau belum ada. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Setup: String;
begin
  Result := '';
  if IsWebView2Installed then
    Exit;
  Log('WebView2 Runtime belum ada; mengunduh bootstrapper.');
  WizardForm.StatusLabel.Caption := CustomMessage('WebView2Installing');
  try
    DownloadTemporaryFile(WebView2Bootstrapper, 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Setup := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
    if not Exec(Setup, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      RaiseException(SysErrorMessage(ResultCode));
    Log(Format('WebView2 bootstrapper selesai, kode %d.', [ResultCode]));
    if not IsWebView2Installed then
      RaiseException(Format('exit code %d', [ResultCode]));
  except
    { Jangan batalkan instalasi; aplikasi akan memberi tahu user saat dibuka. }
    SuppressibleMsgBox(FmtMessage(CustomMessage('WebView2Failed'), [GetExceptionMessage]),
                       mbError, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  DataDir := ExpandConstant('{localappdata}\{#AppDataName}');
  if DirExists(DataDir) then
    if SuppressibleMsgBox(CustomMessage('RemoveUserData'), mbConfirmation,
                          MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(DataDir, True, True, True);
end;
