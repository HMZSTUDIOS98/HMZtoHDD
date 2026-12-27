# HMZtoHDD

Ücretsiz ve açık kaynaklı HMZtoHDD; Windows kurulumu, ISO düzenleme ve çevrimdışı sistem özelleştirme aracıdır. Pencere başlığı **HMZtoHDD** olarak ayarlanmıştır. Proje `Python 3.13` ve `PySide6` kullanır.

Uygulama sürümü `6.0.2763-alpha`; proje içindeki NT sürüm şeması `NT 6.0 • Build 2763 Alpha` olarak yapılandırılmıştır. Geliştirici: **HMZSTUDIOS** (`https://hmzstudios98.github.io`).

## Özellikler
- **HDD / SSD'ye Direkt Kurulum:** USB/DVD olmadan `.iso`, `install.wim` veya `install.esd` dosyasından doğrudan hedef diske/bölüme Windows kurulumu (`DiskPart` + `DISM` + `BCDBoot`). Varsayılan olarak Windows ilk açılışta bölge/klavye ve hesap kurulum ekranlarını gösterir; isteğe bağlı katılımsız mod bu ekranları atlayıp yerel kullanıcı/parola oluşturur. İsteğe bağlı Windows 11 profili yalnızca tanınan tüketici uygulamalarını ve iki tanılama hizmetini hedefler. Aktif sistem/önyükleme diski hedef olarak reddedilir; mevcut bölüm modunda sürücü harflerinin seçili diskte olduğu, dosya sistemleri ve disk kimliği işlem öncesinde doğrulanır.
- **ISO Düzenleyici:** Seçilen ISO'nun Windows sürümlerini ve her sürümün kendi Appx paketlerini DISM ile tarar. Güvenli profil tanınan isteğe bağlı tüketici uygulamalarını seçer; kapsamlı profil ek olarak bilinen isteğe bağlı uygulamaları sunar. Windows bileşenleri ve tanınmayan paketler korunur. ISO üretiminden önce kaldırılacak paketleri, katılımsız kurulum ayarlarını ve yeni çıktı yolunu önizletir ve kullanıcıdan onay alır. Seçilen paketleri yalnızca çalışma kopyasından kaldırır, isteğe bağlı `autounattend.xml` ekler ve `oscdimg.exe` / `xorriso` ile bootable ISO üretir. Kaynak ISO değişmez. `install.esd` düzenlenirken sürümler WIM çalışma kopyasına aktarılır; bu işlem için ISO boyutuna ek olarak ciddi boş disk alanı gerekebilir.
- **Kurulu Windows Düzenleyici:** HMZtoHDD'nin çalıştığı Windows'ta Windows Update Agent ile çevrimiçi güncelleme tarama, indirme ve kurma. Çevrimdışı Windows'un sürümünü, yapısını, mimarisini ve kurulu KB'lerini tarayıp Microsoft Update Catalog'da uygun toplu güncellemeleri listeler; seçilen paketleri indirir, SHA-256 değerini doğrular ve DISM ile hedef diske ekler. Üretici/model girilerek Catalog'da OEM sürücüleri aranabilir; seçilen CAB/ZIP içindeki INF sürücüleri DISM ile çevrimdışı Windows'a eklenir. Ayrıca elle `.inf` sürücü enjeksiyonu, Registry ince ayarları, Appx paket tarama/temizliği, `.msu`/`.cab` güncelleme uygulama ve `.appx`/`.appxbundle` uygulamalarını bağımlılık/lisans dosyalarıyla yeni kullanıcılar için hazırlama bulunur. Çevrimdışı bakımda hedef Windows'un bağlı olmayan ayrı bir sürücüde olması, internet erişimi ve yönetici yetkisi gerekir. Catalog arama sonuçlarında doğru model ve Windows sürümünü kontrol edip uygulanacak paketleri kullanıcı seçer.
- **Windows Onarım Sihirbazı:** Çalışan Windows'u veya seçilen çevrimdışı Windows'u tanır; DISM `/ScanHealth` ile tarar ve onaydan sonra `/RestoreHealth`, ardından SFC çalıştırır. DISM kaynak dosyalarını bulamazsa kullanıcıdan Windows ISO/WIM/ESD seçmesini ister; imaj adı, sürüm ailesi, mimari ve edisyon hedefle karşılaştırılır. Çevrimdışı SFC için Windows bölüm yolu kullanılır.
- **Güncelleme & Sistem Araçları:** HMZSTUDIOS98/HMZtoHDD GitHub Releases listesinden SemVer uyumlu sürüm kontrolü. Alpha/Beta geliştirme sürümleri ön sürümleri zorunlu denetler; kararlı sürümde Update sekmesindeki “Beta sürümlerini hemen almak istiyorum” seçeneğiyle ön sürümleri erkenden alabilirsiniz. Sürümle eşleşen Setup ve `.sha256` Release varlığı varsa Setup otomatik indirilir, SHA-256 doğrulanır ve UAC ile yönetici olarak açılır. Güncelleme akışında daha yeni sürüm algılanınca bakım, lisans, changelog, bileşen ve özet sayfaları atlanıp doğrudan yüklemeye geçilir; ADK eksikse yalnızca ADK kurulumu gösterilir. Aynı Inno AppId ve `UsePreviousAppDir` mevcut kurulum dizinini korur. Setup'taki **Onar** seçeneği uygulama EXE'si, Python/Qt çalışma dosyaları ve DLL'leri dahil tüm paket içeriğini yeniden yazar; onarım seçilince de ara sayfalar atlanır. Ayrıca `DISM`, `DiskPart`, `BCDBoot`, `REG`, `oscdimg`/`xorriso` hazırlık durumu taranır. Güncelleme kontrolü için depoda yayımlanmış bir Release gerekir.
- **Otomatik UAC & Modern Arayüz:** Açılışta otomatik Yönetici yetkisi yükseltme, özel logo/ikonlar ve pencere boyutuna uyumlu kaydırılabilir koyu tema.

