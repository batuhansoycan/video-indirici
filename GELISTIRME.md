# Geliştirme notları

Kullanıcıya yönelik açıklama README.md'de. Bu dosyada kararlar, iç yapı ve test kaydı var.

## Yapı
| Dosya | Görevi |
|---|---|
| `video_indirici.py` | Tüm program (CustomTkinter arayüzü + yt-dlp yönetimi). `SURUM` sabiti sürüm numarasıdır. |
| `VideoIndirici.spec` | PyInstaller yapılandırması, tek dosyalık exe üretir |
| `.github/workflows/yayinla.yml` | `v*` etiketi gönderilince exe'yi derleyip Releases'a koyar |
| `simge.ico` / `araclar/simge_uret.py` | Program simgesi ve onu üreten betik |

## Çalışma mantığı
- **Araç klasörü:** `%LOCALAPPDATA%\VideoIndirici`
- **ffmpeg / Deno:** Sırayla araç klasörüne, PATH'e ve winget klasörüne bakılır. Hiçbirinde yoksa resmi kaynaktan zip olarak indirilip sadece exe dosyaları çıkarılır.
  - ffmpeg kaynağı: yt-dlp/FFmpeg-Builds (gpl, win64)
  - Deno kaynağı: denoland/deno latest
- **yt-dlp:** Resmi tek dosyalık sürüm (`yt-dlp`, aslında bir zip) `yt-dlp.zip` olarak saklanır ve `sys.path`'e eklenip içe aktarılır. Her açılışta GitHub API'deki son etiket, `yt-dlp.surum` dosyasındakiyle karşılaştırılır, farklıysa yenisi indirilir. YouTube çözücüsü (yt-dlp-ejs) bu dosyanın içinde geliyor.
- **Exe'de yt-dlp yok:** Spec dosyası yt-dlp'yi sadece bağımlılıklarını toplamak için analiz eder, sonra kendisini paketten çıkarır. Böylece exe yeniden derlenmeden yt-dlp güncel kalır. Yeni bir yt-dlp sürümü exe'de olmayan bir standart kütüphane modülü isterse "yt-dlp yüklenemedi" hatası çıkar. Çözümü: spec'teki `gizli` listesine o modülü ekleyip yeni sürüm yayınlamak.
- **Programın kendi güncellemesi:** Açılışta `batuhansoycan/video-indirici` reposunun son release'ine bakılır. Etiketi `SURUM`'dan büyükse ve içinde `VideoIndirici.exe` varsa yeşil düğme görünür. Tıklanınca:
  1. Yeni exe `.new` olarak indirilir.
  2. Çalışan exe `.old` olarak yeniden adlandırılır (Windows buna izin veriyor).
  3. `.new` dosyası asıl adı alır, yeni exe başlatılır.
  4. Bir sonraki açılışta `.old` silinir.
- **Ses formatı:** Format kuralı `bv*+ba[ext=m4a]/bv*+ba/b`. AAC ses tercih edilir ki MP4 her oynatıcıda sesli açılsın.
- **Test modu:** `VideoIndirici.exe --smoke <link> <klasör> video|ses <kayıt.txt>` pencereyi gizler, indirir, kapanır.
  - Ortam değişkenleri: `VIDEO_INDIRICI_TEMIZ=1` sistemdeki araçları yok sayar, `VIDEO_INDIRICI_ARAC=<klasör>` ayrı bir araç klasörü kullanır.

## Yeni sürüm yayınlama
1. `video_indirici.py` içindeki `SURUM` değerini artır (ör. `1.0.1`).
2. Değişikliği commit edip push et.
3. Etiketi oluşturup gönder: `git tag v1.0.1` ve ardından `git push origin v1.0.1`.
4. GitHub Actions exe'yi derleyip Releases'a koyar (~3 dk). Etiket ile `SURUM` farklıysa iş akışı durur.
5. Programı kullananlar bir sonraki açılışta "Güncelle" düğmesini görür.

## Sürümler
- **v1.0.0:** İlk sürüm. Yeniden başlatma hatası var, kimse indirmeden 1.0.1 çıktı.
- **v1.0.1:** Güncelleme sonrası yeniden başlatma düzeltildi, MP3 durum yazısı düzeltildi, `--smoke … guncelle` test modu eklendi.

## Kararlar
- **2026-12-07:**
  - **Yerel masaüstü programı:** VPS'te web arayüzü yerine bu seçildi, çünkü YouTube veri merkezi IP'lerini engelliyor.
  - **ffmpeg exe'ye gömülmedi:** Hem lisansı (GPL) hem boyutu nedeniyle ilk açılışta indiriliyor.
  - **Açık repo, MIT lisansı:** Arkadaşlara link atarak dağıtılabilsin diye. Commit'lerde GitHub'ın noreply e-postası kullanılıyor.

## Bilinen durumlar
- En yüksek kalite çoğunlukla AV1 kodekli. Oynamazsa AV1 Video Extension ya da VLC gerekiyor.
- Exe imzasız olduğu için SmartScreen uyarısı çıkıyor. PyInstaller exe'lerini bazı antivirüsler yanlışlıkla işaretleyebiliyor.
- İptal edilen indirmeden `.part` dosyası kalabilir.

## Test kaydı
- **2026-12-07, Python ile:**
  - 4K video (LXb3EKWsInQ): seçilen format 701+140 = 3840×2160 AV1 + AAC. 8 sn'lik parça MP4'e birleştirildi ✓
  - Kısa video (jNQXAC9IVRw): MP4 ✓, MP3 ✓
- **2026-12-07, exe (19 MB), sistem araçları yok sayılarak boş klasörle:**
  - ffmpeg, Deno ve yt-dlp 2026.12.06 otomatik indirildi ✓
  - MP4 birleştirme ✓, MP3 ✓
  - İkinci açılışta hiçbir şey tekrar indirilmedi ✓
- **2026-12-07, kendi kendini güncelleme:**
  - **0.9.9 → 1.0.0 (hata):** Exe değişti, ama yeni exe eski işlemin alt işlemi gibi açıldı ve eski işlem arkada asılı kaldı. Sebep: PyInstaller ≥6.9'da kendini yeniden başlatan uygulama `PYINSTALLER_RESET_ENVIRONMENT=1` vermeli. 1.0.1'de düzeltildi.
  - **1.0.0 → 1.0.1 (düzeltilmiş kodla):** Eski işlem kapandı, yeni sürüm bağımsız açıldı, `.old` silindi. Dosya, release'teki sha256 ile birebir aynı ✓
  - **Test notu:** PowerShell'de `Start-Process -Wait` alt işlemleri de beklediği için güncelleme testinde asılı kalır. `-PassThru` + `WaitForExit` kullan.
- **2026-12-07, kurulum:** 1.0.1, `%LOCALAPPDATA%\Programs\VideoIndirici` klasörüne kuruldu ve masaüstü kısayolu buna bağlandı. Gerçek ortamda indirme testi ✓

## Fikirler (sonraki sürüm)
- Kalite seçimi (1080p'ye sınırlama, daha küçük dosya)
- Altyazı indirme
- Birden çok linki sıraya alma
- Tarayıcı çerezi seçeneği ("bot değilim" hatası için)
