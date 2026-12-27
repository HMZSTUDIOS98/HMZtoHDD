# Changelog

## v6.0.2763-alpha (Alpha — NT 6.0 Build 2763)

### Neler Eklendi?
- **USB / DVD Tarzı Klasik Windows Setup (WinPE):** HDD/SSD kurulumunda varsayılan olarak önyüklenebilir `boot.wim` kurulum ortamı hazırlama (kalan disk alanı Windows Kurulum Sihirbazı için ayrılmamış bırakılır); hızlı direkt DISM kurulumu da seçenek olarak korunur.
- **Rufus Tarzı USB & CD/DVD Medya Yazdırıcı:** Windows, Linux ve diğer işletim sistemi ISO'larını USB belleklere (ISO Dosya Modu + 4 GB üstü `install.wim` için FAT32 Secure Boot uyumlu otomatik `.swm` bölme + hibrit Linux için DD Ham İmaj Modu) ve CD/DVD/BD medyalarına (Windows IMAPI2) yazdırma.
- **Akıllı ISO Analizi & SHA-256 Doğrulama:** Seçilen ISO'nun Windows 11 / 10 / Linux türünü otomatik algılama, Windows 11 için Rufus tarzı öneriler (TPM 2.0 / Secure Boot / RAM / CPU bypass, `BypassNRO`, OOBE gizlilik, BitLocker otomatik şifreleme kapatma) ve tek tık ISO SHA-256 karşılaştırma.
- **CrystalDiskInfo Tarzı Disk Sağlığı (S.M.A.R.T.) & Disk Onarım:** Doğrudan Windows çekirdek `DeviceIoControl` IOCTL katmanı (`NVMe IOCTL` Log Page `0x02` + Identify, `ATA Pass-Through`, `SMART IOCTL` ve USB-SATA için `SAT-16 SCSI`) ile gerçek donanım S.M.A.R.T. verilerini okur; CrystalDiskInfo eşikleri (`05`/`C5`/`C6 >= 1`, SSD ömür `<= %10` Dikkat / `%0` Kötü, NVMe Kritik Uyarı), renkli sağlık/sıcaklık kartları, Toplam Host Okuma/Yazma, Dönüş Hızı, `HEX`/`DEC` ham değer geçişi, CrystalDiskInfo rapor kopyalama, `CHKDSK`, SSD `TRIM` ve kurulum öncesi **Sağlık Kalkanı** sunar.
- **Çalışan Windows (`/Online`) Bakım & Seçmeli WUA Update:** `Kurulu Windows Düzenle` sekmesine çalışan Windows (`/Online`) modu, seçmeli **Windows Update Agent (WUA)** tarama/kurulumu, çalışan Windows için Microsoft Update Catalog / `.msu` (`wusa.exe`) / `.cab` uygulama, canlı Registry ince ayarları ve **Bu PC'nin Sürücülerini Yedekle** (`pnputil`) eklendi.
- **Geri Bildirim (Feedback) Sekmesi:** Kişisel veriden ve parolalardan arındırılmış otomatik tanılama raporuyla doğrudan **GitHub Issues** açma, raporu kopyalama ve `.txt` olarak kaydetme.
- **GitHub Markdown Sürüm Notları & Canlı İndirme Hızı:** Update sekmesinde ve Hakkında ekranında doğrudan GitHub Releases'ten çekilen `.md` (Markdown) sürüm notları, canlı `%` / `MB` / `MB/s` indirme göstergesi ve önbellekteki doğrulanmış Setup'ı yeniden indirmeden kullanma.
- **Yenilenen NT 6.0 Arayüzü & HMZSTUDIOS Markalaması:** 2 sütunlu kart düzeniyle sıfırdan tasarlanan **Hakkında** sekmesi, **HMZSTUDIOS** logosu, `https://hmzstudios98.github.io` web sitesi bağlantısı, 9 sekmeli gruplu sol menü ve kalıcı **Koyu / Açık Tema** geçişi.

### Neler Kaldırıldı?
- **Düzenlenebilir Güncelleme API URL Alanı:** Update sekmesinde dışarıdan rastgele bir güncelleme sunucusu girilebilmesi güvenlik nedeniyle kaldırıldı; kaynak resmi `HMZSTUDIOS98/HMZtoHDD` GitHub API'sine kilitlendi.
- **Kullanıcı-Yazılabilir `PATH` Dizinlerinden ISO Aracı Yükleme:** Hem uygulama hem Inno Setup tarafında rastgele kullanıcı `PATH` klasörlerinden `oscdimg.exe` / `xorriso` çalıştırma davranışı kaldırıldı.
- **Yinelenen Çekirdek Yardımcılar & Eski Sürüm Kalıntıları:** `runner.py` ve `disk_manager.py` içindeki çift kopya yardımcı fonksiyonlar, sabit `NT 5.0` / `Build 6485` metinleri ve sabit registry hive isimleri (`HMZ_SYS`, `HMZ_SW`, `HMZ_WTG_SYS`) kaldırıldı.
- **Düz Metin (Plain-Text) Sürüm Notları Kutusu:** Update sekmesindeki düz `QPlainTextEdit` kaldırılarak yerine Markdown destekli `QTextBrowser` getirildi.

