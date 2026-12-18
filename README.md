<div align="center">
  <img src="pikap_logo.png" alt="Pikap Logo" width="120" />
  <h1>Pikap — Hi-Fi Masaüstü Müzik Çalar & Stüdyo DSP</h1>
  <p>
    <strong>Türkçe</strong> · <a href="README.en.md">English</a>
  </p>
  <p>
    <strong>Çekirdeği %100 çevrim dışı çalışan, çift oynatıcılı gerçek Crossfade & Gapless motoru, Stüdyo DSP, 4-Motorlu Şarkı Tanıma ve Pikap Jam Wi-Fi Kumandası sunan modern Windows müzik çaları.</strong>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?style=for-the-badge&logo=windows" alt="Windows" />
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/UI-PySide6%20%2F%20Qt6-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6" />
    <img src="https://img.shields.io/badge/Tests-26%2F26%20Passing-10B981?style=for-the-badge" alt="Tests" />
    <img src="https://img.shields.io/badge/License-GPLv3-FF4D5E?style=for-the-badge" alt="License GPLv3" />
  </p>
</div>

---

## Ekran Görüntüleri

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_home.png" alt="Ana Sayfa (Koyu Tema)" />
      <br /><sub><b>Ana Sayfa</b> — Kişiselleştirilebilir kartlar, hızlı erişim ve yüzen cam oynatıcı</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_library.png" alt="Kitaplık ve A-Z Atlama" />
      <br /><sub><b>Kitaplık</b> — Filtre hapları, A–Z hızlı atlama, çoklu seçim ve dalga formu</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/dark_discover.png" alt="Keşfet & İndir" />
      <br /><sub><b>Keşfet & İndir</b> — Spotify/YouTube link çözümleyici, 4 motorlu şarkı tanıma ve tekilleştirme</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/light_settings.png" alt="Açık Tema & Ayarlar" />
      <br /><sub><b>Açık (Light) Tema & Ayarlar</b> — Dinamik vurgu rengi, hareketli arka plan ve TR/EN dil</sub>
    </td>
  </tr>
</table>

---

## Öne Çıkan Özellikler

### Hi-Fi Ses Motoru & Stüdyo DSP (`player.py` & `ambience_synth.py`)
- **Çift Oynatıcı ile Gerçek Crossfade & Gapless:** 10 sn ön-tamponlu boşluksuz geçiş, `0–12 sn` gerçek üst üste binen crossfade, `30 ms` anti-pop başlatma ve `120 ms` yumuşak duraklat/devam et.
- **3-Bant Stüdyo Punch DSP & True-Peak Limiter:** 10-bant PreEQ, 3-bant multiband compressor (`20–220 Hz`, `220–3600 Hz`, `3.6–20 kHz`), `-2.0 dB` headroom, `alimiter` clipping koruması, Karaoke vokal kesici (`-10.5 dB`), Sessizlik Atlama ve Uzamsal Sanallaştırıcı.
- **DJ Mix & Ton Stüdyosu:** Canlı Bas / Vokal / Tiz sürgüleri, hazır ses profilleri, Tempo (`0.75x – 1.35x`) ve BPM Akıllı Automix.
- **Sıfır Dosya Boyutlu PCM Ambiyans Sentezleyici:** Harici ses dosyası olmadan gerçek zamanlı **Analog Plak Çıtırtısı (Vinyl Crackle)** ve **Yumuşak Yağmur (Soft Rain)**.
- **Şarkı Bazlı Intro/Outro Kırpma, A–B Döngüsü, Gizli Oturum, Cihaz Bazlı Otomatik EQ Profili, Soğuk Başlangıç Devamı (200 parça)** ve **Canlı Uyku Zamanlayıcısı (`+10 dk` / `×`)**.

### Akıllı İndirme Motoru & 4-Motorlu Şarkı Tanıma (`downloader.py` & `song_recognizer.py`)
- **Tekilleştirme (`DownloadDeduplicator`):** Spotify, YouTube, VEVO, `- Topic` ve Türkçe karakter varyasyonlarını tek imzada birleştirir; kitaplıkta olan şarkının 2. kopyasını indirmez.
- **Güvenilir Kuyruk Yönetimi:** `Semaphore(2)` eş zamanlı indirme, kesin iptal & `.part` temizliği, Range-chunk devam, 3× üstel tekrar deneme ve otomatik senkron `.lrc` indirme.
- **4-Motorlu "Bu Şarkı Ne?":** Mikrofon ses dalgası veya yazılan sözlerle **Genius + YouTube Lyrics + LRCLIB + iTunes** paralel tarama ve iTunes 30 sn AAC anlık ön dinleme yedeği.
- **Çalma Listesi Takip & Senkronizasyon:** Spotify (`intl-*` / `spotify:playlist:` URI) ve YouTube listelerini takip edip yalnızca yeni eklenen şarkıları indirir.

