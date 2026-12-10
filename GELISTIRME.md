# Geliştirme notları

Kullanıcıya yönelik açıklama README.md'de. Bu dosyada kararlar, iç yapı ve test kaydı var.

## Yapı
| Dosya | Görevi |
|---|---|
| `video_indirici.py` | Tüm program (CustomTkinter arayüzü + yt-dlp yönetimi). `SURUM` sabiti sürüm numarasıdır. |
| `baslatici.py` | Exe'nin giriş noktası (açıcı). İndirilmiş kod sağlamsa onu, değilse exe'deki gömülü kodu çalıştırır. `CEKIRDEK` = exe'nin sürümü. |
| `VideoIndirici.spec` | PyInstaller yapılandırması, tek dosyalık exe üretir (giriş: `baslatici.py`, `video_indirici.py` gömülü) |
| `.github/workflows/yayinla.yml` | `v*` etiketi gönderilince exe'yi derleyip Releases'a koyar |
| `simge.ico` / `araclar/simge_uret.py` | Program simgesi ve onu üreten betik |

## Çalışma mantığı
- **Araç klasörü:** `%LOCALAPPDATA%\VideoIndirici`
- **ffmpeg / Deno:** Sırayla araç klasörüne, PATH'e ve winget klasörüne bakılır. Hiçbirinde yoksa resmi kaynaktan zip olarak indirilip sadece exe dosyaları çıkarılır.
  - ffmpeg kaynağı: yt-dlp/FFmpeg-Builds (gpl, win64)
  - Deno kaynağı: denoland/deno latest
- **yt-dlp:** Resmi tek dosyalık sürüm (`yt-dlp`, aslında bir zip) `yt-dlp.zip` olarak saklanır ve `sys.path`'e eklenip içe aktarılır. Her açılışta GitHub API'deki son etiket, `yt-dlp.surum` dosyasındakiyle karşılaştırılır, farklıysa yenisi indirilir. YouTube çözücüsü (yt-dlp-ejs) bu dosyanın içinde geliyor.
- **Exe'de yt-dlp yok:** Spec dosyası yt-dlp'yi sadece bağımlılıklarını toplamak için analiz eder, sonra kendisini paketten çıkarır. Böylece exe yeniden derlenmeden yt-dlp güncel kalır. Yeni bir yt-dlp sürümü exe'de olmayan bir standart kütüphane modülü isterse "yt-dlp yüklenemedi" hatası çıkar. Çözümü: spec'teki `gizli` listesine o modülü ekleyip yeni sürüm yayınlamak.
- **Kendini kurma (v1.0.2+):** Exe `%LOCALAPPDATA%\Programs\VideoIndirici` dışından açılırsa:
  1. Oraya kopyalanır. Zaten kuruluysa üzerine yazılmaz, kurulu kopya kendini günceller.
  2. Masaüstü ve Başlat menüsüne kısayol eklenir. Klasör yolları `SHGetFolderPathW` ile Windows'tan sorulur, çünkü iş bilgisayarlarında masaüstü çoğu zaman OneDrive'a taşınmıştır.
  3. Kısayol PowerShell + WScript.Shell ile yapılır. Komut, Türkçe karakter bozulmasın diye `-EncodedCommand` ile verilir. PowerShell kısıtlıysa yedek olarak `.url` kısayolu yazılır.
  4. Kurulu kopya `--kuruldu` ile açılır ve "Kurulum tamam" kartını gösterir.
  - Kurulu exe ilk kez açıldığında (ör. eski sürümden güncellenince) eksik kısayollar bir kere tamamlanır. Ayardaki `kisayol_kontrol` bayrağı bunu tek seferle sınırlar.
  - Test ortam değişkenleri: `VIDEO_INDIRICI_KURULUM`, `VIDEO_INDIRICI_MASAUSTU` (kısayol sadece buraya yazılır), `VIDEO_INDIRICI_SURUM` (sürümü eski göstermek için).