### Neler Fixlendi?
- **`DISM Error 87` (Çalışan Windows Hatası):** `C:\` (çalışan Windows) seçildiğinde `/Image:C:\` yerine otomatik `/Online` (sürücülerde `pnputil`, Registry'de canlı `HKLM`/`HKCU`) kullanılarak Error 87 tamamen giderildi.
- **Appx Silmede Çift İki Nokta (`W::\`) Hatası:** `remove_provisioned_appx` içindeki `/Image:W::\` yol hatası düzeltilerek hem Appx temizliği hem Windows 11 optimizasyonu çalışır hale getirildi.
- **Kurulumda Sürücü Aktarma Yol Hatası & Kısmi Hata Engeli:** `installer.py` içinde iki noktasız `"W"` harfinin yanlış klasöre çözülmesi düzeltildi; tek bir uyumsuz `.inf` dosyasının tüm sürücü enjeksiyonunu iptal etmesi hata toleranslı tek tek yükleme ile çözüldü.
- **Microsoft Update Catalog İndirme & Alan Adı Hataları:** `DownloadDialog.aspx` için `GET` yerine `POST` isteği kullanıldı ve resmi Microsoft CDN alan adları (`catalog.s.download.windowsupdate.com`, `dl.delivery.mp.microsoft.com`, `download.windowsupdate.com`) desteklendi.
- **ISO Düzenleyici Hataları:** Eksik `save_unattend_xml` import'undan kaynaklanan `NameError` çökmesi, Kapsamlı Profil seçiminde alınan `PermissionError`, boşluklu çalışma klasörlerinde `oscdimg -bootdata` hatası ve çoklu sürüm ESD dışa aktarma davranışı düzeltildi.
- **Harfsiz EFI Bölümü, Anlık İptal & Paralel İşlem Koruması:** Mevcut bölüm kurulumunda harfsiz EFI bölümlerini algılayıp geçici harfle bağlama desteği eklendi; `runner.py` iptal işlemi watchdog thread ile anlık hale getirildi; sekmelerdeki `WorkerThread` çakışma riski giderildi.

### Güvenlik Açıkları Fixleri
- **PowerShell Komut Enjeksiyonu Kapatıldı (`iso_manager.py`, `media_writer.py`, `disk_health.py`):** Dosya yolları ve parametreler PowerShell komut string'ine gömülmek yerine ortam değişkenleri (`$env:HMZ_*`) üzerinden güvenle aktarılıyor.
- **Güncellemede TOCTOU & Keyfi Depo Koruması (`updater.py`):** Setup indirmesi yalnızca `https://github.com/HMZSTUDIOS98/HMZtoHDD/releases/download/` önekine kilitlendi ve yönetici yetkisiyle başlatılmadan hemen önce SHA-256 + `MZ` başlığı yeniden doğrulanıyor.
- **Catalog Yönlendirme (Redirect) & Zorunlu SHA-256 Doğrulaması (`catalog.py`):** HTTP yönlendirmeleri sonrası final alan adı güvenilir Microsoft CDN listesiyle doğrulanıyor, `http://` linkleri `https://`'e yükseltiliyor ve SHA-256 özeti olmayan paketlerin sessizce uygulanması engelleniyor.
- **Inno Setup ADK Dijital İmza Doğrulaması & PATH Hijacking Engeli (`HMZtoHDD.iss`, `iso_manager.py`):** İndirilen `hmz-adksetup.exe` çalıştırılmadan önce Microsoft Authenticode dijital imzası (`CN=Microsoft Corporation`) doğrulanıyor; yalnızca yönetici korumalı sistem yollarındaki ISO araçlarına izin veriliyor.
- **DiskPart & Unattend Girdi Doğrulaması + Parola Temizliği (`disk_manager.py`, `unattend.py`):** Disk numarası, sürücü harfleri (`C:` engelli) ve bölüm etiketleri script enjeksiyonuna karşı doğrulanıyor; kullanıcı adı/bilgisayar adı/ürün anahtarı çekirdekte kontrol ediliyor ve ilk oturumda `Panther\unattend.xml` parola kalıntısı otomatik temizleniyor.
- **Güvenli UAC Argüman Tırnaklama & Benzersiz Hive Adları (`privileges.py`, `offline_editor.py`):** UAC yeniden başlatmada `subprocess.list2cmdline` kullanılıyor; offline registry işlemleri `PID + UUID` bazlı benzersiz hive adları ile izole ediliyor.
