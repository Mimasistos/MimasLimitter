<p align="center">
  <img src="docs/logo.png" width="128" alt="MimasLimitter logosu">
</p>

<h1 align="center">MimasLimitter</h1>

<p align="center">
  Windows için uygulama bazlı indirme/yükleme hız sınırlayıcı ve ağ engelleyici.<br>
  Kendi hız ayarı olmayan programların bant genişliğini tek tıkla kontrol altına alın.
</p>

<p align="center">
  <img src="docs/screenshot.png" alt="MimasLimitter ekran görüntüsü">
</p>

## Özellikler

- **Canlı aktivite** – ağ kullanan her uygulama simgesi, adı, bağlantı sayısı ve anlık hızıyla listelenir; kullanım çubukları en çok trafik yapanı bir bakışta gösterir.
- **Hız sınırı** – indirme ve yükleme için ayrı ayrı; 64 KB/s – 100 MB/s arası kaydırıcı ya da elle değer (`750k`, `5m`).
- **Engelleyici** – bir uygulamanın gelen, giden veya tüm trafiğini keser.
- **Bağlantı yönetimi** – uygulamanın açık bağlantılarını uzak adres, durum ve hızlarıyla görür; tek tek ya da toplu olarak kesebilirsiniz.
- **Trafik grafikleri** – sistem ve uygulama bazında son 10 dakika; üstte canlı hız kartları.
- **Kurallar** – şu an çalışmayan programlara da önceden kural tanımlanabilir; kurallar programın tüm süreçlerine birlikte uygulanır.
- **Ana anahtarlar** – Sınırlayıcı ve Engelleyici'yi tek tıkla tamamen açıp kapatın.
- **5 tema** – Mimas Gecesi, Grafit, Nebula, Kutup ve Kum Tepesi; Ayarlar'dan tek tıkla değişir.
- Bayt / bit / KB/s / MB/s birim seçimi, rahat/kompakt liste, arama, filtreler, sağ tık menüsü, yüksek DPI desteği.

<p align="center">
  <img src="docs/themes.png" alt="MimasLimitter temaları">
</p>

## Kurulum

[Releases](../../releases) sayfasından `MimasLimitter-Setup-x.y.z.exe` dosyasını indirip çalıştırın. Kurulum klasörünü sihirbazda seçebilirsiniz.

> Program, paketleri yakalamak için yönetici yetkisi ister. İmzasız olduğu için Windows SmartScreen uyarı verebilir: **Ek bilgi → Yine de çalıştır**.

### Kaynaktan çalıştırma

```powershell
python -m pip install -r requirements.txt
python mimaslimitter.py
```

Python 3.10+ ve 64-bit Windows 10/11 gerekir.

### Kurulum dosyasını derleme

```powershell
python -m pip install -r requirements.txt pyinstaller
winget install JRSoftware.InnoSetup
powershell -ExecutionPolicy Bypass -File build\build.ps1
```

Çıktı `dist\` klasörüne yazılır.

## Nasıl çalışır?

1. [WinDivert](https://reqrypt.org/windivert.html) sürücüsü bilgisayarın TCP/UDP paketlerini kullanıcı alanına yönlendirir.
2. Her paketin yerel portu, Windows bağlantı tablosu üzerinden ait olduğu programa eşlenir.
3. Sınırı olan programların paketleri bir *token bucket* kuyruğunda bekletilip belirlenen hızda geri gönderilir. Kuyruk dolarsa paket düşürülür ve TCP hızını kendiliğinden ayarlar.
4. Engellenen yöndeki paketler hiç geri gönderilmez.

Program kapandığında sürücü bırakılır ve trafik normale döner.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| "WinDivert açılamadı" | Programı yönetici olarak çalıştırın; antivirüste kurulum klasörünü istisnaya ekleyin. |
| Sürücü yüklenmiyor | *Windows Güvenliği → Cihaz güvenliği → Çekirdek yalıtımı → Bellek bütünlüğü* sürücüyü engelliyor olabilir. |
| Yeni bağlantı ilk anda sınırsız | Bağlantı tablosu ~0,5 sn aralıkla yenilenir; bu kısa gecikme normaldir. |

Ayarlar `%APPDATA%\MimasLimitter\config.json` dosyasında tutulur.

## Bileşenler

- [WinDivert](https://github.com/basil00/WinDivert) – paket yakalama (LGPLv3 / GPLv2)
- [pydivert](https://github.com/ffalcinelli/pydivert) – WinDivert için Python bağlayıcısı
- [psutil](https://github.com/giampaolo/psutil) – süreç ve bağlantı bilgisi
- [Pillow](https://python-pillow.org) – simge işleme

## Lisans

[MIT](LICENSE)
