# Video İndirici

Linki yapıştır, en yüksek kalitede indirsin. Windows için basit bir masaüstü programı.
[yt-dlp](https://github.com/yt-dlp/yt-dlp) ve [ffmpeg](https://ffmpeg.org) üzerine kurulu.

## İndir

**[VideoIndirici.exe'yi indir](https://github.com/batuhansoycan/video-indirici/releases/latest/download/VideoIndirici.exe)** ve çift tıkla. Program ilk açılışta kendini kurar, masaüstüne ve Başlat menüsüne kısayol ekler. Sonrasında indirdiğin exe dosyasını silebilirsin.

- **İlk açılış biraz sürer:** Program ihtiyaç duyduğu araçları (ffmpeg, Deno, yt-dlp, toplam ~150 MB) bir kereliğine indirir.
- **Windows uyarı verebilir:** "Windows kişisel bilgisayarınızı korudu" uyarısı çıkarsa **Ek bilgi → Yine de çalıştır** de. Exe imzasız olduğu için bu uyarı çıkıyor.
- **Güncelleme:** Yeni sürüm çıktığında pencerenin sol altında **"Yeni sürüm hazır"** kartı çıkar. **Güncelle**'ye basman yeterli. Güncellemeler küçüktür: exe değişmez, sadece program kodu iner (birkaç yüz KB).
- **Kaldırma:** Ayarlar → Uygulamalar (veya Denetim Masası → Program ekle veya kaldır) listesinde **Video İndirici**'yi bulup **Kaldır** de. Program, kısayolları, indirdiği araçlar ve ayarları silinir; indirdiğin videolara dokunulmaz. Yönetici izni gerekmez.

## Özellikler
- Linki yapıştırınca önizleme: kapak, süre, kanal ve 4K / 60 fps / HDR rozetleri
- Her kalitenin kaç MB tutacağı, indirmeden önce sekmelerde görünür
- İndirme kuyruğu: art arda link ekle, biri bitince sıradaki başlar; program kapanınca sıra saklanır
- Linki pencereye sürükle-bırak ya da kopyalayıp programa dön ("Panoda bir link var" şeridi)
- İndirme bitince bildirim ve ses (ses Ayrıntılar'dan kapatılabilir)
- Video: sunulan en yüksek çözünürlük (4K/8K dahil), MP4
- Kalite sınırı: 1440p / 1080p / 720p / 480p (daha küçük dosya); dikey videolarda da doğru çalışır
- Uyumlu (H.264) seçeneği: her cihazda açılan biçim, en fazla 1080p
- Sadece ses: MP3
- Oynatma listesinin tamamını indirme
- YouTube'un yanında yt-dlp'nin desteklediği yüzlerce site
- İndirme aracı (yt-dlp) her açılışta kendini günceller

## Sık karşılaşılanlar
- **Video açılıyor ama görüntü yok ya da açılmıyor:** En yüksek kalite genelde AV1 biçiminde geliyor. **Uyumlu (H.264)** kutusunu işaretleyip tekrar indir, ya da Microsoft Store'dan ücretsiz *AV1 Video Extension*'ı kur veya VLC kullan.
- **İndirirken "virüs algılandı" uyarısı:** Yanlış alarm (PyInstaller ile yapılmış exe'lerde sık görülür, Defender'ın yapay zekâ tahmini `Wacatac.B!ml`). Her sürüm yayından önce Defender ile taranıyor. Yine de çıkarsa birkaç saat sonra tekrar dene; Microsoft bu tür hataları genelde hızlı düzeltiyor.
- **"Sign in to confirm you're not a bot" hatası:** Bir süre bekleyip tekrar dene.

## Kaynaktan çalıştırma
```
pip install -r requirements.txt
python video_indirici.py
```
Exe'yi derlemek için: `pip install pyinstaller` ve ardından `pyinstaller VideoIndirici.spec`. Exe'nin giriş noktası `baslatici.py`; nasıl çalıştığı `GELISTIRME.md`'de.

## Sorumluluk
Kişisel kullanım içindir. Yalnızca hakkına sahip olduğun ya da indirilmesine izin verilen içerikleri indir. Sitelerin kullanım şartlarına ve telif haklarına uymak kullanıcının sorumluluğundadır.

## Lisans
[MIT](LICENSE)