- **Güncelleme bildirimi (v1.0.2+, v1.0.4'te düzeltildi):** Sol altta tek seferlik kayarak beliren kart çıkar. İçinde release açıklamasındaki ilk 4 "- " maddesi ve **Güncelle / Sonra** düğmeleri var. "Sonra" kartı kapatır, bir sonraki açılışta tekrar sorulur (sağ üst düğme yok, kullanıcı istemiyor).
- **Program ekle veya kaldır kaydı (v1.0.5+):** Kurulu kopya her açılışta `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\VideoIndirici` anahtarını yazar/günceller: ad, sürüm, yayımcı, simge, klasör, boyut (exe + araç klasörü, KB), `NoModify/NoRepair=1`, `UninstallString = "<exe>" --kaldir`. HKCU olduğu için yönetici izni gerekmez. Güncellemeden sonra yeni exe aynı yerden açıldığı için listedeki sürüm kendiliğinden güncellenir.
- **Kaldırma (`--kaldir`):** Başka açık Video İndirici varsa (tasklist; bizim PID ve ebeveyn hariç) "önce kapat" uyarısı verir. Değilse onay sorar, sonra kısayolları (.lnk/.url), araç klasörünü, ayar klasörünü ve kayıt anahtarını siler. Program klasörü, exe çalışırken silinemediği için gizli bir `cmd` döngüsüyle silinir: saniyede bir `rmdir` dener, klasör gidince çıkar (en fazla ~30 sn). Komut doğrudan komut satırıyla verilir (dosyaya yazılmaz), Türkçe karakterli yollar bozulmasın diye.
  - **Hata/ders:** İlk denemede `DETACHED_PROCESS` bayrağı kullanıldı. Konsolsuz cmd'de `ping` hata verip döngü hemen bitti, klasör silinmedi. Sadece `CREATE_NO_WINDOW` (gizli konsol) ile çalışıyor.
  - Test bayrakları: `--sessiz` (soru sormadan kaldırır), `VIDEO_INDIRICI_KAYIT` (kayıt anahtarı adı), `APPDATA` (ayar klasörü yerini değiştirmek için).
- **Programın kendi güncellemesi:** Açılışta `batuhansoycan/video-indirici` reposunun son release'ine bakılır. Etiketi `SURUM`'dan büyükse ve içinde `VideoIndirici.exe` varsa sol alt kart çıkar. "Güncelle"ye basılınca:
  1. Yeni exe `.new` olarak indirilir.
  2. Çalışan exe `.old` olarak yeniden adlandırılır (Windows buna izin veriyor).
  3. `.new` dosyası asıl adı alır, yeni exe başlatılır.
  4. Bir sonraki açılışta `.old` silinir.
- **Ses formatı:** Format kuralı `bv*+ba[ext=m4a]/bv*+ba/b`. AAC ses tercih edilir ki MP4 her oynatıcıda sesli açılsın.
- **Kalite seçimi (v1.0.6+):** Format kuralı aynı kalıyor, `format_sort` (yt-dlp `-S`) ekleniyor. Sıralama formatları silmez, öncelik verir:
  - `res:1080` → 1080p'yi aşmayan en büyük; hiç yoksa en küçük. `res` kısa kenar olduğu için dikey video (1080×1920) 1080p sayılır. `height<=1080` filtresi olsaydı dikeyde 608×1080 inerdi (simülasyonla görüldü).
  - Uyumlu → `vcodec:h264` listenin başına konur: önce H.264. YouTube H.264'ü en fazla 1080p veriyor, bu yüzden "Uyumlu" + "En yüksek" = 1080p H.264.
  - Seçim `ayarlar.json`'da (`kalite`, `uyumlu`). Ses seçiliyken menü kapalı. Bitince kayıtta "1080p · H.264" (kısa kenar + `kodek_adi`).
- **Test modu:** `VideoIndirici.exe --smoke <link> <klasör> video|ses <kayıt.txt>` pencereyi gizler, indirir, kapanır. Biçim `video:720:h264` gibi verilebilir (kalite + uyumlu). Test modu ayarları kaydetmez.
  - Ortam değişkenleri: `VIDEO_INDIRICI_TEMIZ=1` sistemdeki araçları yok sayar, `VIDEO_INDIRICI_ARAC=<klasör>` ayrı bir araç klasörü kullanır.

## Yeni sürüm yayınlama
1. `video_indirici.py` içindeki `SURUM` değerini artır (ör. `1.0.3`). Ardından `DEGISIKLIKLER.md`'ye `## v1.0.3` bölümünü ve kullanıcı dilinde "- " maddelerini ekle. Bölüm yoksa iş akışı durur. Bu maddeler programdaki kartta görünür.
2. Değişikliği commit edip push et.
3. Etiketi oluşturup gönder: `git tag v1.0.1` ve ardından `git push origin v1.0.1`.
4. GitHub Actions sürümü Releases'a koyar: `program.py`, `program.json`, `cekirdek.txt` ve exe. Çekirdek değişmediyse exe derlenmez, önceki sürümün exe'si birebir kopyalanır (aşağıda "Sabit exe"). Etiket ile `SURUM` farklıysa iş akışı durur.
   - Kod exe'de olmayan bir modül kullanmaya başladıysa: spec'e ekle, `baslatici.CEKIRDEK` ve `video_indirici.GEREKEN_CEKIRDEK`'i birlikte artır (yeni exe derlenir).
5. Programı kullananlar bir sonraki açılışta sol altta "Yeni sürüm hazır" kartını görür.

## Sürümler
- **v1.0.0:** İlk sürüm. Yeniden başlatma hatası var, kimse indirmeden 1.0.1 çıktı.
- **v1.0.1:** Güncelleme sonrası yeniden başlatma düzeltildi, MP3 durum yazısı düzeltildi, `--smoke … guncelle` test modu eklendi.
- **v1.0.2:** Kendini kurma ve kısayol eklendi (kullanıcı iş bilgisayarına kurunca masaüstünde simge olmadığını fark etti). Sol alt güncelleme kartı eklendi. Sürüm notları `DEGISIKLIKLER.md`'den geliyor.
- **v1.0.3:** İndirilenler'deki eski exe güncellenip kendini kurunca yanında `.old` kalıyordu. Sebep: `kendini_kur()` normal `.old` temizliğinden önce çıkıyordu. Artık `.old` kendini kurma adımında da siliniyor.
- **v1.0.4:**
  - **Hata:** 1.0.2–1.0.3'te güncelleme kartı hiç çıkmıyordu. Sebep: kart genişliğini sabitlemek için son anda `place(width=330)` eklenmişti. CustomTkinter buna `ValueError` veriyor. Hata `_olaylari_isle` içinde yakalanmadığı için döngü yeniden kurulmadı. Sonuç: kart yok, düğme yok, sonraki tüm mesajlar (indirme ilerlemesi dahil) işlenmiyor. Ekran görüntüsü bu değişiklikten ÖNCE alınmıştı, değişiklikten sonra tekrar bakılmadı.
  - **Düzeltme:** Genişlik başlık etiketine verildi (`CTkLabel(width=300)`). Döngü her mesajı ayrı `try` içinde işliyor. Sağ üst düğme kaldırıldı (kullanıcı istemiyor), "Sonra" sonraki açılışa erteliyor.
  - **1.0.2/1.0.3 kurtarma:** O sürümler kendini güncelleyemiyor, kullanıcı exe'yi linkten tekrar indirip açmalı. Bunun için `kendini_kur` artık kurulu sürüm daha eskiyse üzerine yazıyor. Kurulu sürüm `surum.txt` dosyasından okunuyor. Dosya yoksa (1.0.2/1.0.3 kurulumu) eski sayılıyor.

- **v1.0.6:** Kalite seçimi + Uyumlu (H.264). Defender yanlış alarmına karşı: exe'ye dosya bilgileri (spec'te `VSVersionInfo`, sürüm SURUM'dan okunur), CI'da açıcı kaynaktan derleniyor (`PYINSTALLER_COMPILE_BOOTLOADER=1`, `--no-binary=pyinstaller`), yayından önce Defender taraması (virüs derse release oluşmaz).
- **v1.0.5:** "Program ekle veya kaldır" listesine kayıt ve `--kaldir` ile kaldırma eklendi (kullanıcı listede görmediğini sordu).
- **v1.0.7:** Yeni koyu arayüz (21st.dev sunumundan beş öneri: kuyruk, ilerleyen düğme, zengin önizleme + boyut, pano + sürükle-bırak, bitti bildirimi; küçük dokunuşlar) + sabit exe / indirilen kod yapısı (çekirdek 1). Exe'ye Pillow ve tkinterdnd2 girdi.

## Kararlar
- **2026-12-07:**
  - **Yerel masaüstü programı:** VPS'te web arayüzü yerine bu seçildi, çünkü YouTube veri merkezi IP'lerini engelliyor.
  - **ffmpeg exe'ye gömülmedi:** Hem lisansı (GPL) hem boyutu nedeniyle ilk açılışta indiriliyor.
  - **Açık repo, MIT lisansı:** Arkadaşlara link atarak dağıtılabilsin diye. Commit'lerde GitHub'ın noreply e-postası kullanılıyor.

## Test kaydı (v1.0.2)
- Kart görünümü: Python ile açılıp ekran görüntüsü alındı. Kart genişliği yazıya göre değişiyordu, `place(width=330)` ile sabitlendi.
- Kurulum: İndirilenler benzeri klasörden açılan exe kurulum klasörüne kopyalandı, masaüstüne `.lnk` eklendi (hedef ve simge doğru), kurulu kopya `--kuruldu` ile açıldı ✓
- Uçtan uca (iş bilgisayarı senaryosu): İndirilenler'deki 1.0.1 → Güncelle → 1.0.2 → kendini kurdu, kısayol eklendi, kurulu kopya açıldı. Exe, release'teki sha256 ile birebir aynı ✓
- Release notu: `DEGISIKLIKLER.md`'den doğru aktarıldı. Windows runner'daki CRLF satır sonları sorun çıkarmadı ✓
- Gerçek iş bilgisayarı (kullanıcı onayı, 2026-12-07): 1.0.1 → yeşil düğmeyle 1.0.2'ye güncellendi, masaüstü simgesi geldi ✓

## Test kaydı (v1.0.3)
- İndirilenler'deki 1.0.1 → 1.0.3: güncellendi, kendini kurdu, kısayol eklendi, İndirilenler'de `.old` kalmadı ✓ Kurulu exe, release'teki sha256 ile aynı ✓

## Test kaydı (v1.0.4)
- **Hatanın yeniden üretilmesi:** Gerçek v1.0.2 exe'si kurulu gibi çalıştırıldı. "Yeni sürüm var" satırı yazıldı ama kart çıkmadı (ekran görüntüsü). Python ile hata mesajı yakalandı: `'width' and 'height' arguments must be passed to the constructor…`
- **`--smoke … kart` modu:** Son derlenen exe'de (yerel ve CI) "KART GORUNUR: 1" + ekran görüntüsü. Kart sol altta, sağ üstte düğme yok ✓
- **Kurulumu değiştirme:** Kurulum klasöründe gerçek 1.0.2 varken İndirilenler'den 1.0.4 açıldı. Üzerine yazdı, `surum.txt=1.0.4`, kısayol var, `--kuruldu` ile açıldı ✓
- **Bu bilgisayar:** Kurulu 1.0.1 → 1.0.4. Exe, release'teki sha256 ile aynı ✓
- **Kural:** Yayından önceki SON derlemeyle görsel kontrol yapılmalı. Arada yapılan "küçük" değişiklik de yeniden test edilmeli.

## Test kaydı (v1.0.5)
Hepsi ayrı test klasöründe, Türkçe karakterli kurulum yolu (`Programlar Ş`) ve ayrı kayıt anahtarı (`VideoIndiriciTest`) ile, derlenmiş exe kullanılarak:
- **Kurulum → kayıt:** İndirilenler benzeri klasörden açılan exe kendini kurdu, kurulu kopya anahtarı yazdı (sürüm 1.0.5, boyut ~21 MB, UninstallString doğru) ✓
- **Listede görünüm:** appwiz.cpl'de "Video İndirici · batuhansoycan · 21,2 MB · 1.0.5", simgeli (ekran görüntüsü) ✓
- **Program açıkken kaldır:** "Önce programı kapat" uyarısı çıktı (ekran görüntüsü) ✓
- **Onay sorusu:** Evet/Hayır penceresi doğru metinle çıktı (ekran görüntüsü) ✓
- **Kaldırma:** Kurulu exe'den `--kaldir --sessiz`. Kısayol, araç klasörü, ayar klasörü, kayıt anahtarı ve program klasörü silindi, `Programlar Ş` içinde dosya kalmadı ✓ (ilk derlemede program klasörü kalıyordu → DETACHED_PROCESS hatası, düzeltilip yeniden derlendi ve tekrar test edildi)
- **CI exe'si (yayındaki, sha256 a2ab819d…, release digest ile aynı):** Kurulum → kayıt (1.0.5) → açıkken kaldır uyarısı → kaldırma, hepsi tekrar yapıldı, hiçbir şey kalmadı ✓
- **Gerçek iş bilgisayarı (kullanıcı onayı, 2026-12-07):** 1.0.4 → sol alt kartla 1.0.5'e güncellendi (kartın gerçek bilgisayardaki ilk denemesi), Program ekle veya kaldır listesinde göründü ✓

## Test kaydı (v1.0.6)
- **Defender olayı (2026-12-07 akşam):** Kullanıcı GitHub'dan 1.0.5'i indirirken Windows "virüs algılandı" dedi. Taramada CI'daki 1.0.5 `Trojan:Win32/Wacatac.B!ml` (ml = yapay zekâ tahmini, PyInstaller'da bilinen yanlış alarm). Aynı kodun yerel derlemesi ve 1.0.3/1.0.4 temizdi. Tanımlar güncellenince (1.463.648 → 1.463.653) CI'daki 1.0.5 de temiz çıktı: Microsoft birkaç saatte düzeltti. Taranan 1.0.5 kopyası Defender tarafından silindi.
- **Seçim simülasyonu (indirmeden, gerçek YouTube verisi):** 4K video: En yüksek 3840×2160 AV1, 1440p/1080p/720p/480p doğru, Uyumlu 1920×1080 avc1, Uyumlu+720p 1280×720 avc1. Dikey Shorts: 1080p → 1080×1920, 720p → 720×1280 ✓
- **DÜZELTME (2026-12-08):** Aşağıdaki "sağlayıcı önbelleği" yorumu yanlıştı. Sebep büyük ihtimalle bilgisayarda çalışan **GoodbyeDPI** (işlem 2026-12-07 23:00:38'de başlamış, hatalar o saatten sonra başladı; öğlen indirme çalışıyordu). TLS el sıkışmasını parçalayıp sahte paket eklediği için googlevideo sunucuları bozuk cevap veriyor (OpenSSL `INVALID_SESSION_ID`, curl_cffi/BoringSSL `DECODE_ERROR`, Schannel el sıkışma hatası; TLS1.2/1.3, IPv4/IPv6 hepsi). `--impersonate chrome` da işe yaramadı. Kullanıcı kapatıp denedi: çalıştı ✓ (2026-12-08). Kullanıcının GoodbyeDPI'ı Discord için; `--blacklist` ile sadece Discord adreslerine sınırlayan başlatma dosyası hazırlandı (proje dışı, D:/Masaüstü/GoodbyeDPI).
- **Gerçek indirme yapılamadı:** Bu ağda (ev) YouTube video sunucuları sağlayıcının önbellek düğümlerine (159.146.x.x / 2a02:ff0:…) gidiyor ve TLS el sıkışması hiç kurulamıyor (`SSL: INVALID_SESSION_ID`; curl/Schannel da aynı). Kurulu 1.0.4 ve eski yt-dlp 2026.11.23 de aynı hatayı veriyor, program kaynaklı değil. Vimeo test videosu giriş istiyor.
- **Arayüz:** ekran görüntüsü (Kalite menüsü + Uyumlu kutusu, Video'nun altında) ✓. `kodek_adi` birim denemesi ✓. Exe dosya bilgileri (Türkçe harfler doğru) ✓, yerel derleme Defender temiz ✓.
- **CI exe'si (yayındaki, sha256 4334bd9c…, digest ile aynı):** Açıcı kaynaktan derlendi, CI Defender adımı uyarısız geçti (temiz), yerelde tanım 1.463.655 ile temiz ✓. Dosya bilgileri doğru ✓. Gizli açılış testi: program + yt-dlp yüklendi ✓. Gerçek YouTube indirmesi hâlâ ev ağındaki önbellek sorunu yüzünden yapılamadı → **kullanıcının iş bilgisayarında doğrulanacak**.

## Test kaydı (v1.0.7, 2026-12-11)
Yerel exe 26,8 MB; testler yalıtılmış klasörde (`VIDEO_INDIRICI_*` + `APPDATA`), kullanıcının kurulumuna dokunulmadı.
- **Açıcı, 7 durum ✓:** gömülü 1.0.7 · indirilen 1.0.8 · içe aktarmada çöken 1.0.9 → bozuk + gömülü · pencere kurulurken çöken 1.0.9 → bozuk + yeniden açılış gömülü · sha256 tutmuyor → gömülü · işaret kalmış/işlem ölü → bozuk · işaret var/işlem canlı → indirilen yüklendi. Hepsinde gerçek MP3 indirildi.
- **Güncelleme türü ✓:** çekirdek-1 sürüm → kod, çekirdek-2 sürüm → exe, Python'la açık → exe (uygulanmaz).
- **Uçtan uca kod güncellemesi (sahte GitHub):** 1.0.7 exe → program.py indi, sha doğru → yeniden açıldı → kendini kurdu, kısayol → kurulu kopya 1.0.8 (kaldırma kaydındaki DisplayVersion) ✓. İlk denemede 1.0.7 çıktı (açılış işareti hatası, "Sabit exe" bölümünde), düzeltmeden sonra ✓.
- **İlk kurulumda sessiz kod indirme ✓:** 7 sn'de indi, süreçler aynı kaldı (yeniden başlamadı). Son değişiklikten sonra uçtan uca güncelleme ve gömülü indirme yeniden denendi ✓.
- **Arayüz (Python) ✓:** ilerleyen düğme, bitti kartı, Ayrıntılar + ses anahtarı, satır vurgusu, önizleme rozetleri + kalite boyutları (Uyumlu açıkken H.264 boyutları), pano şeridi, bırakma, kuyruk (3 link: 2 indi, bozuk link hata + Tekrar dene), iptal → Tekrar dene (.part'tan devam), kapanınca sıranın saklanması ve açılışta devam.
- **Ekran görüntüsü yöntemi:** pencere saydam (`-alpha 0`) + `PrintWindow`. İlk denemede `ImageGrab` arkada kalan pencere yerine kullanıcının ekranını yakaladı (görüntüler silindi); ekran dışına taşınan pencere ise çizilmiyor.
- **CI sürümü (v1.0.7 Release):** program.json `{surum 1.0.7, cekirdek 1}`, program.py sha256 tutuyor (CRLF satır sonlu, sorun değil), cekirdek.txt=1. Exe 28,0 MB (ilk sürüm olduğu için derlendi). Yalıtılmış klasörde gömülü 1.0.7 + gerçek MP3 ✓, yerel MpCmdRun taraması temiz ✓ (bulut kararı ayrı; 1.0.6'da tarama temizken çalıştırınca karantina olmuştu).
- **Windows bildirimi:** ilk sürüm `False` döndü (ctypes tipleri tanımsız + önce NIM_MODIFY); `WinDLL` + argtypes ile düzeldi ✓.

## Olay: 1.0.6 Defender karantinası (2026-12-07, 23:52)
- **Ne oldu:** Kullanıcı kendi bilgisayarında karttan 1.0.4 → 1.0.6 güncelledi. Defender gerçek zamanlı koruma: önce `.new.part`'a (yarım dosya), sonra çalışan 1.0.6'ya `Trojan:Win32/Wacatac.B!ml` dedi, işlemi kapattı, exe'yi karantinaya aldı. Kurulum klasöründe sadece `.old` (1.0.4) kaldı, kısayol boşa çıktı.
- **Neden yakalanamadı:** `MpCmdRun -Scan` hem CI'da hem yerelde aynı dosyaya "temiz" dedi. Tespit, dosya ilk kez çalışırken bulut yapay zekâsından geliyor ("block at first sight"); komut satırı taraması bunu üretmiyor. Yani CI'daki Defender adımı sadece imza tabanlı tespitleri yakalar. Açıcıyı kaynaktan derlemek ve dosya bilgileri eklemek de yetmedi.
- **Yapılanlar:** (kullanıcı seçti) v1.0.6 GitHub'da **pre-release** yapıldı (API, git credential token'ı ile; `make_latest=false`). `releases/latest` ve indirme linki tekrar v1.0.5. Bu bilgisayarda `.old` → exe ile 1.0.4 geri kondu.
- **Benim hatam:** Geri konan 1.0.4'ü denemek için `--smoke x <klasör> guncelle` çalıştırdım; bu mod yeni sürüm varsa GERÇEKTEN günceller → kurulu kopya 1.0.5'e geçti (sha256 a2ab819d…, release ile aynı), pencere açıldı, Defender tepki vermedi. Kural: kurulu kopyada açılış testi için `guncelle` modu KULLANILMAZ; test kopyası + `VIDEO_INDIRICI_KURULUM` kullan.
- **Açık işler:** 1.0.6'nın Microsoft'a yanlış alarm olarak bildirilmesi (kullanıcının Microsoft hesabıyla), sonra pre-release kaldırılıp tekrar latest yapılabilir. Güncelleyicinin yeni exe açılamazsa eskisine dönmesi (1.0.7 fikri). Kalıcı çözüm: kod imzalama (ücretli/başvurulu, karar kullanıcıda).

## v1.0.7 kararları (2026-12-11, kullanıcı)
- **Arayüz:** 2026-12-10'da yeni koyu arayüz yapıldı (`4e31079`). 21st.dev sunumu (`docs/sunum/2026-12-11-arayuz-gelistirme/`, açık repoya commit edilmez): **Yol A** = 21st'ten fikir/düzen alınır, CustomTkinter'da çizilir (web arayüze geçilmez).
- **Beş önerinin hepsi**, üç paket: 1) küçük dokunuşlar + ilerleyen İndir düğmesi + bitti bildirimi, 2) zengin önizleme (rozet, süre, kalite başına boyut) + pano şeridi + sürükle-bırak, 3) indirme kuyruğu.
- **Yayın:** üç paket bitince tek sürüm v1.0.7.
- **Defender:** "sabit exe + GitHub'dan inen program kodu" yapısı v1.0.7 ile kurulur (aşağıdaki öneri). Microsoft bildirimi gönderilmez.