Setup, uygulamanın paketle birlikte gelen Python/Qt/C++ çalışma dosyalarını HMZtoHDD ile birlikte kurar. Gereksinim taraması PowerShell'i çalıştırıp `Mount-DiskImage` ve Windows Update Agent erişimini dener; DISM, DiskPart, BCDBoot, REG ve Robocopy dosyalarını kontrol eder. ADK araması Windows Kits kayıt defteri köklerini, varsayılan konumları ve PATH'i inceler. Microsoft Windows ADK Deployment Tools, Tam/Kompakt/Özel kurulum bileşenlerinde zorunlu olarak görünür. ADK yoksa Setup, indirme ilerlemesini göstererek resmi Microsoft kurulum başlatıcısını indirir ve ADK'nin etkileşimli kurulumunu açar; kullanıcı kurulum adımlarını görebilir. `oscdimg.exe` ile Deployment Tools kurulduğu doğrulanmadan HMZtoHDD kurulumu devam etmez. ADK bileşenleri Microsoft sunucularından indirilir; internet bağlantısı gerekir. Windows araçlarından biri eksikse Setup bunu ayrı bir program olarak kuramaz; o araca bağlı özellikler Windows bileşeni geri yüklenene kadar kullanılamayabilir.

## Kurulum & Çalıştırma (Geliştirici)
```powershell
pip install -r requirements.txt
python main.py
```
> **Not:** Geliştirme/test sırasında UAC penceresini atlamak için `python main.py --no-uac` kullanabilirsiniz.

## ISO Düzenleme Akışı
1. Kaynak Windows ISO'sunu seçip **ISO'yu Tara** düğmesine basın.

