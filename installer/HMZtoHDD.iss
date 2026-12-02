; HMZtoHDD Custom Inno Setup 6/7 Script (Windows 2000 NT 5.0.2195 Alpha)
; Derlemek icin: "D:\Inno Setup 7\ISCC.exe" installer\HMZtoHDD.iss

#define MyAppName "HMZtoHDD"
#define MyAppVersion "5.0.2195-alpha"
#define MyAppNumericVersion "5.0.2195.0"
#define MyAppPublisher "HMZtoHDD"
#define MyAppExeName "HMZtoHDD.exe"
#define MyAppId "{8D4F6A2E-1B9C-4E7A-9F3D-219500002000}"
#define SetupAssets "..\assets"

[Setup]
AppId={{8D4F6A2E-1B9C-4E7A-9F3D-219500002000}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoDescription={#MyAppName} Kurulum ve Bakım Sihirbazı
AppPublisher={#MyAppPublisher}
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
WizardSmallImageFile={#SetupAssets}\setup_small.bmp
WizardStyle=modern dynamic
UseSetupLdr=yes
LicenseFile=..\EULA.txt
InfoBeforeFile=..\CHANGELOG.md
Compression=lzma2/ultra64
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
turkish.SetupWindowTitle=HMZtoHDD Kurulum ve Bakım Sihirbazı
turkish.WelcomeLabel1=HMZtoHDD Kurulum ve Bakım Merkezine Hoş Geldiniz
turkish.WelcomeLabel2=Bu sihirbaz, bilgisayarınıza HMZtoHDD uygulamasını kurar, mevcut kurulumu günceller, bozuk dosyaları onarır veya sistemden tamamen kaldırır.%n%nDevam etmeden önce açık olan disk veya imaj işlemlerini kapatmanız önerilir.
turkish.ClickNext=Devam etmek için İleri'ye, sihirbazdan çıkmak için İptal'e tıklayın.
turkish.FinishedHeadingLabel=HMZtoHDD Kurulumu Başarıyla Tamamlandı
turkish.FinishedLabelNoIcons=HMZtoHDD sisteminize hazır hale getirildi.
turkish.FinishedLabel=HMZtoHDD sisteminize kuruldu. Masaüstü veya Başlat Menüsü kısayolundan hemen başlatabilirsiniz.

[Components]
Name: "core"; Description: "HMZtoHDD Çekirdek Motoru ve PySide6 Arayüzü (Zorunlu)"; Types: full compact custom; Flags: fixed
Name: "contextmenu"; Description: ".iso dosyaları için Sağ Tık 'HMZtoHDD ile Kur / Düzenle' entegrasyonu"; Types: full

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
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
Filename: "{app}\{#MyAppExeName}"; Description: "HMZtoHDD'yi şimdi Yönetici olarak başlat"; Flags: nowait postinstall skipifsilent

[Code]
var
  MaintPage: TWizardPage;
  PrereqPage: TWizardPage;
  CheckMemo: TNewMemo;
  InstallAdkCheck: TNewCheckBox;
  RadioUpdate: TNewRadioButton;
  RadioRepair: TNewRadioButton;
  RadioUninstall: TNewRadioButton;
  MaintInfoLbl: TNewStaticText;

  ExistingFound: Boolean;
  InstalledVer: String;
  InstalledDir: String;
  UninstallCmd: String;
  CanUpdate: Boolean;
  CorePrerequisitesReady: Boolean;
  ImageBuilderAvailable: Boolean;

function BoolToStatus(Ok: Boolean; OkText, FailText: String): String;
begin
  if Ok then
    Result := '[HAZIR]      ' + OkText
  else
    Result := '[EKSİK]      ' + FailText;
end;

function ImageBuilderFound(): Boolean;
var
  PathValue, Candidate: String;
  SeparatorPos: Integer;
begin
  Result :=
    FileExists(ExpandConstant('{commonpf32}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf32}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf}\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe')) or
    FileExists(ExpandConstant('{commonpf}\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe'));
  if Result then Exit;

  PathValue := GetEnv('PATH') + ';';
  while PathValue <> '' do
  begin
    SeparatorPos := Pos(';', PathValue);
    if SeparatorPos = 0 then Break;
    Candidate := Copy(PathValue, 1, SeparatorPos - 1);
    Delete(PathValue, 1, SeparatorPos);
    Candidate := RemoveBackslashUnlessRoot(Candidate);
    if (Candidate <> '') and
       (FileExists(Candidate + '\oscdimg.exe') or FileExists(Candidate + '\xorriso.exe') or
        FileExists(Candidate + '\mkisofs.exe')) then
    begin
      Result := True;
      Exit;
    end;
  end;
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

procedure InitializeWizard();
var
  IntroLbl: TNewStaticText;
  TopY: Integer;
  HasPowerShell, HasDism, HasDiskpart, HasBcdboot, HasReg, HasRobocopy: Boolean;
begin
  DetectExistingInstallation();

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
    'Paket Sürümü:    {#MyAppVersion} (NT 5.0 Build 2195)' + #13#10 +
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
    'Uygulamanın kullanacağı Windows araçları ve isteğe bağlı ISO oluşturma aracı kontrol ediliyor.'
  );

  HasPowerShell := FileExists(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'));
  HasDism := FileExists(ExpandConstant('{sys}\dism.exe'));
  HasDiskpart := FileExists(ExpandConstant('{sys}\diskpart.exe'));
  HasBcdboot := FileExists(ExpandConstant('{sys}\bcdboot.exe'));
  HasReg := FileExists(ExpandConstant('{sys}\reg.exe'));
  HasRobocopy := FileExists(ExpandConstant('{sys}\robocopy.exe'));
  ImageBuilderAvailable := ImageBuilderFound();
  CorePrerequisitesReady := Is64BitInstallMode and HasPowerShell and HasDism and
    HasDiskpart and HasBcdboot and HasReg and HasRobocopy;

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
  CheckMemo.Lines.Add('');
  CheckMemo.Lines.Add(BoolToStatus(Is64BitInstallMode, 'Windows mimarisi: 64-bit', '64-bit Windows gerekli'));
  CheckMemo.Lines.Add(BoolToStatus(HasPowerShell, 'PowerShell (ISO bağlama ve Windows Update)', 'PowerShell bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasDism, 'DISM (Windows imajı ve paket yönetimi)', 'DISM bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasDiskpart, 'DiskPart (disk hazırlama)', 'DiskPart bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasBcdboot, 'BCDBoot (önyükleme dosyaları)', 'BCDBoot bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasReg, 'REG (çevrimdışı Registry)', 'REG bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(HasRobocopy, 'Robocopy (ISO dosyalarını çıkarma)', 'Robocopy bulunamadı'));
  CheckMemo.Lines.Add(BoolToStatus(ImageBuilderAvailable, 'ISO motoru: oscdimg / xorriso / mkisofs',
    'ISO oluşturma aracı bulunamadı (yalnızca ISO derlemek için gerekir)'));
  CheckMemo.Lines.Add('');
  if not CorePrerequisitesReady then
    CheckMemo.Lines.Add('Eksik Windows bileşenleri sistem onarımıyla geri yüklenmelidir; kurulum bu dosyaları rastgele kaynaktan indirmez.');

  InstallAdkCheck := TNewCheckBox.Create(PrereqPage);
  InstallAdkCheck.Parent := PrereqPage.Surface;
  InstallAdkCheck.Left := 0;
  InstallAdkCheck.Top := ScaleY(211);
  InstallAdkCheck.Width := PrereqPage.SurfaceWidth;
  InstallAdkCheck.Visible := not ImageBuilderAvailable;
  InstallAdkCheck.Checked := False;
  InstallAdkCheck.Caption := 'ISO motoru eksik. Microsoft Windows ADK kurulumunu indir ve Deployment Tools bileşenini başlat (isteğe bağlı; Microsoft indiricisi internetten ek dosya indirebilir).';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = MaintPage.ID) and (not ExistingFound) then
    Result := True;
  // Onarım veya Güncelleme seçildiyse klasör seçme ekranını atlayıp mevcut dizine kur
  if ExistingFound and (PageID = wpSelectDir) and (RadioUpdate.Checked or RadioRepair.Checked) then
    Result := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  ExePath: String;
  ResultCode: Integer;
  DownloadedBytes: Int64;
  AdkSetupPath: String;
  AdkInstallFailed: Boolean;
begin
  Result := True;
  if CurPageID = PrereqPage.ID then
  begin
    if not CorePrerequisitesReady then
    begin
      MsgBox('HMZtoHDD için gereken Windows bileşenlerinden biri eksik. Windows Update veya Windows sistem onarımıyla bu bileşeni geri yükleyin; sonra Setup''ı yeniden başlatın.', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if InstallAdkCheck.Visible and InstallAdkCheck.Checked and not ImageBuilderAvailable then
    begin
      AdkInstallFailed := False;
      try
        AdkSetupPath := ExpandConstant('{tmp}\hmz-adksetup.exe');
        if not FileExists(AdkSetupPath) then
        begin
          MsgBox('Microsoft Windows ADK indiricisi indirilecek. ADK kurulumu ayrıca internetten Deployment Tools dosyalarını alabilir.', mbInformation, MB_OK);
          DownloadedBytes := DownloadTemporaryFile(
            'https://download.microsoft.com/download/8e0c0f5a-abb5-4358-a51b-168eb40b1590/adk/adksetup.exe',
            'hmz-adksetup.exe', '', nil);
        end;
        if not Exec(AdkSetupPath, '/features OptionId.DeploymentTools', '', SW_SHOW, ewWaitUntilTerminated, ResultCode) then
        begin
          AdkInstallFailed := True;
          MsgBox('Windows ADK kurulumu başlatılamadı.', mbError, MB_OK);
        end
        else if ResultCode <> 0 then
        begin
          AdkInstallFailed := True;
          MsgBox('Windows ADK kurulumu tamamlanmadı (kod ' + IntToStr(ResultCode) + ').', mbError, MB_OK);
        end;
        ImageBuilderAvailable := ImageBuilderFound();
        if not ImageBuilderAvailable and not AdkInstallFailed then
          MsgBox('ADK tamamlandı ancak oscdimg bulunamadı. ISO oluşturma özelliği ADK kurulana kadar kullanılamaz; diğer özelliklerle kuruluma devam edebilirsiniz.', mbInformation, MB_OK);
      except
        MsgBox('Windows ADK indirilemedi veya kurulamadı: ' + GetExceptionMessage + #13#10#13#10 +
          'İsterseniz kuruluma devam edip ADK''yi daha sonra Microsoft''un Windows ADK sayfasından kurabilirsiniz.', mbError, MB_OK);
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
