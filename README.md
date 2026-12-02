# HMZtoHDD

Ücretsiz ve açık kaynaklı HMZtoHDD; Windows kurulumu, ISO düzenleme ve çevrimdışı sistem özelleştirme aracıdır. Pencere başlığı **HMZtoHDD** olarak ayarlanmıştır. Proje `Python 3.13` ve `PySide6` kullanır.

Uygulama sürümü `5.0.2195`; proje içindeki NT sürüm şeması `NT 5.0 • Build 2195 Alpha` olarak kalır.

## Özellikler
- **HDD / SSD'ye Direkt Kurulum:** USB/DVD olmadan `.iso`, `install.wim` veya `install.esd` dosyasından doğrudan hedef diske/bölüme Windows kurulumu (`DiskPart` + `DISM` + `BCDBoot`). Aktif sistem/önyükleme diski hedef olarak reddedilir; mevcut bölüm modunda sürücü harflerinin seçili diskte olduğu, dosya sistemleri ve disk kimliği işlem öncesinde doğrulanır.
- **ISO Düzenleyici:** Seçilen ISO'nun Windows sürümlerini ve her sürümün kendi Appx paketlerini DISM ile tarar. Yalnızca bilinen isteğe bağlı uygulamaları kaldırma adayı gösterir; Windows bileşenlerini ve tanınmayan paketleri korur. Seçilen paketleri ISO'nun çalışma kopyasından kaldırır, isteğe bağlı `autounattend.xml` ekler ve `oscdimg.exe` / `xorriso` ile bootable ISO üretir. Kaynak ISO değişmez. `install.esd` düzenlenirken sürümler WIM çalışma kopyasına aktarılır; bu işlem için ISO boyutuna ek olarak ciddi boş disk alanı gerekebilir.
- **Kurulu Windows Düzenleyici:** HMZtoHDD'nin çalıştığı Windows'ta Windows Update Agent ile çevrimiçi güncelleme tarama, indirme ve kurma. Ayrıca başka bir sürücüdeki çevrimdışı Windows için `.inf` sürücü enjeksiyonu, Registry ince ayarları, Appx paket tarama/temizliği, `.msu`/`.cab` güncelleme uygulama ve `.appx`/`.appxbundle` uygulamalarını bağımlılık/lisans dosyalarıyla yeni kullanıcılar için hazırlama. Çevrimdışı güncelleme paketinin hedef Windows sürümü ve mimarisiyle uyumlu olması gerekir.
- **Güncelleme & Sistem Araçları:** Uzak sürüm kontrolü (yeni sürümde indirme sayfasını açar; otomatik kurulum yapmaz) ve `DISM`, `DiskPart`, `BCDBoot`, `REG`, `oscdimg`/`xorriso` hazırlık durumu taraması.
- **Otomatik UAC & Modern Arayüz:** Açılışta otomatik Yönetici yetkisi yükseltme, özel logo/ikonlar ve pencere boyutuna uyumlu kaydırılabilir koyu tema.

Setup, uygulamanın paketle birlikte gelen Python/Qt/C++ çalışma dosyalarını ayrıca kurdurmaz. HMZtoHDD'nin kullandığı PowerShell, DISM, DiskPart, BCDBoot, REG ve Robocopy gibi Windows bileşenlerini ve opsiyonel ISO derleyicisini kontrol eder. ISO derleyicisi yoksa Setup isteğe bağlı olarak Microsoft Windows ADK Deployment Tools indiricisini indirip kullanıcıya çalıştırabilir; ADK'nin ek bileşenleri Microsoft sunucularından indirilir.

## Kurulum & Çalıştırma (Geliştirici)
```powershell
pip install -r requirements.txt
python main.py
```
> **Not:** Geliştirme/test sırasında UAC penceresini atlamak için `python main.py --no-uac` kullanabilirsiniz.

## ISO Düzenleme Akışı
1. Kaynak Windows ISO'sunu seçip **ISO'yu Tara** düğmesine basın.
2. Düzenlenecek Windows sürümünü seçin. Paket listesi o sürümün içinden okunur; her sürüm ayrı taranır.
3. Kaldırma önerilerini gözden geçirin. Bilinmeyen ve sistem bağımlılığı olabilecek paketler otomatik olarak korunur.
4. Boş bir çalışma klasörü ve yeni bir `.iso` çıktı yolu seçip düzenlenmiş ISO'yu oluşturun.

ESD içeren ISO'larda DISM, seçili sürümü tarama için geçici WIM'e aktarır; düzenleme sırasında bütün sürümler WIM çalışma kopyasına aktarılıp indeks adları doğrulanır. Kaynak ISO ve kurulu Windows imajı doğrudan değiştirilmez.

## Kurulu Windows'a Güncelleme ve Uygulama Ekleme
- HMZtoHDD çevrimiçi Windows Update akışını uygulamanın çalıştığı Windows'a yönlendirir. HDD'de kurulu Windows şu anda başlatılmış sistemse bu akış onu günceller; başka bir Windows kurulumunu hedeflemek için o sisteme önyükleyip HMZtoHDD'yi orada çalıştırın.
- Hedef olarak çalışan Windows'tan farklı, geçerli bir çevrimdışı Windows sürücüsü seçin.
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
  Script uygulama paketini `dist\HMZtoHDD` dizininden alır ve Inno Setup 6/7 `ISCC.exe` ile HMZtoHDD markalı tek dosyalı Setup üretir. Yeni kurulumlar `Program Files\HMZtoHDD` içine yapılır; mevcut kurulumlar yükseltme sırasında kendi dizininde kalır. [`installer\HMZtoHDD.iss`](installer/HMZtoHDD.iss) ikon ve banner kaynaklarını Setup.exe içine derler. Çıktı: `releases\HMZtoHDD-v5.0.2195-alpha-Setup.exe`.

> Mevcut sürüm numarası `5.0.2195` olarak korunur; kurulum paketindeki Alpha sürüm etiketi de değişmez.

## Güvenlik Notu

Disk hazırlama işlemi seçili hedef diski tamamen siler. Sistem/önyükleme diski engellenir ve devam etmeden önce onay istenir. Kurulumdan önce hedef diskteki önemli verilerin yedeğini alın; bu araç Windows bölümleme ve imaj araçlarını yönetici yetkisiyle çalıştırır.

## Testler
```powershell
python -m unittest discover -s tests -v
```

## Lisans
Bu proje [GNU GPL v3.0](LICENSE) lisansı ile korunmaktadır.