## HDD / SSD'ye Doğrudan Kurulum
- Varsayılan kurulumda Windows ilk açılışta bölge, klavye ve hesap kurulum ekranlarıyla başlar. Bu ekranları atlamak istersen katılımsız kurulumu açıp yerel yönetici hesabının adını ve parolasını gir; parola iki kez doğrulanır ve cevap dosyasında Base64 ile kodlanır. Bu şifreleme değildir; başka yerde kullanmadığın bir parola seç.
- Windows 11 imajı seçilince **Windows 11'i optimize et** seçeneği açılır. Güvenli profil, yalnızca tanınan isteğe bağlı tüketici Appx uygulamalarını kaldırır; `DiagTrack` ve `dmwappushservice` hizmetlerini devre dışı bırakır ve tanılama ilkesini ayarlar. Temel Windows/Update hizmetleri topluca kapatılmaz.
- Bu profil mevcut Windows kurulumuna değil, seçili Windows 11 imajına uygulanır.
2. Düzenlenecek Windows sürümünü seçin. Paket listesi o sürümün içinden okunur; her sürüm ayrı taranır.
3. Kaldırma önerilerini gözden geçirin. Bilinmeyen ve sistem bağımlılığı olabilecek paketler otomatik olarak korunur.
4. Boş bir çalışma klasörü ve yeni bir `.iso` çıktı yolu seçip düzenlenmiş ISO'yu oluşturun.

ESD içeren ISO'larda DISM, seçili sürümü tarama için geçici WIM'e aktarır; düzenleme sırasında bütün sürümler WIM çalışma kopyasına aktarılıp indeks adları doğrulanır. Kaynak ISO ve kurulu Windows imajı doğrudan değiştirilmez.

Tarama sonrasında **Güvenli Profil** veya **Kapsamlı Profil** seçilebilir. Kapsamlı profilin ek uygulamaları kamera, iletişim, Clipchamp, Skype ve benzeri tanınan isteğe bağlı uygulamalardır; kullanacağınız uygulamaları seçimden çıkarın. Değişiklik önizlemesi paket seçimleri ve katılımsız kurulum ayarları değiştikçe yenilenir; yeni ISO üretimi son onaydan sonra başlar.

## Windows Onarım
- Hedef olarak çalışan Windows'u veya başka bir sürücüdeki çevrimdışı Windows'u seçin ve **Windows'u Tanı ve DISM ile Tara** düğmesine basın.
- DISM sağlık taramasından sonra **DISM ile Onar, Ardından SFC Çalıştır** işlemini başlatın. Çalışan Windows'ta kaynak belirtilmezse Windows'un yapılandırılmış onarım kaynağı kullanılır.
- DISM gerekli dosyaları bulamazsa aynı Windows sürüm ailesi, mimarisi ve edisyonuna uygun ISO/WIM/ESD seçin. Kaynak içindeki Windows imajı taranır ve hedefle uyumlu seçenek gösterilir. ESD kaynakları geçici WIM'e aktarılır.
- Çevrimdışı hedefte SFC, `/offbootdir` ve `/offwindir` parametreleriyle çalışır. Kaynak dosyalar ve hedef Windows değiştirileceği için doğru hedefi seçtiğinizi onaylayın.

## Kurulu Windows'a Güncelleme ve Uygulama Ekleme
- HMZtoHDD çevrimiçi Windows Update akışını uygulamanın çalıştığı Windows'a yönlendirir. HDD'de kurulu Windows şu anda başlatılmış sistemse bu akış onu günceller; başka bir Windows kurulumunu hedeflemek için o sisteme önyükleyip HMZtoHDD'yi orada çalıştırın.
- Hedef olarak çalışan Windows'tan farklı, geçerli bir çevrimdışı Windows sürücüsü seçin.
- **Microsoft Update Catalog güncellemeleri:** “Hedef Windows'u Tara” çevrimdışı imajın sürüm/mimarisini ve kurulu paketlerini okur. Listeden istediğiniz güncellemeleri işaretleyip indirin ve DISM ile ekleyin. İndirmeler SHA-256 ile doğrulanır; bazı Windows sürümlerinde gereken kontrol noktası paketleri de aynı Catalog sonucuyla indirilir.
- **OEM sürücüleri:** Üreticiyi ve bilgisayarın tam modelini girip “Sürücüleri İnternetten Tara” düğmesine basın. Sonuçlardaki model/Windows eşleşmesini kontrol edip istediğiniz sürücüleri hedefe ekleyin. Catalog'ın CAB/ZIP içindeki INF sürücülerini çevrimdışı imaja ekleyebilir; üreticiye özel `.exe` kurulum paketleri DISM sürücüsü olarak uygulanamaz.
- Güncelleme için hedef sürüm/mimariyle eşleşen `.msu` veya `.cab` paketini tek tek uygulayın. DISM uygulanabilirliği kontrol eder; bekleyen servis işlemi varsa paketi eklemez.
- Uygulama için `.appx` veya `.appxbundle` seçin; paketin istediği mimariye uygun `.appx` bağımlılıklarını ve lisans `.xml` dosyasını ekleyin. Yalnızca lisans gerektirmeyen kurumsal paketlerde “Lisansı atla” seçeneğini kullanın.
- DISM ile eklenen Appx uygulamaları yeni kullanıcı profillerine hazırlanır. Klasik `setup.exe` kurulumları çevrimdışı Windows'a bu yöntemle yüklenemez; bunlar Windows açıldıktan sonra çalıştırılmalıdır.