## Sabit exe + indirilen kod (v1.0.7)
- **Amaç:** Her sürümde yeni imzasız exe çıkınca Defender'ın bulut yapay zekâsı onu karantinaya alabiliyor (1.0.6). Artık exe sabit; yeni sürüm = yeni `program.py`.
- **Release dosyaları:** `program.py` (= video_indirici.py), `program.json` (`surum`, `cekirdek` = GEREKEN_CEKIRDEK, `sha256`), `cekirdek.txt`, `VideoIndirici.exe`.
- **CI:** önceki sürümlerden `cekirdek.txt`'si aynı olanın exe'si birebir kopyalanır (derleme yok, parmak izi aynı). Çekirdek değiştiyse derlenir + Defender taraması. `GEREKEN_CEKIRDEK > CEKIRDEK` ise iş durur.
- **Açılış (`baslatici.main`):** kod klasörü `%LOCALAPPDATA%\VideoIndirici\kod`. program.py şu koşullarla yüklenir: cekirdek ≤ CEKIRDEK, sha256 tutuyor, bozuk değil, sürümü gömülüden yeni. Exe'deki modül aynı adı taşıdığı için indirilen dosya `importlib.util.spec_from_file_location` ile yüklenir (normal import hep gömülüyü bulur).
- **Güvenlik ağı:** yüklemeden önce `deneniyor.txt` ("sürüm işlemNo") yazılır, pencere kurulunca (`acilis_tamam`) silinir. İçe aktarma hatası → bozuk + gömülü. Pencere kurulurken hata → bozuk + program yeniden açılır (gömülü). İşaret kalmış ve o işlem ölmüşse → bozuk. İşlem yaşıyorsa (program aynı anda iki kez açıldı) dokunulmaz.
  - **Hata/ders (testte yakalandı):** kendini kurma yolu pencere açmadan döndüğü için işaret kalıyordu; kurulu kopya sağlam 1.0.8'i bozuk sayıp gömülü 1.0.7'yi açtı. Gerçekte yeni exe'yi indirip açan herkeste olurdu. Düzeltme: `bagimsiz_baslat` başka kopya açmadan önce ve `main()` düzgün dönünce `acilis_tamam`.
