# Changelog

## v5.0.2195 (Alpha — NT 5.0 Build 2195)
- **ISO Düzenleyici yenilendi:** Önce ISO ve seçilen Windows sürümünün Appx kataloğu taranır; bilinen isteğe bağlı uygulamalar kaldırma adayı, sistem ve bilinmeyen paketler korunan olarak işaretlenir. Seçimler yalnızca yeni oluşturulan ISO'ya uygulanır; kaynak ISO korunur.
- **Offline Appx temizliği yenilendi:** Paket listesi sınıflandırılır; kaldırma işlemi öncesinde isteğe bağlı paketler tekrar doğrulanır ve DISM hataları kullanıcıya bildirilir.
- **ESD/WIM işleme:** ESD sürümleri geçici çalışma WIM'ine aktarılır ve indeks/ad eşleşmesi doğrulanır. ISO düzenleme akışı ve HMZtoHDD kurulum metinleri README'de açıklandı.
- **Kurulu Windows bakımı:** Çevrimdışı Windows'a `.msu`/`.cab` güncellemesi ekleme ve `.appx`/`.appxbundle` uygulamalarını bağımlılık/lisans dosyalarıyla yeni kullanıcılar için provision etme eklendi. Çalışan Windows hedef olarak reddedilir.
- **Çevrimiçi Windows Update:** Çalışan Windows, WUA üzerinden taranıp güncellenebilir; bulunan güncellemeler, indirme/kurulum sonuçları ve yeniden başlatma gereksinimi loga yazılır. Tek dosyalı Setup derlemesine HMZtoHDD ikon/banner varlıkları gömülür.
- **Setup gereksinim sayfası:** Yerleşik araç listesi artık HMZtoHDD'nin ihtiyaç duyduğu Windows bileşenleri ve opsiyonel ISO motoruyla ilgili. ISO motoru eksikse resmi Microsoft Windows ADK indiricisini indirme ve Deployment Tools kurulumunu başlatma seçeneği sunulur.
- İlk Alpha sürümü (Windows 2000 `NT 5.0` / `Build 2195` sürüm şeması).
- **HDD / SSD Direkt Kurulum:** ISO/WIM/ESD okuma, `DiskPart` (UEFI/GPT & Legacy/MBR), `DISM /Apply-Image` canlı yüzde takibi, `BCDBoot` ve sistem diski silme koruması.
- **ISO Düzenleyici:** ISO çıkarma, `autounattend.xml` (TPM 2.0 / Secure Boot / RAM / CPU / MSA bypass) üretimi ve `oscdimg`/`xorriso` ile yeniden bootable ISO derleme.
- **Offline Windows Düzenleyici:** `.inf` sürücü enjeksiyonu, Offline Registry ince ayarları ve Appx bloatware temizliği.
- **Arayüz & Dağıtım:** PySide6 koyu tema, özel logo/ikonlar, otomatik UAC yönetici yükseltme, `--onedir` DLL paketi, Güncelleme & Hakkında sekmeleri ve Inno Setup 7 kurulum paketi.
- Mevcut bölüm kurulumunda hedef disk kimliği, bölüm aidiyeti ve dosya sistemi doğrulanır; aktif sistem/önyükleme diski tüm kurulum modlarında reddedilir.
- Komut iptali, alt süreçten yeni çıktı beklemeden işlenir. Güncelleme sekmesi sürüm sayfası açtığını ve otomatik kurulum yapmadığını açıkça belirtir.