## Derleme & Paketleme
- **EXE + DLL Paketi (`--onedir`):**
  ```powershell
  .\build_exe.ps1
  ```
  Çıktı: `dist\HMZtoHDD\HMZtoHDD.exe` (tüm `.dll` dosyaları ve `assets\` ile aynı dizinde).
- **Inno Setup 6/7 Kurulum Sihirbazı (`Setup.exe`):**
  ```powershell
  .\build_setup.ps1
  ```
  Script uygulama paketini `dist\HMZtoHDD` dizininden alır ve Inno Setup 6/7 `ISCC.exe` ile HMZtoHDD markalı tek dosyalı Setup üretir. Yeni kurulumlar `Program Files\HMZtoHDD` içine yapılır; aynı AppId ile kurulu mevcut sürümler yükseltmede kendi dizininde kalır. [`installer\HMZtoHDD.iss`](installer/HMZtoHDD.iss) ikon ve banner kaynaklarını Setup.exe içine derler. Çıktılar: `releases\HMZtoHDD-v6.0.2763-alpha-Setup.exe`, onun `.sha256` checksum varlığı ve root'taki `release_catalog.json`.

### GitHub Release hazırlama
- `build_setup.ps1` sürüm etiketini `.iss` dosyasından okur, Release özellik kataloğunu CHANGELOG bölümünden üretir ve Setup SHA-256 checksum dosyasını oluşturur.
- Alpha etiketi `v6.0.2763-alpha` ile normal GitHub Release olarak yayımlanmalı; **Pre-release** kutusunu Beta sürümleri için kullanın. `releases` içinden `HMZtoHDD-v6.0.2763-alpha-Setup.exe`, `HMZtoHDD-v6.0.2763-alpha-Setup.exe.sha256` ve `release_catalog.json` dosyalarını Release varlığı olarak ekleyin. `release_catalog.json` proje kökünde de sürüm kataloğu olarak tutulur.
- Update sekmesinde yeni sürüm bulunduğunda uygulama bu iki varlığı kullanarak Setup'ı doğrular ve açar. Aynı `AppId` ile daha eski HMZtoHDD kurulumu varsa Inno Setup önceki dizini kullanır; bu makinede kayıtlı ilk kurulum yolu `D:\HMZtoHDD`.
- Otomatik indirme/Setup açma ve kurulumun eski dizini koruduğu akış, Release yayımlandıktan sonra uçtan uca test edilecek.

> Bu geliştirme sürümünün etiketi `6.0.2763-alpha` biçimindedir.

## Güvenlik Notu

Disk hazırlama işlemi seçili hedef diski tamamen siler. Sistem/önyükleme diski engellenir ve devam etmeden önce onay istenir. Kurulumdan önce hedef diskteki önemli verilerin yedeğini alın; bu araç Windows bölümleme ve imaj araçlarını yönetici yetkisiyle çalıştırır.

## Testler
```powershell
python -m unittest discover -s tests -v
```

## Lisans
Bu proje [GNU GPL v3.0](LICENSE) lisansı ile korunmaktadır.