- **Güncelleme türü (`_program_surum_kontrol`):** release'te program.py + program.json var ve json'daki cekirdek ≤ çalışan exe'nin CEKIRDEK'i → "kod" (program.py.new indir → sha256 → `compile` → yerine koy → json yaz → yeniden aç). Değilse "exe" (eski yol). Bozuk işaretli sürüm tekrar önerilmez. Python'la açıkken (CEKIRDEK yok) güncelleme yapılmaz.
- **İlk kurulum:** exe GitHub'dan yeni indirilip kurulunca (`--kuruldu`) son kod sessizce iner, bir sonraki açılışta geçer (kart yok, yeniden başlama yok). Gerekçe: CI exe'yi kopyaladığı için yeni indirilen exe'nin gömülü kodu eski olabilir.
- **Test ortamı:** `VIDEO_INDIRICI_API=http://127.0.0.1:PORT` sahte GitHub (`python -m http.server` ile `repos/<repo>/releases/latest` dosyası).

## Defender çözümü: seçenekler ve öneri (2026-12-08; 2026-12-11 karar: sabit exe)
- **Durum (2026-12-08, eski):** latest = v1.0.5 (o an temiz sanılıyordu; 2026-12-08 00:29'da Defender bu PC'de 1.0.5'i de Wacatac.C!ml ile sildi). v1.0.6 pre-release (kalite seçimi + H.264 hazır, ama Defender çalışınca karantinaya alıyor). Bu bilgisayarda 1.0.6 dosyası hash'ten tanınıp kilitleniyor (okunamıyor).
- **Hazırlanan Microsoft bildirimi (gönderilmedi):** Masaüstü `Microsoft_bildirim/` → `VideoIndirici_1.0.6.zip` (AES, şifre `infected`; exe diske yazılmadan GitHub'dan pyzipper ile akıtıldı, sha256 4334bd9c…) + `form_metni.txt` (alanlar + İngilizce açıklama). Form: microsoft.com/en-us/wdsi/filesubmission, giriş zorunlu değil, "Software developer", "Incorrectly detected as malware/malicious", en fazla 50 MB. Yapı değişirse bu bildirime gerek kalmaz (silinebilir).
- **İmzalama araştırması (web, 2026-12-08):**
  - SignPath Foundation: OSS'e ücretsiz, sertifika SignPath adına (kişisel kimlik yok), şartlar: OSI lisans, CI'dan doğrulanabilir derleme, ürün adı/sürüm bilgisi, kaldırma, gizlilik, README'de "Code signing policy" bölümü, ekipte MFA, her sürüme elle onay. Kabul takdire bağlı, süre bilinmiyor.
  - Certum Open Source: bulut (SimplySign) €49/yıl, kart seti €69; sertifikada kişinin adı; her imzada telefondan kod → CI'da otomatik değil.
  - Microsoft Artifact Signing (eski Trusted Signing): bireysel geliştirici sadece ABD/Kanada → Türkiye'den YOK.
- **Önerim (kullanıcıya sunuldu):** "Sabit exe + indirilen program kodu" yapısı (v1.0.7). Exe (Python + customtkinter + bağımlılıklar) nadiren değişir; asıl kod (`video_indirici.py` mantığı) yt-dlp gibi GitHub'dan zip olarak inip içe aktarılır, açılmazsa exe içindeki koda dönülür. Böylece yeni özellikler yeni exe hash'i üretmez → Defender'ın "ilk kez görülen imzasız exe" kararı her sürümde tekrarlanmaz; güncelleme 20 MB yerine birkaç yüz KB; bozuk sürümde kendiliğinden geri dönüş. Bedel: yeni sabit exe'nin bir kere temize çıkması gerekir (bildirim/zaman).
  - Önermediklerim: onedir + Inno Setup veya Nuitka (azaltır ama her sürüm yine yeni exe), Defender istisnası (kullanıcılara güvenlik gevşetme).
- **Karar (2026-12-11):** sabit exe yapısı yapıldı (yukarıdaki "Sabit exe + indirilen kod"). 1.0.6 bildirimi artık gereksiz; v1.0.7 exe Defender'a takılırsa onun için yeni bildirim hazırlanacak (exe sabit, tek bildirim yeter).

## Bilinen durumlar
- GoodbyeDPI (veya benzeri DPI aşma aracı) açıkken YouTube indirmeleri `SSL: INVALID_SESSION_ID` ile düşüyor. Fikir: hata bu türdense ve goodbyedpi işlemi açıksa programda açıklayıcı mesaj göster.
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
<!-- yapılanlar: kalite seçimi (1.0.6), kuyruk (1.0.7) -->
- Altyazı indirme
- Tarayıcı çerezi seçeneği ("bot değilim" hatası için)
