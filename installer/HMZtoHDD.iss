; HMZtoHDD Custom Inno Setup 6/7 Script (NT 6.0 Build 2763 Alpha)
; Derlemek icin: "D:\Inno Setup 7\ISCC.exe" installer\HMZtoHDD.iss

#define MyAppName "HMZtoHDD"
#define MyAppVersion "6.0.2763-alpha"
#define MyAppNumericVersion "6.0.2763.0"
#define MyAppPublisher "HMZSTUDIOS"
#define MyAppExeName "HMZtoHDD.exe"
#define MyAppId "{8D4F6A2E-1B9C-4E7A-9F3D-219500002000}"
#define SetupAssets "..\assets"

[Setup]
AppId={{8D4F6A2E-1B9C-4E7A-9F3D-219500002000}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} NT 6.0 Build 2763 Alpha
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoDescription={#MyAppName} Kurulum ve Bakım Sihirbazı
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://hmzstudios98.github.io
AppSupportURL=https://github.com/HMZSTUDIOS98/HMZtoHDD/issues
AppUpdatesURL=https://github.com/HMZSTUDIOS98/HMZtoHDD/releases
; New installs use the HMZtoHDD folder; existing installs keep their path by AppId.
DefaultDirName={autopf}\HMZtoHDD
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\releases
OutputBaseFilename=HMZtoHDD-v{#MyAppVersion}-Setup
; Inno Setup compiles these source assets into the single Setup.exe.
SetupIconFile={#SetupAssets}\logo.ico
WizardImageFile={#SetupAssets}\setup_sidebar.bmp
WizardSmallImageFile={#SetupAssets}\setup_small.png
WizardBackImageFile={#SetupAssets}\setup_bg.png
WizardBackColor=#0B1224
WizardBackImageOpacity=235
WizardImageStretch=yes
WizardStyle=modern dark hidebevels includetitlebar
DisableWelcomePage=no
UseSetupLdr=yes
LicenseFile=..\EULA.txt
InfoBeforeFile=..\CHANGELOG.md
Compression=lzma2/ultra64
SolidCompression=yes
PrivilegesRequired=admin
; Reinstall/update/repair can replace HMZtoHDD.exe and bundled runtime files in-place.
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
turkish.SetupWindowTitle=HMZtoHDD NT 6.0 — Kurulum ve Bakım Sihirbazı
turkish.WelcomeLabel1=HMZtoHDD NT 6.0 Kurulum ve Bakım Merkezine Hoş Geldiniz
turkish.WelcomeLabel2=Bu sihirbaz, bilgisayarınıza HMZtoHDD (NT 6.0 • Build 2763 Alpha) uygulamasını kurar, mevcut kurulumu günceller, bozuk dosyaları onarır veya sistemden tamamen kaldırır.%n%nUSB/DVD tarzı kurulum, Rufus benzeri medya yazdırıcı, CrystalDiskInfo tarzı S.M.A.R.T. disk sağlığı ve çevrimiçi/çevrimdışı Windows bakımı tek pakette hazırdır.%n%nDevam etmeden önce açık olan disk veya imaj işlemlerini kapatmanız önerilir.
turkish.ClickNext=Devam etmek için İleri'ye, sihirbazdan çıkmak için İptal'e tıklayın.
turkish.FinishedHeadingLabel=HMZtoHDD NT 6.0 Kurulumu Başarıyla Tamamlandı
turkish.FinishedLabelNoIcons=HMZtoHDD NT 6.0 sisteminize hazır hale getirildi.
turkish.FinishedLabel=HMZtoHDD NT 6.0 sisteminize kuruldu. Masaüstü veya Başlat Menüsü kısayolundan hemen başlatabilirsiniz.

[Components]
Name: "core"; Description: "HMZtoHDD Çekirdek Motoru ve PySide6 Arayüzü (Zorunlu)"; Types: full compact custom; Flags: fixed
Name: "contextmenu"; Description: ".iso dosyaları için Sağ Tık 'HMZtoHDD ile Kur / Düzenle' entegrasyonu"; Types: full
Name: "adk"; Description: "Microsoft Windows ADK Deployment Tools (ISO oluşturucu; eksikse internetten indirilecek)"; Types: full compact custom; Flags: fixed

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Embedded setup slideshow visuals extracted only to {tmp} during installation.
Source: "{#SetupAssets}\setup_slide_1.bmp"; Flags: dontcopy
Source: "{#SetupAssets}\setup_slide_2.bmp"; Flags: dontcopy
Source: "{#SetupAssets}\setup_slide_3.bmp"; Flags: dontcopy
Source: "{#SetupAssets}\setup_slide_4.bmp"; Flags: dontcopy
; ignoreversion deliberately rewrites the full application payload during both updates and repairs.
Source: "..\dist\HMZtoHDD\*"; DestDir: "{app}"; Components: core; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{app}\HMZtoWindows.exe"

[Registry]
Root: HKCR; Subkey: "SystemFileAssociations\.iso\shell\HMZtoWindows"; Flags: deletekey
Root: HKCR; Subkey: "SystemFileAssociations\.iso\shell\HMZtoHDD"; ValueType: string; ValueName: ""; ValueData: "HMZtoHDD ile Kur / Düzenle"; Components: contextmenu; Flags: uninsdeletekey
Root: HKCR; Subkey: "SystemFileAssociations\.iso\shell\HMZtoHDD"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#MyAppExeName}"",0"; Components: contextmenu
Root: HKCR; Subkey: "SystemFileAssociations\.iso\shell\HMZtoHDD\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Components: contextmenu

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "HMZtoHDD'yi şimdi Yönetici olarak başlat"; Flags: nowait postinstall skipifsilent runascurrentuser

[Code]
var
  MaintPage: TWizardPage;
  PrereqPage: TWizardPage;
  CheckMemo: TNewMemo;
  InstallQueueLbl: TNewStaticText;
  RadioUpdate: TNewRadioButton;
  RadioRepair: TNewRadioButton;
  RadioUninstall: TNewRadioButton;
  MaintInfoLbl: TNewStaticText;
  AdkProgressLbl: TNewStaticText;
  StudioLinkLbl: TNewStaticText;
  SlideHintLbl: TNewStaticText;
  SlideImage: TBitmapImage;

  CurrentSlideIdx: Integer;
  LastAutoSlideIdx: Integer;
  ExistingFound: Boolean;
  AutoUpdateMode: Boolean;
  InstalledVer: String;
  InstalledDir: String;
  UninstallCmd: String;
  CanUpdate: Boolean;
  CorePrerequisitesReady: Boolean;
  PowerShellCapabilitiesReady: Boolean;
  ImageBuilderAvailable: Boolean;
  AdkDeploymentToolsAvailable: Boolean;
  AdkDeploymentToolsPath: String;
  WindowsSystemDir: String;

function NativeSystemDirectory(): String;
begin
  { Setup is built as x86; Sysnative bypasses WOW64 redirection to native System32. }
  if IsWin64 then
    Result := ExpandConstant('{sysnative}')
  else
    Result := ExpandConstant('{sys}');
end;

function AdkDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
var
  Percent: Int64;
begin
  Result := True;
  if (AdkProgressLbl = nil) or (ProgressMax <= 0) then Exit;
  Percent := (Progress * 100) div ProgressMax;
  AdkProgressLbl.Caption := 'ADK kurulum dosyası indiriliyor: ' + IntToStr(Percent) + '%';
  WizardForm.Update;
end;

function BoolToStatus(Ok: Boolean; OkText, FailText: String): String;
begin
  if Ok then
    Result := '[HAZIR]      ' + OkText
  else
    Result := '[EKSİK]      ' + FailText;
end;

function ImageBuilderFound(): Boolean;
begin
  { Only trust admin-protected Windows Kits installation paths (prevent PATH hijacking). }
  Result :=
    FileExists(ExpandConstant('{commonpf32}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf32}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe'));
end;

function FindAdkInInstalledPrograms(RootKey: Integer): Boolean;
var
  UninstallKeys: TArrayOfString;
  I: Integer;
  DisplayName, InstallLocation, Candidate, LowerDisplayName: String;
  UninstallRoot: String;
begin
  Result := False;
  UninstallRoot := 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall';
  if not RegGetSubkeyNames(RootKey, UninstallRoot, UninstallKeys) then Exit;

  for I := 0 to GetArrayLength(UninstallKeys) - 1 do
  begin
    DisplayName := '';
    InstallLocation := '';
    if RegQueryStringValue(RootKey, UninstallRoot + '\' + UninstallKeys[I], 'DisplayName', DisplayName) then
    begin
      LowerDisplayName := Lowercase(DisplayName);
      if (Pos('assessment and deployment kit', LowerDisplayName) > 0) or
         (Pos('windows adk', LowerDisplayName) > 0) then
      begin
        if RegQueryStringValue(RootKey, UninstallRoot + '\' + UninstallKeys[I], 'InstallLocation', InstallLocation) and
           (InstallLocation <> '') then
        begin
          InstallLocation := RemoveBackslashUnlessRoot(InstallLocation);
          Candidate := InstallLocation + '\Deployment Tools\amd64\Oscdimg\oscdimg.exe';
          if not FileExists(Candidate) then
            Candidate := InstallLocation + '\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe';
          if FileExists(Candidate) then
          begin
            AdkDeploymentToolsPath := Candidate;
            Result := True;
            Exit;
          end;
        end;
      end;
    end;
  end;
end;

function AdkDeploymentToolsFound(): Boolean;
var
  Candidate, KitsRoot: String;
begin
  AdkDeploymentToolsPath := '';
  KitsRoot := '';

  { Prefer Windows Kits registration so non-default ADK install paths are found. }
  if not RegQueryStringValue(HKLM64, 'SOFTWARE\Microsoft\Windows Kits\Installed Roots', 'KitsRoot10', KitsRoot) then
    if not RegQueryStringValue(HKLM64, 'SOFTWARE\Microsoft\Windows Kits\Installed Roots', 'KitsRoot11', KitsRoot) then
      if not RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\Windows Kits\Installed Roots', 'KitsRoot10', KitsRoot) then
        RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\Windows Kits\Installed Roots', 'KitsRoot11', KitsRoot);
  if KitsRoot <> '' then
  begin
    KitsRoot := RemoveBackslashUnlessRoot(KitsRoot);
    Candidate := KitsRoot + '\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe';
    if FileExists(Candidate) then
    begin
      AdkDeploymentToolsPath := Candidate;
      Result := True;
      Exit;
    end;
  end;

  if FindAdkInInstalledPrograms(HKLM64) or FindAdkInInstalledPrograms(HKLM32) then
  begin
    Result := True;
    Exit;
  end;

  Candidate := ExpandConstant('{commonpf32}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe');
  if FileExists(Candidate) then AdkDeploymentToolsPath := Candidate;
  if AdkDeploymentToolsPath = '' then
  begin
    Candidate := ExpandConstant('{commonpf32}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe');
    if FileExists(Candidate) then AdkDeploymentToolsPath := Candidate;
  end;
  if AdkDeploymentToolsPath = '' then
  begin
    Candidate := ExpandConstant('{commonpf}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe');
    if FileExists(Candidate) then AdkDeploymentToolsPath := Candidate;
  end;
  if AdkDeploymentToolsPath = '' then
  begin
    Candidate := ExpandConstant('{commonpf}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe');
    if FileExists(Candidate) then AdkDeploymentToolsPath := Candidate;
  end;
  if AdkDeploymentToolsPath <> '' then
  begin
    Result := True;
    Exit;
  end;

  Result := False;
end;

function VerifyMicrosoftSignature(const PowerShellPath, FilePath: String): Boolean;
var
  ResultCode: Integer;
  Params: String;
begin
  Result := False;
  Params := '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ' +
    '"$sig = Get-AuthenticodeSignature -LiteralPath ''' + FilePath + '''; ' +
    'if ($sig.Status -eq ''Valid'' -and $sig.SignerCertificate.Subject -like ''*CN=Microsoft Corporation*'') { exit 0 } else { exit 42 }"';
  if Exec(PowerShellPath, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Result := (ResultCode = 0);
end;

function CheckPowerShellCapabilities(const PowerShellPath: String): Boolean;
var
  ResultCode: Integer;
  Params: String;
begin
  Result := False;
  Params := '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ' +
    '"if (-not (Get-Command Mount-DiskImage -ErrorAction SilentlyContinue)) { exit 21 }; ' +
    'try { $null = New-Object -ComObject Microsoft.Update.Session } catch { exit 22 }; exit 0"';
  if Exec(PowerShellPath, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Result := (ResultCode = 0);
end;

function UninstallKeyPath(): String;
begin
  Result := 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{#MyAppId}_is1';
end;

procedure DetectExistingInstallation();
var
  V1, V2: Int64;
begin
  ExistingFound := False;
  InstalledVer := '';
  InstalledDir := '';
  UninstallCmd := '';
  CanUpdate := False;

  if RegKeyExists(HKLM, UninstallKeyPath()) then
  begin
    ExistingFound := True;
    RegQueryStringValue(HKLM, UninstallKeyPath(), 'DisplayVersion', InstalledVer);
    RegQueryStringValue(HKLM, UninstallKeyPath(), 'InstallLocation', InstalledDir);
    RegQueryStringValue(HKLM, UninstallKeyPath(), 'UninstallString', UninstallCmd);

    if (InstalledVer <> '') and
       StrToVersion('{#MyAppNumericVersion}', V1) and
       StrToVersion(InstalledVer, V2) then
    begin
      CanUpdate := (V1 > V2);
    end
    else
      CanUpdate := (InstalledVer <> '{#MyAppVersion}');
  end;
end;

procedure StudioLinkClick(Sender: TObject);
var
  ErrCode: Integer;
begin
  ShellExec('open', 'https://hmzstudios98.github.io', '', '', SW_SHOWNORMAL, ewNoWait, ErrCode);
end;

procedure ShowInstallSlide(Idx: Integer);
var
  SlidePath: String;
begin
  if (SlideImage = nil) or (Idx < 1) or (Idx > 4) then Exit;
  if Idx = CurrentSlideIdx then Exit;
  SlidePath := ExpandConstant('{tmp}\setup_slide_' + IntToStr(Idx) + '.bmp');
  if FileExists(SlidePath) then
  begin
    SlideImage.Bitmap.LoadFromFile(SlidePath);
    CurrentSlideIdx := Idx;
    if SlideHintLbl <> nil then
      SlideHintLbl.Caption := 'HMZtoHDD NT 6.0 Özellik Turu (' + IntToStr(Idx) + '/4 — değiştirmek için tıklayın):';
  end;
end;

procedure SlideImageClick(Sender: TObject);
var
  NextIdx: Integer;
begin
  if CurrentSlideIdx < 1 then
    NextIdx := 1
  else
    NextIdx := (CurrentSlideIdx mod 4) + 1;
  ShowInstallSlide(NextIdx);
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Percent: Integer;
  TargetSlide: Integer;
begin
  if MaxProgress <= 0 then Exit;
  Percent := (CurProgress * 100) div MaxProgress;
  if Percent < 25 then
    TargetSlide := 1
  else if Percent < 50 then
    TargetSlide := 2
  else if Percent < 75 then
    TargetSlide := 3
  else
    TargetSlide := 4;

  if TargetSlide > LastAutoSlideIdx then
  begin
    LastAutoSlideIdx := TargetSlide;
    ShowInstallSlide(TargetSlide);
  end;
end;

procedure InitializeWizard();
var
  IntroLbl: TNewStaticText;
  TopY: Integer;
  SlideWidth, SlideHeight: Integer;
  HasPowerShell, HasDism, HasDiskpart, HasBcdboot, HasReg, HasRobocopy: Boolean;
  HasWindowsTools: Boolean;
begin
  DetectExistingInstallation();
  AutoUpdateMode := ExpandConstant('{param:HMZUPDATE|0}') = '1';

  // Extract embedded feature slides to {tmp} for the Installing page slideshow.
  ExtractTemporaryFile('setup_slide_1.bmp');
  ExtractTemporaryFile('setup_slide_2.bmp');
  ExtractTemporaryFile('setup_slide_3.bmp');
  ExtractTemporaryFile('setup_slide_4.bmp');

  // Clickable HMZSTUDIOS brand footer link on the wizard button bar.
  StudioLinkLbl := TNewStaticText.Create(WizardForm);
  StudioLinkLbl.Parent := WizardForm;
  StudioLinkLbl.Left := ScaleX(16);
  StudioLinkLbl.Caption := 'HMZSTUDIOS • hmzstudios98.github.io';
  StudioLinkLbl.Top := WizardForm.CancelButton.Top + ((WizardForm.CancelButton.Height - StudioLinkLbl.Height) div 2);
  StudioLinkLbl.Font.Color := $00FFCD60;
  StudioLinkLbl.Font.Style := [fsUnderline];
  StudioLinkLbl.Cursor := crHand;
  StudioLinkLbl.OnClick := @StudioLinkClick;
  StudioLinkLbl.Anchors := [akLeft, akBottom];

  // Feature slideshow card on the Installing page below the progress bar.
  CurrentSlideIdx := 0;
  LastAutoSlideIdx := 1;

  SlideHintLbl := TNewStaticText.Create(WizardForm);
  SlideHintLbl.Parent := WizardForm.InstallingPage;
  SlideHintLbl.Left := 0;
  SlideHintLbl.Top := WizardForm.ProgressGauge.Top + WizardForm.ProgressGauge.Height + ScaleY(14);
  SlideHintLbl.Width := WizardForm.InstallingPage.Width;
  SlideHintLbl.Height := ScaleY(16);
  SlideHintLbl.Caption := 'HMZtoHDD NT 6.0 Özellik Turu (1/4 — değiştirmek için tıklayın):';
  SlideHintLbl.Anchors := [akLeft, akTop, akRight];

  SlideImage := TBitmapImage.Create(WizardForm);
  SlideImage.Parent := WizardForm.InstallingPage;
  SlideImage.Top := SlideHintLbl.Top + SlideHintLbl.Height + ScaleY(6);
  SlideWidth := WizardForm.InstallingPage.Width;
  SlideHeight := (SlideWidth * 190) div 640;
  if SlideImage.Top + SlideHeight > WizardForm.InstallingPage.Height - ScaleY(4) then
  begin
    SlideHeight := WizardForm.InstallingPage.Height - SlideImage.Top - ScaleY(4);
    SlideWidth := (SlideHeight * 640) div 190;
  end;
  if SlideHeight < ScaleY(72) then
    SlideHeight := ScaleY(72);
  SlideImage.Left := (WizardForm.InstallingPage.Width - SlideWidth) div 2;
  SlideImage.Width := SlideWidth;
  SlideImage.Height := SlideHeight;
  SlideImage.Stretch := True;
  SlideImage.Cursor := crHand;
  SlideImage.OnClick := @SlideImageClick;
  SlideImage.Anchors := [akLeft, akTop, akRight];
  ShowInstallSlide(1);

  // 1. Bakım / Mevcut Sürüm Sayfası (Sadece kuruluysa gösterilir)
  MaintPage := CreateCustomPage(
    wpWelcome,
    'Mevcut Kurulum Algılandı — İşlem Seçin',
    'Sisteminizde kurulu bir HMZtoHDD sürümü bulundu. Nasıl devam etmek istersiniz?'
  );

  MaintInfoLbl := TNewStaticText.Create(MaintPage);
  MaintInfoLbl.Parent := MaintPage.Surface;
  MaintInfoLbl.Left := 0;
  MaintInfoLbl.Top := 0;
  MaintInfoLbl.Width := MaintPage.SurfaceWidth;
  MaintInfoLbl.WordWrap := True;
  MaintInfoLbl.Caption :=
    'Algılanan Sürüm: ' + InstalledVer + #13#10 +
    'Paket Sürümü:    NT 6.0 Build 2763 Alpha ({#MyAppVersion})' + #13#10 +
    'Kurulum Dizini:  ' + InstalledDir;

  TopY := ScaleY(62);

  RadioUpdate := TNewRadioButton.Create(MaintPage);
  RadioUpdate.Parent := MaintPage.Surface;
  RadioUpdate.Left := 0;
  RadioUpdate.Top := TopY;
  RadioUpdate.Width := MaintPage.SurfaceWidth;
  RadioUpdate.Enabled := CanUpdate;
  if CanUpdate then
  begin
    RadioUpdate.Caption := '1) Güncelle — Mevcut kurulumu yeni sürüme yükselt (Önerilen)';
    RadioUpdate.Checked := True;
  end
  else
    RadioUpdate.Caption := '1) Güncelle — Zaten en güncel sürüm kurulu (Devre dışı)';

  RadioRepair := TNewRadioButton.Create(MaintPage);
  RadioRepair.Parent := MaintPage.Surface;
  RadioRepair.Left := 0;
  RadioRepair.Top := TopY + ScaleY(34);
  RadioRepair.Width := MaintPage.SurfaceWidth;
  RadioRepair.Caption := '2) Onar — Bozuk veya eksik uygulama/DLL dosyalarını yeniden yaz';
  if not CanUpdate then
    RadioRepair.Checked := True;

  RadioUninstall := TNewRadioButton.Create(MaintPage);
  RadioUninstall.Parent := MaintPage.Surface;
  RadioUninstall.Left := 0;
  RadioUninstall.Top := TopY + ScaleY(68);
  RadioUninstall.Width := MaintPage.SurfaceWidth;
  RadioUninstall.Caption := '3) Kaldır — HMZtoHDD uygulamasını sistemden tamamen kaldır';

  // 2. HMZtoHDD'nin kullandığı sistem bileşenleri ve opsiyonel ISO motoru
  PrereqPage := CreateCustomPage(
    MaintPage.ID,
    'HMZtoHDD Gereksinimleri',
    'Uygulamanın Windows araçları ve zorunlu ADK Deployment Tools gereksinimi kontrol ediliyor.'
  );

  WindowsSystemDir := NativeSystemDirectory();
  HasPowerShell := FileExists(WindowsSystemDir + '\WindowsPowerShell\v1.0\powershell.exe');
  HasDism := FileExists(WindowsSystemDir + '\dism.exe');
  HasDiskpart := FileExists(WindowsSystemDir + '\diskpart.exe');
  HasBcdboot := FileExists(WindowsSystemDir + '\bcdboot.exe');
  HasReg := FileExists(WindowsSystemDir + '\reg.exe');
  HasRobocopy := FileExists(WindowsSystemDir + '\robocopy.exe');
  PowerShellCapabilitiesReady := HasPowerShell and
    CheckPowerShellCapabilities(WindowsSystemDir + '\WindowsPowerShell\v1.0\powershell.exe');
  ImageBuilderAvailable := ImageBuilderFound();
  AdkDeploymentToolsAvailable := AdkDeploymentToolsFound();
  HasWindowsTools := HasDism and HasDiskpart and HasBcdboot and HasReg and HasRobocopy;
  CorePrerequisitesReady := Is64BitInstallMode and PowerShellCapabilitiesReady and HasWindowsTools;

  IntroLbl := TNewStaticText.Create(PrereqPage);
  IntroLbl.Parent := PrereqPage.Surface;
  IntroLbl.Left := 0;
  IntroLbl.Top := 0;
  IntroLbl.Width := PrereqPage.SurfaceWidth;
  IntroLbl.WordWrap := True;
  IntroLbl.Caption := 'HMZtoHDD Python, Qt ve Microsoft C++ çalışma dosyaları uygulama paketiyle gelir. ' +
    'Aşağıdaki Windows araçları sistemdeki Windows bileşenleridir; bağımsız dosya olarak indirilmez.';

  CheckMemo := TNewMemo.Create(PrereqPage);
  CheckMemo.Parent := PrereqPage.Surface;
  CheckMemo.Left := 0;
  CheckMemo.Top := ScaleY(56);
  CheckMemo.Width := PrereqPage.SurfaceWidth;
  CheckMemo.Height := ScaleY(145);
  CheckMemo.ReadOnly := True;
  CheckMemo.ScrollBars := ssVertical;
  CheckMemo.Font.Name := 'Consolas';
  CheckMemo.Font.Size := 9;

  CheckMemo.Lines.Add('=== HMZtoHDD Kullanım Gereksinimleri ===');
  CheckMemo.Lines.Add('System32 taraması: ' + WindowsSystemDir);
  CheckMemo.Lines.Add('');
  CheckMemo.Lines.Add(BoolToStatus(Is64BitInstallMode, 'Windows mimarisi: 64-bit', '64-bit Windows gerekli'));
  CheckMemo.Lines.Add(BoolToStatus(PowerShellCapabilitiesReady,
    'PowerShell + Mount-DiskImage + Windows Update Agent', 'PowerShell/Storage/WUA bileşenleri kullanılamıyor'));
  CheckMemo.Lines.Add(BoolToStatus(HasDism, 'DISM (Windows imajı ve paket yönetimi)', 'DISM bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasDiskpart, 'DiskPart (disk hazırlama)', 'DiskPart bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasBcdboot, 'BCDBoot (önyükleme dosyaları)', 'BCDBoot bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasReg, 'REG (çevrimdışı Registry)', 'REG bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasRobocopy, 'Robocopy (ISO dosyalarını çıkarma)', 'Robocopy bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(AdkDeploymentToolsAvailable, 'ADK Deployment Tools (zorunlu)', 'ADK eksik; Setup kurulumunu başlatacak'));
  if AdkDeploymentToolsAvailable then
    CheckMemo.Lines.Add('    ADK konumu: ' + AdkDeploymentToolsPath);
  CheckMemo.Lines.Add(BoolToStatus(ImageBuilderAvailable, 'ISO motoru: oscdimg / xorriso / mkisofs',
    'ISO oluşturma aracı bulunamadı (yalnızca ISO derlemek için gerekir)'));
  CheckMemo.Lines.Add('');
  if not CorePrerequisitesReady then
  begin
    CheckMemo.Lines.Add('UYARI: Bir veya daha fazla Windows bileşeni eksik ya da çalışmıyor.');
    CheckMemo.Lines.Add('Bunlar Windows''un parçasıdır; Setup ayrı dosya olarak indirmez. Windows Update veya DISM /Online /Cleanup-Image /RestoreHealth ile onarılmalıdır.');
  end;

  InstallQueueLbl := TNewStaticText.Create(PrereqPage);
  InstallQueueLbl.Parent := PrereqPage.Surface;
  InstallQueueLbl.Left := 0;
  InstallQueueLbl.Top := ScaleY(211);
  InstallQueueLbl.Width := PrereqPage.SurfaceWidth;
  InstallQueueLbl.Height := ScaleY(74);
  InstallQueueLbl.WordWrap := True;
  if not AdkDeploymentToolsAvailable then
    InstallQueueLbl.Caption := 'Zorunlu bileşen: Microsoft Windows ADK Deployment Tools. ADK kurulumu ekranda gösterilecek ve tamamlanması beklenecektir.' + #13#10 +
      'İnternete bağlanmanı CİDDİYETLE öneririz. ADK kurulmazsa HMZtoHDD kurulumu devam etmez.'
  else
    InstallQueueLbl.Caption := 'Microsoft Windows ADK Deployment Tools kurulu ve hazır; bu yüzden ADK kurulum penceresi açılmayacak.' + #13#10 +
      'Bulunan oscdimg.exe: ' + AdkDeploymentToolsPath;
  if not CorePrerequisitesReady then
    InstallQueueLbl.Caption := InstallQueueLbl.Caption + #13#10 +
      'Windows araçlarından eksik olanlar işletim sisteminin bileşenidir; Setup bunları ayrı program gibi kuramaz.';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = MaintPage.ID) and (not ExistingFound) then
    Result := True;

  // App-triggered upgrades skip Welcome and Maintenance pages: the updater already
  // verified that this package is newer and selected the existing installation.
  if AutoUpdateMode and ExistingFound and CanUpdate and
     ((PageID = wpWelcome) or (PageID = MaintPage.ID)) then
    Result := True;

  if ExistingFound and (RadioUpdate.Checked or RadioRepair.Checked) then
  begin
    // Keep wpWelcome visible for manual launches so the user sees the Welcome screen
    // before choosing Update/Repair/Uninstall on MaintPage. Once Update or Repair is
    // selected, move straight to installation (keeping PrereqPage only if ADK is missing).
    if (PageID = wpLicense) or
       (PageID = wpInfoBefore) or
       (PageID = wpUserInfo) or
       (PageID = wpSelectDir) or
       (PageID = wpSelectComponents) or
       (PageID = wpSelectProgramGroup) or
       (PageID = wpSelectTasks) or
       (PageID = wpReady) then
      Result := True;

    if (PageID = PrereqPage.ID) and AdkDeploymentToolsAvailable then
      Result := True;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  ExePath: String;
  ResultCode: Integer;
  DownloadedBytes: Int64;
  AdkSetupPath: String;
begin
  Result := True;
  if CurPageID = PrereqPage.ID then
  begin
    if not AdkDeploymentToolsAvailable then
    begin
      AdkProgressLbl := InstallQueueLbl;
      try
        AdkSetupPath := ExpandConstant('{tmp}\hmz-adksetup.exe');
        if FileExists(AdkSetupPath) then
          DeleteFile(AdkSetupPath);
        InstallQueueLbl.Caption := 'Microsoft Windows ADK kurulum başlatıcısı indiriliyor. Bu işlem internet hızına bağlı olarak zaman alabilir.';
        WizardForm.Update;
        DownloadedBytes := DownloadTemporaryFile(
          'https://go.microsoft.com/fwlink/?linkid=2289980',
          'hmz-adksetup.exe', '', @AdkDownloadProgress);
        if not VerifyMicrosoftSignature(WindowsSystemDir + '\WindowsPowerShell\v1.0\powershell.exe', AdkSetupPath) then
        begin
          DeleteFile(AdkSetupPath);
          MsgBox('Güvenlik engeli: İndirilen Windows ADK dosyasının Microsoft dijital imzası doğrulanamadı. Kurulum durduruldu.', mbError, MB_OK);
          Result := False;
          Exit;
        end;
        InstallQueueLbl.Caption := 'Microsoft Windows ADK kurulumu başlatılıyor. Açılan ADK penceresindeki adımları tamamlayın.';
        WizardForm.Update;
        if not Exec(AdkSetupPath, '/features OptionId.DeploymentTools', '', SW_SHOW, ewWaitUntilTerminated, ResultCode) then
        begin
          MsgBox('Windows ADK kurulumu başlatılamadı. HMZtoHDD kurulumu devam edemez.', mbError, MB_OK);
          Result := False;
          Exit;
        end
        else if ResultCode <> 0 then
        begin
          MsgBox('Windows ADK kurulumu tamamlanmadı veya iptal edildi (kod ' + IntToStr(ResultCode) + '). ADK gerekli olduğu için HMZtoHDD kurulumu devam edemez.', mbError, MB_OK);
          Result := False;
          Exit;
        end;
        AdkDeploymentToolsAvailable := AdkDeploymentToolsFound();
        ImageBuilderAvailable := ImageBuilderFound();
        if not AdkDeploymentToolsAvailable then
        begin
          MsgBox('ADK kurulumu tamamlandı bildirdi ancak Deployment Tools (oscdimg.exe) bulunamadı. HMZtoHDD kurulumu devam edemez.', mbError, MB_OK);
          Result := False;
          Exit;
        end;
        InstallQueueLbl.Caption := 'Microsoft Windows ADK Deployment Tools başarıyla kuruldu. HMZtoHDD kurulumuna devam edebilirsiniz.';
      except
        InstallQueueLbl.Caption := 'ADK kurulumu başarısız oldu. İnternet bağlantınızı kontrol edip yeniden deneyin.';
        MsgBox('Windows ADK indirilemedi veya kurulamadı: ' + GetExceptionMessage + #13#10#13#10 +
          'ADK, HMZtoHDD''nin tam kapasitede çalışması için gereklidir. Kurulum devam etmeyecek.', mbError, MB_OK);
        Result := False;
        Exit;
      end;
    end;
  end;
  if (CurPageID = MaintPage.ID) and ExistingFound and RadioUninstall.Checked then
  begin
    if UninstallCmd <> '' then
    begin
      ExePath := RemoveQuotes(UninstallCmd);
      if Exec(ExePath, '', '', SW_SHOW, ewWaitUntilTerminated, ResultCode) then
      begin
        MsgBox('Kaldırma işlemi tamamlandı.', mbInformation, MB_OK);
        WizardForm.Close;
        Result := False;
        Exit;
      end;
    end;
    MsgBox('Kaldırma aracı başlatılamadı: ' + UninstallCmd, mbError, MB_OK);
    Result := False;
  end;
end;
