# Video İndirici

Linki yapıştır, en yüksek kalitede indirsin. Windows için basit bir masaüstü programı.
[yt-dlp](https://github.com/yt-dlp/yt-dlp) ve [ffmpeg](https://ffmpeg.org) üzerine kurulu.

## İndir

**[VideoIndirici.exe'yi indir](https://github.com/batuhansoycan/video-indirici/releases/latest/download/VideoIndirici.exe)** ve çift tıkla. Program ilk açılışta kendini kurar, masaüstüne ve Başlat menüsüne kısayol ekler. Sonrasında indirdiğin exe dosyasını silebilirsin.

- **İlk açılış biraz sürer:** Program ihtiyaç duyduğu araçları (ffmpeg, Deno, yt-dlp, toplam ~150 MB) bir kereliğine indirir.
- **Windows uyarı verebilir:** "Windows kişisel bilgisayarınızı korudu" uyarısı çıkarsa **Ek bilgi → Yine de çalıştır** de. Exe imzasız olduğu için bu uyarı çıkıyor.
- **Güncelleme:** Yeni sürüm çıktığında pencerenin sol altında **"Yeni sürüm hazır"** kartı çıkar. **Güncelle**'ye basman yeterli.
- **Kaldırma:** Ayarlar → Uygulamalar (veya Denetim Masası → Program ekle veya kaldır) listesinde **Video İndirici**'yi bulup **Kaldır** de. Program, kısayolları, indirdiği araçlar ve ayarları silinir; indirdiğin videolara dokunulmaz. Yönetici izni gerekmez.

## Özellikler
- Video: sunulan en yüksek çözünürlük (4K/8K dahil), MP4
- Sadece ses: MP3
- Oynatma listesinin tamamını indirme
- YouTube'un yanında yt-dlp'nin desteklediği yüzlerce site
- İndirme aracı (yt-dlp) her açılışta kendini günceller

## Sık karşılaşılanlar
- **Video açılıyor ama görüntü yok ya da açılmıyor:** En yüksek kalite genelde AV1 biçiminde geliyor. Microsoft Store'dan ücretsiz *AV1 Video Extension*'ı kur ya da VLC kullan.
- **"Sign in to confirm you're not a bot" hatası:** Bir süre bekleyip tekrar dene.

## Kaynaktan çalıştırma
```
pip install -r requirements.txt
python video_indirici.py
```
Exe'yi derlemek için: `pip install pyinstaller` ve ardından `pyinstaller VideoIndirici.spec`

## Sorumluluk
Kişisel kullanım içindir. Yalnızca hakkına sahip olduğun ya da indirilmesine izin verilen içerikleri indir. Sitelerin kullanım şartlarına ve telif haklarına uymak kullanıcının sorumluluğundadır.

## Lisans
[MIT](LICENSE)
