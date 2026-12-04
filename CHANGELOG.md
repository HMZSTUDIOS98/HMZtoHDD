# Changelog

## v5.0.6485-alpha (Alpha — NT 5.0 Build 6485)

### Bu sürümde neler var?
- **HDD/SSD'ye doğrudan Windows kurulumu:** Windows imajı hedef diske uygulanır. Kurulumdan sonraki ilk açılışta normal Windows OOBE'si, bölge ve klavye adımlarıyla başlar. İsteğe bağlı katılımsız kurulum bu adımları atlayıp yerel hesap oluşturabilir.
- **Windows 11 optimizasyon seçeneği:** Tanınan isteğe bağlı tüketici uygulamalarını ve belirli tanılama hizmetlerini hedefler; temel Windows ve Update hizmetlerini topluca kapatmaz.
- **Çalışan Windows güncellemesi:** Windows Update Agent üzerinden çalışan Windows için tarama, indirme ve kurma akışı bulunur. Eksik `run_powershell` içe aktarımı düzeltildi.
- **Çevrimdışı Windows bakımı:** Hedef Windows'un sürüm/build/mimari/KB bilgilerini okuyup Microsoft Update Catalog'da güncelleme arar; seçilen paketleri indirip doğrulayarak DISM ile uygular. Üretici/modelle OEM sürücüleri aranabilir ve seçilen sürücüler çevrimdışı Windows'a eklenebilir.
- **Windows onarımı:** Çalışan veya çevrimdışı Windows'ta DISM sağlık taraması ve onarımı, ardından SFC çalıştırılabilir. Gerekirse uyumlu ISO/WIM/ESD onarım kaynağı seçilir.
- **ISO düzenleme:** Güvenli/kapsamlı temizleme profilleri, değişiklik önizlemesi ve yeni ISO üretimi bulunur; kaynak ISO korunur.
- **Setup güncelleme ve onarımı:** Uygulama güncellemesi/onarımında gereksiz Setup sayfaları atlanır ve mevcut kurulum dizini korunur. Derleme Setup checksum'u ve `release_catalog.json` üretir.
- **Sürüm kimliği:** Uygulamanın Hakkında bölümü ve Setup, `NT 5.0 Build 6485 Alpha` bilgisini gösterir.

### Bu sürümde neler yok?
- **USB'den başlatılan klasik Windows Setup akışı:** HDD/SSD'ye doğrudan kurulum, WinPE/USB kurulum medyası oluşturmaz. Windows hedef diske uygulandıktan sonra ilk açılış OOBE'si gösterilir. ISO düzenleyici ayrıca boot edilebilir ISO üretebilir.
- **Tüm Windows bileşenlerini kaldıran optimizasyon:** Optimizasyon yalnızca listelenen isteğe bağlı uygulama ve hizmetlerle sınırlıdır; her gereksiz görünen bileşeni otomatik silmez.
- **Otomatik OEM sürücüsü seçimi:** Catalog sonuçlarını kullanıcı inceler ve uygulanacak sürücüleri kendisi seçer; her model için bütün sürücülerin bulunacağı garanti edilmez.

### Yayın sonrası doğrulama
- Uygulama içi güncellemenin yayımlanmış GitHub Release'ten Setup'ı indirip checksum'u doğrulaması ve mevcut kurulumu güncellemesi henüz uçtan uca doğrulanmadı.