### Modern Arayüz, Kitaplık & Lirikler (`ui/`)
- **Koyu Grafit & Açık (Light) Tema:** Sistem teması desteği (`Auto`), kapaktan dinamik vurgu rengi, 0 ms açılış teması ve HiDPI / yenileme hızı optimizasyonu.
- **Özelleştirilebilir Ana Sayfa:** 8 bölümün görünürlüğünü ve başlığını düzenleme, 4 adede kadar sabitlenmiş çalma listesi (2×2 otomatik kolaj kapak).
- **Gelişmiş Kitaplık Araçları:** Modern `EditDetailsDialog` (kapak kırpma, geri alma, mutagen UTF-8/CP1254 etiket yazma), Tek Tıkla Otomatik Etiket/Kapak Zenginleştirici, Doğal Dil Komutlu Arama (`"favorilerimi çal"`, `"90'lar"`, `"sakin rock"`), JSON & `.m3u8` yedekleme/geri yükleme.
- **Enhanced LRC & Lirik Paylaşım Kartı:** Kelime bazlı `<mm:ss.xx>` karaoke, UTF-8 BOM + CP1254 Türkçe desteği, `±ms` senkron ayarı ve yüksek çözünürlüklü paylaşım görseli.

### Pikap Jam & Güvenli Wi-Fi Kumanda (`remote_server.py`)
- **Ortak Dinleme (Pikap Jam):** Aynı Wi-Fi ağındaki telefonlardan kitaplıkta Türkçe arama (`/api/library?q=...`) ve canlı kuyruğa şarkı ekleme (`POST /api/queue?songId=...`).
- **Güvenlik Sertleştirmesi:** Varsayılan kapalı, `secrets` ile 8 karakterli kriptografik token, sabit zamanlı `hmac.compare_digest` (`401 Unauthorized`), sıfır `innerHTML` (yalnızca `createElement` + `textContent` ile DOM XSS koruması) ve güvenlik başlıkları (`nosniff`, `DENY`, `no-referrer`, `no-store`).

> **Çevrim Dışı Notu:** Çekirdek müzik çalma, kitaplık, DSP, etiket düzenleme, yedekleme ve ambiyans özellikleri **%100 çevrim dışı** çalışır. Keşfet, söz/kapak zenginleştirme ve çevrim içi radyo özellikleri isteğe bağlı internet kullanır.

---

## Kurulum & İndirme

### 1. Tek Tıkla İndirici (Windows — Önerilen)
[Releases](https://github.com/ghost14t/Pikap/releases/latest) sayfasından **`Pikap_Downloader.exe`** dosyasını indirip çalıştırın.
- En güncel `Pikap.exe` sürümünü otomatik indirir,
- `%LOCALAPPDATA%\Pikap\` klasörüne kurar,
- Masaüstü kısayolu oluşturur ve Pikap'ı başlatır.

Alternatif olarak doğrudan [Releases](https://github.com/ghost14t/Pikap/releases/latest) sayfasından taşınabilir **`Pikap.exe`** dosyasını indirip kurulumsuz çalıştırabilirsiniz.

### 2. Kaynak Koddan Çalıştırma
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### 3. EXE Derleme & Otomatik Testler
```powershell
# Tüm otomatik testleri çalıştır (26/26)
python -m unittest discover -s tests -p "test_*.py" -v

# Pikap.exe derle
pyinstaller --noconfirm Pikap.spec
```

---

## Lisans & Yasal Uyarı (Disclaimer)
- **Lisans:** Bu proje [GNU General Public License v3.0 (GPL-3.0)](LICENSE) ile lisanslanmıştır. Üçüncü parti açık kaynak bileşenler (`PySide6` — LGPLv3, `mutagen` — GPLv2, `FFmpeg` — LGPL/GPL, `yt-dlp` — Unlicense) kendi lisans koşullarına tabidir.
- **Telif & Kullanım Sorumluluğu:** Pikap, kişisel ve eğitim amaçlı geliştirilmiş kâr amacı gütmeyen bir yerel müzik çalar projesidir. İsteğe bağlı çevrim içi arama/indirme araçları yalnızca telifsiz, Creative Commons lisanslı veya kullanıcının yasal hakkına sahip olduğu içerikler için tasarlanmıştır; telifli içeriklerin izinsiz indirilmesinden kullanıcı sorumludur.
- **Marka Bildirimi:** Bu proje Spotify AB, Apple Inc., Google LLC / YouTube veya Genius ile hiçbir şekilde bağlantılı değildir ve bu kuruluşlar tarafından desteklenmemektedir. Tüm marka adları ilgili sahiplerine aittir.
