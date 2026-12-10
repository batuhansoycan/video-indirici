"""
Video İndirici — yt-dlp + ffmpeg ile en yüksek kalitede video/ses indirir.

Açılış akışı (arka planda, düğme "Hazırlanıyor…" yazarken):
  1. ffmpeg ve deno aranır (PATH, winget, kendi araç klasörü). Yoksa resmi
     kaynaklarından bir kereliğine indirilir.
  2. yt-dlp'nin resmi tek dosyalık sürümü (zip) araç klasörüne indirilir ya da
     yenisi varsa güncellenir, sonra oradan içe aktarılır. Böylece exe yeniden
     derlenmeden yt-dlp hep güncel kalır.
  3. GitHub'da programın yeni sürümü var mı diye bakılır; varsa sol altta
     bildirim kartı çıkar, "Güncelle" denince exe kendini değiştirir.

Kurulum: exe ilk kez Programlar klasörü dışından (ör. İndirilenler) açılınca
kendini %LOCALAPPDATA%\\Programs\\VideoIndirici'ye kopyalar, masaüstü ve Başlat
menüsüne kısayol ekler ve oradan yeniden açılır.

İndirme: en iyi görüntü + en iyi ses ayrı indirilir, ffmpeg tek MP4'te birleştirir.
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

try:  # sürükle-bırak (yoksa program yine çalışır, sadece bırakma olmaz)
    from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD
    _DND_TABANI = (TkinterDnD.DnDWrapper,)
except Exception:
    TkinterDnD = None
    _DND_TABANI = ()

SURUM = os.environ.get("VIDEO_INDIRICI_SURUM") or "1.0.7"  # ortam değişkeni sadece test için
REPO = "batuhansoycan/video-indirici"
# Bu kodun çalışması için exe'nin en az hangi çekirdekte olması gerektiği (baslatici.CEKIRDEK).
# Exe'ye yeni bir kütüphane eklendiyse ve kod onu kullanıyorsa ikisini birlikte artır.
GEREKEN_CEKIRDEK = 1
# Exe'den açılınca açıcı (baslatici.py) bunları doldurur; Python'la açılınca böyle kalır.
CEKIRDEK = None
KOD_KAYNAGI = "python"
BASLATICI = None
GITHUB_API = os.environ.get("VIDEO_INDIRICI_API", "https://api.github.com")  # test: sahte sunucu
APP_ADI = "Video İndirici"
EXE_ADI = "VideoIndirici.exe"

DONDURULMUS = getattr(sys, "frozen", False)  # PyInstaller exe'si mi?
YEREL = Path(os.environ.get("LOCALAPPDATA", Path.home()))
KURULUM_KLASORU = Path(os.environ.get("VIDEO_INDIRICI_KURULUM", YEREL / "Programs" / "VideoIndirici"))
TEST_MASAUSTU = os.environ.get("VIDEO_INDIRICI_MASAUSTU")  # test: kısayol sadece buraya
ARAC_KLASORU = Path(os.environ.get("VIDEO_INDIRICI_ARAC", YEREL / "VideoIndirici"))
SISTEM_ARACLARI = os.environ.get("VIDEO_INDIRICI_TEMIZ") != "1"  # test: sistemdekileri yok say
AYAR_DOSYASI = Path(os.environ.get("APPDATA", Path.home())) / "video-indirici" / "ayarlar.json"
WINGET_PAKETLER = YEREL / "Microsoft" / "WinGet" / "Packages"
PENCERESIZ = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
KALITELER = ["En yüksek", "1440p", "1080p", "720p", "480p"]
# "Program ekle veya kaldır" kaydı (ortam değişkeni sadece test için)
KALDIRMA_ANAHTARI = ("Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
                     + os.environ.get("VIDEO_INDIRICI_KAYIT", "VideoIndirici"))

KAYNAK = {
    # yt-dlp ekibinin yt-dlp için derlediği ffmpeg
    "ffmpeg": "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "deno": "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip",
    "yt-dlp": "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp",
}


# ---------------------------------------------------------------- yardımcılar

def http_istek(url: str, zaman_asimi=20):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "video-indirici"}), timeout=zaman_asimi)


def dosya_indir(url: str, hedef: Path, ilerleme=None) -> None:
    """URL'yi önce .part dosyasına indirir, bitince yerine taşır (yarım dosya kalmaz)."""
    gecici = hedef.with_name(hedef.name + ".part")
    with http_istek(url, 60) as r, open(gecici, "wb") as f:
        toplam = int(r.headers.get("Content-Length") or 0)
        inen = 0
        while parca := r.read(1024 * 256):
            f.write(parca)
            inen += len(parca)
            if ilerleme and toplam:
                ilerleme(inen / toplam)
    os.replace(gecici, hedef)


def github_son_surum(repo: str) -> dict | None:
    try:
        with http_istek(f"{GITHUB_API}/repos/{repo}/releases/latest", 10) as r:
            return json.load(r)
    except Exception:
        return None


def surum_sayi(s: str) -> tuple:
    try:
        return tuple(int(x) for x in s.lstrip("v").split("."))
    except ValueError:
        return (0,)


def arac_bul(ad: str) -> str | None:
    """ffmpeg/deno: önce kendi klasörümüz, sonra PATH ve winget."""
    kendi = ARAC_KLASORU / f"{ad}.exe"
    if kendi.exists():
        return str(kendi)
    if not SISTEM_ARACLARI:
        return None
    yol = shutil.which(ad)
    if yol:
        return yol
    if WINGET_PAKETLER.exists():
        for aday in WINGET_PAKETLER.rglob(f"{ad}.exe"):
            return str(aday)
    return None


def zipten_cikar(zip_yolu: Path, adlar: list[str], hedef_klasor: Path) -> None:
    """Zip içinden sadece istenen exe'leri (klasör yapısını atarak) çıkarır."""
    with zipfile.ZipFile(zip_yolu) as z:
        for uye in z.namelist():
            ad = uye.rsplit("/", 1)[-1]
            if ad in adlar:
                with z.open(uye) as kaynak, open(hedef_klasor / ad, "wb") as hedef:
                    shutil.copyfileobj(kaynak, hedef)


def ayar_oku() -> dict:
    try:
        return json.loads(AYAR_DOSYASI.read_text(encoding="utf-8"))
    except Exception:
        return {}


def ayar_yaz(ayar: dict) -> None:
    try:
        AYAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        AYAR_DOSYASI.write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def bagimsiz_baslat(exe: Path, *argumanlar: str) -> None:
    """Exe'yi bizden bağımsız yeni bir program olarak açar.
    PYINSTALLER_RESET_ENVIRONMENT olmadan yeni exe bizim alt işlemimiz sanılır
    ve biz kapanınca bozulur (PyInstaller ≥6.9 kuralı).
    Önce açıcıya "bu kod sağlam" denir: yoksa yeni açılan kopya bizim yarım kalmış
    açılış işaretimizi görüp bu sürümü bozuk sayabilir (kendini kurma yolu)."""
    if BASLATICI:
        BASLATICI.acilis_tamam()
    subprocess.Popen([str(exe), *argumanlar], close_fds=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def kisayol_klasorleri() -> list[Path]:
    """Masaüstü ve Başlat menüsü klasörleri. Windows'tan sorulur, çünkü iş
    bilgisayarlarında masaüstü çoğu zaman OneDrive içine taşınmış olur."""
    if TEST_MASAUSTU:
        return [Path(TEST_MASAUSTU)]
    import ctypes
    klasorler = []
    for csidl in (0x10, 0x02):  # CSIDL_DESKTOPDIRECTORY, CSIDL_PROGRAMS
        tampon = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, tampon) == 0:
            klasorler.append(Path(tampon.value))
    return klasorler


def kisayollari_olustur(exe: Path) -> list[Path]:
    """Eksik olan kısayolları oluşturur (var olana dokunmaz). Oluşanları döndürür."""
    import base64
    olusan = []
    for klasor in kisayol_klasorleri():
        lnk = klasor / f"{APP_ADI}.lnk"
        if lnk.exists() or (klasor / f"{APP_ADI}.url").exists():
            continue
        tirnak = lambda p: str(p).replace("'", "''")
        betik = (f"$l=(New-Object -ComObject WScript.Shell).CreateShortcut('{tirnak(lnk)}');"
                 f"$l.TargetPath='{tirnak(exe)}';$l.WorkingDirectory='{tirnak(exe.parent)}';"
                 f"$l.IconLocation='{tirnak(exe)},0';$l.Save()")
        try:  # Türkçe karakterler bozulmasın diye komut UTF-16 base64 olarak verilir
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                            base64.b64encode(betik.encode("utf-16-le")).decode()],
                           timeout=30, creationflags=PENCERESIZ, capture_output=True)
        except Exception:
            pass
        if not lnk.exists():
            # PowerShell kısıtlıysa (bazı iş bilgisayarları) internet kısayolu biçimi de çalışır
            try:
                (klasor / f"{APP_ADI}.url").write_text(
                    f"[InternetShortcut]\nURL={exe.as_uri()}\nIconFile={exe}\nIconIndex=0\n", encoding="utf-8")
                lnk = klasor / f"{APP_ADI}.url"
            except Exception:
                continue
        olusan.append(lnk)
    return olusan


def kendini_kur() -> bool:
    """Exe Programlar klasörü dışından açıldıysa oraya kopyalanır, kısayollar
    eklenir ve kurulu kopya açılır. True dönerse bu işlem kapanmalı."""
    hedef = KURULUM_KLASORU / EXE_ADI
    surum_dosyasi = KURULUM_KLASORU / "surum.txt"  # kurulu exe'nin sürümü
    try:
        if Path(sys.executable).resolve() == hedef.resolve():
            surum_dosyasi.write_text(SURUM)  # kurulu kopya her açılışta sürümünü yazar
            return False
        KURULUM_KLASORU.mkdir(parents=True, exist_ok=True)
        # Kurulu sürüm bundan eskiyse üzerine yaz. surum.txt yoksa (1.0.2/1.0.3 kurulumu)
        # eski sayılır: o sürümler kendini güncelleyemediği için elle indirilen yenisi geçmeli.
        if hedef.exists():
            kurulu = surum_dosyasi.read_text().strip() if surum_dosyasi.exists() else "0"
            yaz = surum_sayi(kurulu) < surum_sayi(SURUM)
        else:
            yaz = True
        if yaz:
            if hedef.exists():  # açık olsa bile adı değiştirilebilir
                eski = hedef.with_name(hedef.name + ".old")
                eski.unlink(missing_ok=True)
                os.replace(hedef, eski)
            shutil.copy2(sys.executable, hedef)
            surum_dosyasi.write_text(SURUM)
        kisayollari_olustur(hedef)
        # Bu exe az önce güncellendiyse yanında eski sürümün .old kopyası durur;
        # birazdan kapanacağımız için normal temizlik sırası gelmez, burada sil.
        Path(sys.executable + ".old").unlink(missing_ok=True)
        bagimsiz_baslat(hedef, "--kuruldu")
        return True
    except Exception:
        return False  # kurulamazsa bulunduğu yerden çalışmaya devam


def kurulu_kopya_mi() -> bool:
    """Bu işlem Programlar klasöründeki kurulu exe mi?"""
    try:
        return DONDURULMUS and Path(sys.executable).resolve() == (KURULUM_KLASORU / EXE_ADI).resolve()
    except OSError:
        return False


def klasor_boyutu(klasor: Path) -> int:
    try:
        return sum(f.stat().st_size for f in klasor.rglob("*") if f.is_file())
    except OSError:
        return 0


def kaldirma_kaydi_yaz(exe: Path) -> bool:
    """"Program ekle veya kaldır" listesine kaydı yazar/günceller. Kayıt kullanıcıya
    özel bölüme (HKCU) yazılır, yönetici izni gerekmez. İlk kez yazıldıysa True."""
    import winreg
    from datetime import date
    yeni = True
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, KALDIRMA_ANAHTARI))
        yeni = False
    except OSError:
        pass
    boyut_kb = (klasor_boyutu(exe.parent) + klasor_boyutu(ARAC_KLASORU)) // 1024
    degerler = {
        "DisplayName": APP_ADI,
        "DisplayVersion": SURUM,
        "Publisher": REPO.split("/")[0],
        "DisplayIcon": f'"{exe}",0',
        "InstallLocation": str(exe.parent),
        "UninstallString": f'"{exe}" --kaldir',
        "URLInfoAbout": f"https://github.com/{REPO}",
    }
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KALDIRMA_ANAHTARI) as k:
        for ad, deger in degerler.items():
            winreg.SetValueEx(k, ad, 0, winreg.REG_SZ, deger)
        if yeni:
            winreg.SetValueEx(k, "InstallDate", 0, winreg.REG_SZ, date.today().strftime("%Y%m%d"))
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, min(boyut_kb, 0xFFFFFFFF))
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)  # "Değiştir/Onar" düğmesi yok
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    return yeni


def baska_kopya_acik_mi() -> bool:
    """Bizden başka açık Video İndirici var mı? (onefile exe her açılışta 2 işlem:
    açıcı + program; bizimkiler kendi numaramız ve ebeveynimiz)"""
    try:
        cikti = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE_ADI}", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, timeout=15, creationflags=PENCERESIZ).stdout
    except Exception:
        return False
    bizimkiler = {os.getpid(), os.getppid()}
    for satir in cikti.splitlines():
        parcalar = [p.strip('"') for p in satir.split('","')]
        if len(parcalar) > 1 and parcalar[1].isdigit() and int(parcalar[1]) not in bizimkiler:
            return True
    return False


def kaldir() -> None:
    """Listeden "Kaldır" denince Windows `VideoIndirici.exe --kaldir` çalıştırır."""
    import tkinter as tk
    from tkinter import messagebox
    sessiz = "--sessiz" in sys.argv  # test: soru sormadan kaldır
    kok = tk.Tk()
    kok.withdraw()
    if not sessiz:
        if baska_kopya_acik_mi():
            messagebox.showwarning(APP_ADI, "Video İndirici şu an açık. Önce programı kapat, sonra tekrar kaldır.")
            return
        if not messagebox.askyesno(
                APP_ADI, "Video İndirici bilgisayardan kaldırılsın mı?\n\n"
                "Program, kısayolları, indirdiği araçlar (ffmpeg, Deno, yt-dlp) ve ayarları silinir.\n"
                "İndirdiğin videolara dokunulmaz.", icon="question"):
            return

    for klasor in kisayol_klasorleri():
        for uzanti in (".lnk", ".url"):
            (klasor / f"{APP_ADI}{uzanti}").unlink(missing_ok=True)
    shutil.rmtree(ARAC_KLASORU, ignore_errors=True)
    shutil.rmtree(AYAR_DOSYASI.parent, ignore_errors=True)
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KALDIRMA_ANAHTARI)
    except OSError:
        pass

    # Program klasörünü biz kapandıktan sonra cmd silsin: çalışan exe kendini silemez.
    # Komut dosyaya yazılmadan doğrudan verilir; böylece Türkçe karakterli yollar bozulmaz.
    # Her saniye dener, klasör gidince (en fazla ~30 sn) biter.
    if (KURULUM_KLASORU / EXE_ADI).exists():
        h = str(KURULUM_KLASORU)
        komut = (f'cmd /c "for /l %i in (1,1,30) do (ping -n 2 127.0.0.1 >nul & '
                 f'rmdir /s /q "{h}" 2>nul & if not exist "{h}" exit)"')
        # DETACHED_PROCESS kullanma: konsolsuz cmd'de ping hata verip döngü hemen biter.
        # CREATE_NO_WINDOW gizli bir konsol verir; biz kapanınca da cmd çalışmaya devam eder.
        subprocess.Popen(komut, cwd=tempfile.gettempdir(), close_fds=True, creationflags=PENCERESIZ)
    if not sessiz:
        messagebox.showinfo(APP_ADI, "Video İndirici kaldırıldı.")
    kok.destroy()


def surum_notlari(govde: str, en_fazla=4) -> list[str]:
    """Release açıklamasındaki '- madde' satırlarını alır."""
    maddeler = [s.strip()[2:].strip() for s in (govde or "").splitlines() if s.strip().startswith(("- ", "* "))]
    return maddeler[:en_fazla]


def kodek_adi(vcodec: str | None) -> str:
    """yt-dlp'nin 'avc1.640028' gibi kodek adını okunur hale getirir."""
    v = (vcodec or "").lower()
    for on_ek, ad in (("avc", "H.264"), ("h264", "H.264"), ("av01", "AV1"), ("vp09", "VP9"),
                      ("vp9", "VP9"), ("hev", "H.265"), ("hvc", "H.265"), ("h265", "H.265")):
        if v.startswith(on_ek):
            return ad
    return ""


def boyut_yaz(b) -> str:
    if not b:
        return "?"
    for birim in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {birim}".replace(".", ",")
        b /= 1024
    return f"{b:.1f} TB".replace(".", ",")


def sure_yaz(saniye) -> str:
    if not saniye:
        return ""
    s = int(saniye)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def kisalt(metin: str, en_fazla: int) -> str:
    metin = " ".join((metin or "").split())
    return metin if len(metin) <= en_fazla else metin[:en_fazla - 1].rstrip() + "…"


class Iptal(Exception):
    pass


class SessizGunluk:
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m): pass
    def error(self, m): pass


# ---------------------------------------------------------------- görünüm
# Koyu, sade, tek vurgu rengi. Vurgu sadece ana düğmede, seçili sekmede,
# açık anahtarda ve ilerleme çubuğunda kullanılır.
RENK = {
    "zemin": "#0F1012", "yuzey": "#17181B", "yuzey2": "#202227", "cizgi": "#2A2C31",
    "metin": "#ECECEE", "soluk": "#8B8F98", "silik": "#5C6068",
    "vurgu": "#FF5A36", "vurgu_koyu": "#E04826", "hata": "#FF7A7A", "basari": "#5BD88A",
}
KOSE = 6
ONIZLEME_BOYUT = (160, 90)  # kapak resmi (16:9)

# Windows'un kendi simge yazı tipi (Windows 11: Segoe Fluent Icons, 10: Segoe MDL2 Assets).
# İkisinde de kod noktaları aynı. Yoksa düğmeler simgesiz kalır.
SIMGE_DOSYALARI = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / ad
                   for ad in ("SegoeIcons.ttf", "segmdl2.ttf")]
SIMGE = {"yapistir": 0xE77F, "klasor": 0xE8B7, "degistir": 0xE70F, "goster": 0xE838,
         "iptal": 0xE711, "oynat": 0xE768, "ileri": 0xE76C, "geri": 0xE76B}


def simge_resmi(kod: int, boyut=14, renk="#ECECEE"):
    """Simge yazı tipindeki bir işareti CTkImage yapar (4 kat büyük çizilir, keskin kalsın)."""
    yol = next((y for y in SIMGE_DOSYALARI if y.exists()), None)
    if not yol:
        return None
    try:
        from PIL import Image, ImageDraw, ImageFont
        px = boyut * 4
        resim = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        ImageDraw.Draw(resim).text((px / 2, px / 2), chr(kod), font=ImageFont.truetype(str(yol), px),
                                   fill=renk, anchor="mm")
        return ctk.CTkImage(light_image=resim, dark_image=resim, size=(boyut, boyut))
    except Exception:
        return None


def pencere_tutamaci(pencere) -> int:
    import ctypes
    return ctypes.windll.user32.GetParent(pencere.winfo_id())


def koyu_baslik_cubugu(pencere, renk_hex: str) -> None:
    """Pencerenin başlık çubuğunu koyu yapar. Windows 11'de rengi de arayüzle aynı olur."""
    try:
        import ctypes
        hwnd = pencere_tutamaci(pencere)
        dwm = ctypes.windll.dwmapi
        acik = ctypes.c_int(1)
        for ozellik in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (19: eski Windows 10)
            if dwm.DwmSetWindowAttribute(hwnd, ozellik, ctypes.byref(acik), 4) == 0:
                break
        r, g, b = (int(renk_hex[i:i + 2], 16) for i in (1, 3, 5))
        renk = ctypes.c_int(r | g << 8 | b << 16)  # COLORREF = 0x00BBGGRR
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(renk), 4)  # DWMWA_CAPTION_COLOR (Win 11)
    except Exception:
        pass


def gorev_cubugunu_yak(pencere) -> None:
    """Pencere küçükken görev çubuğundaki simgeyi, pencere öne gelene kadar turuncu yakar."""
    try:
        import ctypes
        from ctypes import wintypes

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
        bilgi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), pencere_tutamaci(pencere), 0x3 | 0xC, 3, 0)
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(bilgi))  # FLASHW_ALL | FLASHW_TIMERNOFG
    except Exception:
        pass


def windows_bildirimi(pencere, baslik: str, metin: str, ikon: Path) -> bool:
    """Ekranın sağ altında Windows bildirimi gösterir. Bildirim alanına geçici bir simge
    eklenir (Windows bildirimi ona bağlar), birkaç saniye sonra kaldırılır."""
    try:
        import ctypes
        from ctypes import wintypes

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                        ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT),
                        ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                        ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                        ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
                        ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                        ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]
        # Kendi kopyalarımız: tipleri tanımlamak programın başka yerlerini etkilemesin
        shell = ctypes.WinDLL("shell32")
        user32 = ctypes.WinDLL("user32")
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                      ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        shell.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        hicon = user32.LoadImageW(None, str(ikon), 1, 0, 0, 0x10 | 0x40)  # IMAGE_ICON, dosyadan
        veri = NOTIFYICONDATAW()
        veri.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        veri.hWnd = pencere_tutamaci(pencere)
        veri.uID = 7
        veri.uFlags = 0x2 | 0x4 | 0x10  # NIF_ICON | NIF_TIP | NIF_INFO
        veri.hIcon = hicon
        veri.hBalloonIcon = hicon
        veri.szTip = APP_ADI
        veri.szInfoTitle = baslik[:63]
        veri.szInfo = metin[:255]
        veri.dwInfoFlags = 0x4 | 0x20  # NIIF_USER | NIIF_LARGE_ICON: programın simgesi
        shell.Shell_NotifyIconW(2, ctypes.byref(veri))  # öncekinden kalmışsa kaldır
        tamam = bool(shell.Shell_NotifyIconW(0, ctypes.byref(veri)))  # NIM_ADD

        def kaldir_():
            shell.Shell_NotifyIconW(2, ctypes.byref(veri))  # NIM_DELETE
            if hicon:
                user32.DestroyIcon(hicon)
        pencere.after(12000, kaldir_)
        return tamam
    except Exception:
        return False


def kalan_sure_yaz(saniye) -> str:
    if saniye is None:
        return ""
    s = int(saniye)
    if s < 60:
        return f"{s} sn kaldı"
    if s < 3600:
        return f"{s // 60} dk kaldı"
    return f"{s // 3600} sa {s % 3600 // 60} dk kaldı"


class IlerleyenDugme(ctk.CTkCanvas):
    """Ana düğme. İndirirken içi soldan sağa dolar, üstünde yüzde, hız ve kalan süre yazar.
    Durumlar: pasif (hazırlanıyor), hazir (İndir), ilerliyor, bitti (Klasörde göster)."""

    def __init__(self, ana, aile: str, komut, yukseklik=46):
        import tkinter.font as tkfont
        self.olcek = ctk.ScalingTracker.get_widget_scaling(ana)
        super().__init__(ana, height=round(yukseklik * self.olcek), highlightthickness=0, bd=0,
                         bg=RENK["zemin"], cursor="hand2")
        self.komut = komut
        self.yazi_tipi = tkfont.Font(family=aile, size=-round(15 * self.olcek), weight="bold")
        self.durum, self.yazi, self.oran, self.ustunde = "pasif", "Hazırlanıyor…", 0.0, False
        self.bind("<Configure>", lambda e: self._ciz())
        self.bind("<Enter>", lambda e: self._ustunde(True))
        self.bind("<Leave>", lambda e: self._ustunde(False))
        self.bind("<ButtonRelease-1>", self._tik)

    def ayarla(self, durum: str | None = None, yazi: str | None = None, oran: float | None = None):
        if durum is not None:
            self.durum = durum
        if yazi is not None:
            self.yazi = yazi
        if oran is not None:
            self.oran = max(0.0, min(1.0, oran))
        self.configure(cursor="hand2" if self.durum in ("hazir", "bitti") else "arrow")
        self._ciz()

    def _ustunde(self, deger):
        self.ustunde = deger
        self._ciz()

    def _tik(self, olay):
        if self.durum in ("hazir", "bitti") and 0 <= olay.x <= self.winfo_width() and 0 <= olay.y <= self.winfo_height():
            self.komut(self.durum)

    def _yuvarlak(self, x1, y1, x2, y2, r, **k):
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        n = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
             x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.create_polygon(n, smooth=True, **k)

    def _ciz(self):
        self.delete("all")
        g, y = self.winfo_width(), self.winfo_height()
        if g < 4:
            return
        r = round(KOSE * self.olcek)
        yazi_rengi = "#FFFFFF"
        if self.durum == "ilerliyor":
            self._yuvarlak(0, 0, g, y, r, fill="#3A1F18", outline="")
            if self.oran > 0:
                self._yuvarlak(0, 0, max(g * self.oran, 2 * r), y, r, fill=RENK["vurgu"], outline="")
        elif self.durum == "bitti":
            self._yuvarlak(0, 0, g - 1, y - 1, r, fill="#26282D" if self.ustunde else RENK["yuzey2"],
                           outline=RENK["cizgi"])
            yazi_rengi = RENK["metin"]
        elif self.durum == "pasif":
            self._yuvarlak(0, 0, g, y, r, fill="#8E3A27", outline="")
            yazi_rengi = "#F3C9BD"
        else:
            self._yuvarlak(0, 0, g, y, r, fill=RENK["vurgu_koyu"] if self.ustunde else RENK["vurgu"], outline="")
        self.create_text(g / 2, y / 2, text=self.yazi, fill=yazi_rengi, font=self.yazi_tipi)


# ---------------------------------------------------------------- uygulama

def link_mi(metin: str) -> bool:
    import re
    return bool(metin) and len(metin) < 2048 and re.fullmatch(r"https?://\S+", metin) is not None


def kisa_boyut(b) -> str:
    if not b:
        return ""
    if b >= 1024 ** 3:
        return f"{b / 1024 ** 3:.1f} GB".replace(".", ",")
    return "< 1 MB" if b < 1024 ** 2 else f"{b / 1024 ** 2:.0f} MB"


def video_rozetleri(b: dict) -> tuple[list[str], int | None]:
    """Videonun en iyi görüntüsünden rozetler (4K, 60 fps, HDR) ve en büyük kısa kenar."""
    goruntuler = [f for f in b.get("formats") or [] if f.get("vcodec") not in (None, "none") and f.get("height")]
    if not goruntuler:
        return [], None
    kisa = lambda f: min(f.get("width") or f["height"], f["height"])
    en = max(kisa(f) for f in goruntuler)
    adlar = {2160: "4K", 4320: "8K"}
    rozetler = [adlar.get(en, f"{en}p")]
    fps = max((f.get("fps") or 0) for f in goruntuler if kisa(f) == en)
    if fps >= 50:
        rozetler.append(f"{fps:.0f} fps")
    if any((f.get("dynamic_range") or "SDR") != "SDR" for f in goruntuler):
        rozetler.append("HDR")
    return rozetler, en


class Uygulama(ctk.CTk, *_DND_TABANI):
    def __init__(self, smoke: list | None = None, kuruldu: bool = False):
        super().__init__()
        self.dnd = False
        if TkinterDnD:
            try:
                TkinterDnD._require(self)
                self.dnd = True
            except Exception:
                pass
        self.kuruldu = kuruldu  # kendini_kur() az önce kurup bizi açtıysa
        self.kart = None  # sol alttaki bildirim kartı
        # Test modu: --smoke <link> <klasör> <bicim> <kayıt dosyası> → pencere gizli, indir, kapan
        self.smoke = smoke
        self.smoke_kayit = smoke[3] if smoke else None
        ctk.set_appearance_mode("dark")
        self.title(APP_ADI)
        self.geometry("680x770")
        self.minsize(640, 720)
        self.configure(fg_color=RENK["zemin"])
        try:  # exe içinde dosyalar geçici klasöre (_MEIPASS) açılır
            self.iconbitmap(str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "simge.ico"))
        except Exception:
            pass

        self.ayar = ayar_oku()
        self.klasor = self.ayar.get("klasor") or str(Path.home() / "Downloads")
        self.olaylar: queue.Queue = queue.Queue()  # iş parçacığından arayüze mesajlar
        self.iptal_istendi = False
        self.indiriyor = False
        self.hazir = False
        self.araclar: dict = {}
        self.yeni_surum: dict | None = None
        self.onizleme_no = 0  # her yeni link isteği bir numara alır; eski cevaplar atılır
        self.onizleme_anahtar = None
        self.onizleme_zamanlayici = None
        self.onizleme_resim = None  # CTkImage silinmesin diye referans
        self.son_dosya = None  # son indirmenin diske yazılan dosyası
        self.son_yol = None  # "Bitti · Klasörde göster" düğmesinin açacağı yer
        self.kart_tur = None  # sol alttaki kartın türü (guncelleme / kurulum / bitti)
        self.onizleme_bilgi = None  # önizlemesi gösterilen videonun bilgisi (boyut hesabı için)
        self.onizleme_son = ("bos", None)  # pano şeridi kapanınca geri dönülecek görünüm
        self.pano_onerilen = None  # aynı link için şerit bir kez çıkar
        self.pano_zamanlayici = None
        self.onizleme_veri = None  # son gösterilen önizleme (sıraya eklerken başlık için)
        # İndirme sırası: her öğe bir sözlük (url, ayarlar, durum, ilerleme). durum:
        # sirada / iniyor / hata / iptal. Biten öğe sıradan çıkar, "son indirilenler"e geçer.
        self.sira: list[dict] = []
        self.sira_sayac = 0
        self.aktif: dict | None = None  # şu an inen öğe
        self.aktif_satir = None  # inen öğenin listedeki yazısı ve çubuğu (hızlı güncelleme için)
        self.son_basarili = False
        if not self.smoke:  # program kapanırken sırada kalanlar
            for k in self.ayar.get("sira") or []:
                if k.get("url"):
                    self._siraya_koy(dict(k, durum=k.get("durum") if k.get("durum") in ("hata", "iptal") else "sirada"))

        self._pencereyi_geri_getir()
        self._arayuz_kur()
        self.protocol("WM_DELETE_WINDOW", self._kapanirken)
        self.bind("<FocusIn>", self._pano_kontrol_iste, add="+")  # pencere öne gelince panoya bak
        self._birakma_hedefi(self)
        self.bind("<Escape>", lambda e: self._iptal() if self.indiriyor else None)
        self.update_idletasks()
        koyu_baslik_cubugu(self, RENK["zemin"])
        self.after(150, self.link.focus_set)
        self.after(100, self._olaylari_isle)
        threading.Thread(target=self._hazirla, daemon=True).start()

    # ---- pencere boyutu ve konumu (kapatırken kaydedilir, açılışta geri gelir)
    def _pencereyi_geri_getir(self):
        import re
        eslesme = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.ayar.get("pencere") or "")
        if not eslesme or self.smoke:
            return
        g, y, x, ust = (int(v) for v in eslesme.groups())
        try:  # konum hâlâ bir ekranın içinde mi? (ikinci ekran çıkarılmış olabilir)
            import ctypes
            m = ctypes.windll.user32.GetSystemMetrics
            sol, ust_s, gen, yuk = m(76), m(77), m(78), m(79)  # sanal ekran (bütün monitörler)
            if not (sol <= x < sol + gen - 100 and ust_s <= ust < ust_s + yuk - 100):
                return
        except Exception:
            return
        self.geometry(f"{max(g, 640)}x{max(y, 720)}+{x}+{ust}")

    def _kapanirken(self):
        if not self.smoke and self.state() == "normal":
            self.ayar["pencere"] = self.geometry()
            ayar_yaz(self.ayar)
        self.destroy()

    # ---- arayüz
    # ---- yazı tipleri ve ortak parçalar
    def _yazi(self, boyut=13, kalin=False, baslik=False):
        """Windows 11'de Segoe UI Variable, Windows 10'da Segoe UI."""
        if not hasattr(self, "_aileler"):
            import tkinter.font as tkfont
            self._aileler = set(tkfont.families(self))
        tur = "Display" if baslik else "Text"
        aile = f"Segoe UI Variable {tur}"
        if aile not in self._aileler:
            aile = "Segoe UI"
        return ctk.CTkFont(family=aile, size=boyut, weight="bold" if kalin else "normal")

    def _sade_dugme(self, ana, yazi, komut, genislik=84, yukseklik=32, simge=None):
        """Çerçeveli, dolgusuz ikincil düğme. simge: SIMGE sözlüğündeki ad."""
        resim = simge_resmi(SIMGE[simge], 13, RENK["soluk"]) if simge else None
        return ctk.CTkButton(ana, text=yazi, command=komut, width=genislik, height=yukseklik,
                             image=resim, compound="left",
                             corner_radius=KOSE, fg_color="transparent", border_width=1,
                             border_color=RENK["cizgi"], hover_color=RENK["yuzey2"],
                             text_color=RENK["metin"], text_color_disabled=RENK["silik"],
                             font=self._yazi(12))

    def _etiket(self, ana, yazi, renk="metin", **k):
        k.setdefault("font", self._yazi(13))
        k.setdefault("anchor", "w")
        return ctk.CTkLabel(ana, text=yazi, text_color=RENK[renk], **k)

    def _arayuz_kur(self):
        R = RENK
        p = {"padx": 24}

        # Başlık
        ust = ctk.CTkFrame(self, fg_color="transparent")
        ust.pack(fill="x", pady=(18, 12), **p)
        self._etiket(ust, APP_ADI, font=self._yazi(22, kalin=True, baslik=True)).pack(side="left")
        self._etiket(ust, f"v{SURUM}", "silik", font=self._yazi(12)).pack(side="right", pady=(6, 0))

        # Link kutusu: çerçeve odaklanınca vurgu rengine döner
        self.link_kutu = ctk.CTkFrame(self, fg_color=R["yuzey"], border_width=1, border_color=R["cizgi"],
                                      corner_radius=KOSE, height=50)
        self.link_kutu.pack(fill="x", **p)
        self.link_kutu.pack_propagate(False)
        self.link = ctk.CTkEntry(self.link_kutu, placeholder_text="Video veya oynatma listesi linkini yapıştır",
                                 fg_color=R["yuzey"], border_width=0, text_color=R["metin"],
                                 placeholder_text_color=R["silik"], font=self._yazi(14))
        self.link.pack(side="left", fill="x", expand=True, padx=(12, 6), pady=8)
        self._sade_dugme(self.link_kutu, "Yapıştır", self._yapistir, 96, 32, "yapistir").pack(side="right", padx=9)
        self.link.bind("<Return>", lambda e: self.indir())
        self.link.bind("<KeyRelease>", self._onizleme_iste)
        self.link.bind("<<Paste>>", lambda e: self.after(10, self._onizleme_iste))
        self.link.bind("<FocusIn>", lambda e: self.link_kutu.configure(border_color=R["vurgu"]))
        self.link.bind("<FocusOut>", lambda e: self.link_kutu.configure(border_color=R["cizgi"]))

        # Önizleme alanı: sabit yükseklik, böylece link gelince düzen zıplamaz
        self.onizleme = ctk.CTkFrame(self, fg_color=R["yuzey"], corner_radius=KOSE, height=ONIZLEME_BOYUT[1] + 24)
        self.onizleme.pack(fill="x", pady=(8, 0), **p)
        self.onizleme.pack_propagate(False)
        self._onizleme_goster("bos")

        # Seçenekler: solda küçük etiket, sağda denetim
        sec = ctk.CTkFrame(self, fg_color="transparent")
        sec.pack(fill="x", pady=(14, 0), **p)
        sec.grid_columnconfigure(1, weight=1)
        segment = dict(height=32, corner_radius=KOSE, font=self._yazi(12), fg_color=R["yuzey"],
                       unselected_color=R["yuzey"], unselected_hover_color=R["yuzey2"],
                       selected_color=R["vurgu"], selected_hover_color=R["vurgu_koyu"],
                       text_color=R["metin"], text_color_disabled=R["silik"])

        def satir_etiketi(no, yazi):
            self._etiket(sec, yazi, "soluk", font=self._yazi(12), width=72).grid(
                row=no, column=0, sticky="w", pady=4)

        self.bicim = ctk.StringVar(value=self.ayar.get("bicim", "video"))
        bicim_adlari = {"video": "Video · MP4", "ses": "Ses · MP3"}
        satir_etiketi(0, "Biçim")
        self.bicim_sekme = ctk.CTkSegmentedButton(
            sec, values=list(bicim_adlari.values()), width=260, dynamic_resizing=False,
            command=lambda ad: self.bicim.set(next(k for k, v in bicim_adlari.items() if v == ad)), **segment)
        self.bicim_sekme.grid(row=0, column=1, sticky="w", pady=4)
        self.bicim.trace_add("write", lambda *_: (
            self.bicim_sekme.set(bicim_adlari.get(self.bicim.get(), bicim_adlari["video"])),
            self._kalite_durumu()))

        satir_etiketi(1, "Kalite")
        kalite = self.ayar.get("kalite", KALITELER[0])
        self.kalite = ctk.StringVar(value=kalite if kalite in KALITELER else KALITELER[0])
        # Sekmede görünen yazı: "1080p" ya da boyut biliniyorsa "1080p\n310 MB"
        self.kalite_yazilari = {k: k for k in KALITELER}
        self.kalite_sekme = ctk.CTkSegmentedButton(
            sec, values=KALITELER, width=440, dynamic_resizing=False,
            command=lambda yazi: self.kalite.set(next(k for k, v in self.kalite_yazilari.items() if v == yazi)),
            **dict(segment, height=44))
        self.kalite_sekme.grid(row=1, column=1, sticky="w", pady=4)
        self.kalite_sekme.set(self.kalite.get())
        self.kalite.trace_add("write", lambda *_: self.kalite_sekme.set(
            self.kalite_yazilari.get(self.kalite.get(), self.kalite.get())))

        anahtar = dict(font=self._yazi(13), text_color=R["metin"], text_color_disabled=R["silik"],
                       progress_color=R["vurgu"], fg_color=R["cizgi"], button_color=R["metin"],
                       button_hover_color="#FFFFFF", switch_width=36, switch_height=18)
        self.uyumlu = ctk.BooleanVar(value=bool(self.ayar.get("uyumlu", False)))
        uy = ctk.CTkFrame(sec, fg_color="transparent")
        uy.grid(row=2, column=1, sticky="w", pady=(6, 2))
        self.uyumlu_kutu = ctk.CTkSwitch(uy, text="Uyumlu (H.264)", variable=self.uyumlu,
                                         command=self._boyutlari_hesapla, **anahtar)
        self.uyumlu_kutu.pack(side="left")
        self.uyumlu_not = self._etiket(uy, "her cihazda açılır, en fazla 1080p", "silik", font=self._yazi(12))
        self.uyumlu_not.pack(side="left", padx=(4, 0))

        self.liste = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(sec, text="Oynatma listesinin tamamını indir", variable=self.liste,
                      command=self._onizleme_iste, **anahtar).grid(row=3, column=1, sticky="w", pady=(4, 2))

        satir_etiketi(4, "Klasör")
        kl = ctk.CTkFrame(sec, fg_color="transparent")
        kl.grid(row=4, column=1, sticky="ew", pady=(8, 0))
        self.klasor_etiket = self._etiket(kl, self._klasor_yazisi(), font=self._yazi(13))
        self.klasor_etiket.pack(side="left", fill="x", expand=True)
        self._sade_dugme(kl, "Aç", self._klasoru_ac, 64, 32, "klasor").pack(side="right")
        self._sade_dugme(kl, "Değiştir", self._klasor_sec, 96, 32, "degistir").pack(side="right", padx=(0, 6))

        # Ana düğme
        dugmeler = ctk.CTkFrame(self, fg_color="transparent")
        dugmeler.pack(fill="x", pady=(16, 0), **p)
        self.indir_btn = IlerleyenDugme(dugmeler, self._yazi(15).cget("family"), self._ana_dugme_tik)
        self.indir_btn.pack(side="left", fill="x", expand=True)
        self.iptal_btn = self._sade_dugme(dugmeler, "İptal", self._iptal, 96, 46, "iptal")
        self.iptal_btn.configure(state="disabled")
        self.iptal_btn.pack(side="left", padx=(8, 0))

        # Durum satırı (ilerleme artık düğmenin içinde)
        self.durum = self._etiket(self, "", "soluk", font=self._yazi(12))
        self.durum.pack(fill="x", pady=(10, 0), **p)

        # Son indirilenler + katlanır ayrıntılar
        alt = ctk.CTkFrame(self, fg_color="transparent")
        alt.pack(fill="x", pady=(14, 0), **p)
        self.alt_baslik = self._etiket(alt, "SON İNDİRİLENLER", "silik", font=self._yazi(11, kalin=True))
        self.alt_baslik.pack(side="left")
        self.ayrinti_btn = ctk.CTkButton(alt, text="Ayrıntılar ▸", width=96, height=24, fg_color="transparent",
                                         hover_color=R["yuzey"], text_color=R["soluk"], font=self._yazi(12),
                                         command=self._ayrintilar)
        self.ayrinti_btn.pack(side="right")
        cizgi = ctk.CTkFrame(self, height=1, fg_color=R["cizgi"])
        cizgi.pack(fill="x", pady=(6, 0), **p)
        # Alt alan sabit yükseklikte: "Ayrıntılar" listeyle teknik kaydı yer değiştirir,
        # pencere boyu değişmez
        self.alt_alan = ctk.CTkFrame(self, fg_color="transparent", height=140)
        self.alt_alan.pack(fill="both", expand=True, pady=(0, 14), **p)
        self.alt_alan.pack_propagate(False)
        self.son_liste = ctk.CTkScrollableFrame(self.alt_alan, fg_color="transparent", corner_radius=0,
                                                scrollbar_button_color=R["cizgi"],
                                                scrollbar_button_hover_color=R["silik"])
        self.son_liste.pack(fill="both", expand=True)
        self._son_listeyi_ciz()

        # "Ayrıntılar": küçük ayarlar + teknik kayıt
        self.ayrinti_alan = ctk.CTkFrame(self.alt_alan, fg_color="transparent")
        self.ses = ctk.BooleanVar(value=self.ayar.get("ses", True))
        ctk.CTkSwitch(self.ayrinti_alan, text="İndirme bitince ses çal", variable=self.ses,
                      command=self._ses_ayari, **anahtar).pack(anchor="w", pady=(8, 6))
        self.kayit = ctk.CTkTextbox(self.ayrinti_alan, font=ctk.CTkFont(family="Consolas", size=11),
                                    fg_color=R["yuzey"], text_color=R["soluk"], corner_radius=KOSE,
                                    border_width=0)
        self.kayit.pack(fill="both", expand=True)
        self.kayit.configure(state="disabled")
        self.bicim.set(self.bicim.get())  # sekmeyi kayıtlı seçime getir

    def _kalite_durumu(self):
        durum = "normal" if self.bicim.get() == "video" else "disabled"
        self.kalite_sekme.configure(state=durum)
        self.uyumlu_kutu.configure(state=durum)
        self.uyumlu_not.configure(text_color=RENK["silik"] if durum == "normal" else RENK["cizgi"])

    def _klasor_yazisi(self) -> str:
        """Ev klasörü kısaltılır: C:\\Users\\ad\\Downloads → ~\\Downloads"""
        ev = str(Path.home())
        k = str(Path(self.klasor))
        return kisalt("~" + k[len(ev):] if k.lower().startswith(ev.lower()) else k, 60)

    def _ayrintilar(self):
        if self.ayrinti_alan.winfo_ismapped():
            self.ayrinti_alan.pack_forget()
            self.son_liste.pack(fill="both", expand=True)
            self.ayrinti_btn.configure(text="Ayrıntılar ▸")
            self.alt_baslik.configure(text=self._liste_basligi())
        else:
            self.son_liste.pack_forget()
            self.ayrinti_alan.pack(fill="both", expand=True)
            self.ayrinti_btn.configure(text="Listeye dön ◂")
            self.alt_baslik.configure(text="AYRINTILAR")

    def _ses_ayari(self):
        self.ayar["ses"] = self.ses.get()
        ayar_yaz(self.ayar)

    def _ana_dugme_tik(self, durum: str):
        if durum == "hazir":
            self.indir()
        elif durum == "bitti":
            self._dosyayi_goster(self.son_yol)

    def _durum_yaz(self, metin: str):
        renk = ("hata" if metin.startswith(("Hata", "yt-dlp yok", "Güncelleme yapılamadı"))
                else "basari" if metin.startswith("Tamamlandı") else "soluk")
        self.durum.configure(text=metin, text_color=RENK[renk])

    # ---- son indirilenler
    def _liste_basligi(self) -> str:
        if not self.sira:
            return "SON İNDİRİLENLER"
        bekleyen = sum(o["durum"] == "sirada" for o in self.sira)
        return "İNDİRMELER" + (f" · {bekleyen} SIRADA" if bekleyen else "")

    def _son_listeyi_ciz(self):
        """Önce sıradakiler (inen, bekleyen, hata veren), altında son indirilenler."""
        for c in self.son_liste.winfo_children():
            c.destroy()
        self.aktif_satir = None
        if not self.ayrinti_alan_acik():
            self.alt_baslik.configure(text=self._liste_basligi())
        son = self.ayar.get("son") or []
        if not son and not self.sira:
            self._etiket(self.son_liste, "Henüz bir şey indirmedin.", "silik",
                         font=self._yazi(12)).pack(fill="x", pady=(10, 0))
            return
        for o in self.sira:
            self._sira_satiri(o)
        for oge in son:
            satir = ctk.CTkFrame(self.son_liste, fg_color="transparent", height=42, corner_radius=KOSE)
            satir.pack(fill="x", pady=(4, 0))
            satir.pack_propagate(False)
            self._sade_dugme(satir, "Göster", lambda y=oge.get("yol"): self._dosyayi_goster(y), 80, 28,
                             "goster").pack(side="right", padx=(0, 6))
            yazi = ctk.CTkFrame(satir, fg_color="transparent")
            yazi.pack(side="left", fill="x", expand=True, padx=(8, 0))
            etiketler = [self._etiket(yazi, kisalt(oge.get("ad", ""), 62), font=self._yazi(13)),
                         self._etiket(yazi, oge.get("ayrinti", ""), "silik", font=self._yazi(11))]
            for e in etiketler:
                e.pack(fill="x")
            self._ustune_gelince(satir, [yazi, *etiketler])
        self._birakma_hedefi(self.son_liste)

    def ayrinti_alan_acik(self) -> bool:
        return hasattr(self, "ayrinti_alan") and self.ayrinti_alan.winfo_ismapped()

    def _ayar_ozeti(self, o: dict) -> str:
        if o["bicim"] == "ses":
            parca = ["MP3"]
        else:
            parca = [o["kalite"]] + (["H.264"] if o.get("uyumlu") else [])
        return " · ".join(parca + (["liste"] if o.get("liste") else []))

    def _sira_satiri(self, o: dict):
        R = RENK
        iniyor = o["durum"] == "iniyor"
        satir = ctk.CTkFrame(self.son_liste, fg_color="transparent", height=50 if iniyor else 42,
                             corner_radius=KOSE)
        satir.pack(fill="x", pady=(4, 0))
        satir.pack_propagate(False)
        dugmeler = ctk.CTkFrame(satir, fg_color="transparent")
        dugmeler.pack(side="right", padx=(0, 6))
        if iniyor:
            self._sade_dugme(dugmeler, "İptal", self._iptal, 80, 28, "iptal").pack(side="right")
        elif o["durum"] == "sirada":
            self._sade_dugme(dugmeler, "Çıkar", lambda: self._siradan_cikar(o), 72, 28).pack(side="right")
        else:  # hata / iptal
            ctk.CTkButton(dugmeler, text="Tekrar dene", width=96, height=28, corner_radius=KOSE,
                          fg_color=R["vurgu"], hover_color=R["vurgu_koyu"], text_color="#FFFFFF",
                          font=self._yazi(12, kalin=True), command=lambda: self._tekrar_dene(o)).pack(side="right")
            self._sade_dugme(dugmeler, "Çıkar", lambda: self._siradan_cikar(o), 64, 28).pack(
                side="right", padx=(0, 6))
        yazi = ctk.CTkFrame(satir, fg_color="transparent")
        yazi.pack(side="left", fill="x", expand=True, padx=(8, 10))
        self._etiket(yazi, kisalt(o.get("baslik") or o["url"], 56), font=self._yazi(13)).pack(fill="x")
        if iniyor:
            alt = self._etiket(yazi, o.get("yazi") or "Başlıyor…", "soluk", font=self._yazi(11))
            alt.pack(fill="x")
            cubuk = ctk.CTkProgressBar(yazi, height=3, corner_radius=0, fg_color=R["yuzey2"],
                                       progress_color=R["vurgu"])
            cubuk.set(o.get("oran") or 0)
            cubuk.pack(fill="x", pady=(3, 0))
            self.aktif_satir = (alt, cubuk)
        elif o["durum"] == "sirada":
            self._etiket(yazi, "Sırada · " + self._ayar_ozeti(o), "silik", font=self._yazi(11)).pack(fill="x")
        else:
            metin = "İptal edildi" if o["durum"] == "iptal" else "Hata: " + (o.get("hata") or "indirilemedi")
            self._etiket(yazi, kisalt(metin, 70), "hata" if o["durum"] == "hata" else "silik",
                         font=self._yazi(11)).pack(fill="x")

    # ---- sıra işlemleri
    def _siraya_koy(self, o: dict) -> dict:
        self.sira_sayac += 1
        oge = {"id": self.sira_sayac, "url": o["url"], "bicim": o.get("bicim", "video"),
               "kalite": o.get("kalite") if o.get("kalite") in KALITELER else KALITELER[0],
               "uyumlu": bool(o.get("uyumlu")), "liste": bool(o.get("liste")),
               "klasor": o.get("klasor") or self.klasor, "baslik": o.get("baslik") or "",
               "durum": o.get("durum", "sirada"), "hata": o.get("hata", ""), "yazi": "", "oran": 0.0}
        self.sira.append(oge)
        return oge

    def _baslik_al(self, no: int, url: str, liste: bool):
        try:
            import yt_dlp
            s = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": not liste,
                 "extract_flat": "in_playlist", "logger": SessizGunluk()}
            with yt_dlp.YoutubeDL(s) as ydl:
                b = ydl.extract_info(url, download=False, process=False)
            if b and b.get("title"):
                self._gonder("baslik", {"id": no, "baslik": b["title"]})
        except Exception:
            pass

    def _sira_degisti(self):
        """Sıra değişince: liste yeniden çizilir ve sıra ayarlara yazılır (kapanınca kaybolmasın)."""
        if not self.smoke:
            self.ayar["sira"] = [{k: o[k] for k in ("url", "bicim", "kalite", "uyumlu", "liste", "klasor",
                                                     "baslik", "hata")}
                                 | {"durum": "sirada" if o["durum"] == "iniyor" else o["durum"]}
                                 for o in self.sira]
            ayar_yaz(self.ayar)
        self._son_listeyi_ciz()

    def _siradan_cikar(self, o: dict):
        if o["durum"] == "iniyor":
            return
        self.sira = [x for x in self.sira if x is not o]
        self._sira_degisti()
        self._ana_dugme_guncelle()

    def _tekrar_dene(self, o: dict):
        o.update(durum="sirada", hata="", yazi="", oran=0.0)
        self._sira_degisti()
        self._sira_ilerlet()

    def _sira_ilerlet(self):
        """Bir şey inmiyorsa sıradaki ilk öğeyi başlatır."""
        if self.indiriyor or not self.hazir:
            return
        oge = next((o for o in self.sira if o["durum"] == "sirada"), None)
        if not oge:
            return
        oge.update(durum="iniyor", yazi="Başlıyor…", oran=0.0)
        self.aktif = oge
        self.indiriyor = True
        self.iptal_istendi = False
        self.son_dosya = None
        self.son_basarili = False
        self.iptal_btn.configure(state="normal")
        self._sira_degisti()
        self._ana_dugme_guncelle()
        threading.Thread(target=self._indir_is, args=(oge,), daemon=True).start()

    def _ana_dugme_guncelle(self):
        """Ana düğme: inerken o öğenin ilerlemesi; inerken yeni link yazılmışsa "Sıraya ekle"."""
        if not self.hazir or self.indir_btn.durum == "pasif":
            return
        url = self.link.get().strip()
        sirada = any(o["url"] == url and o["durum"] in ("sirada", "iniyor") for o in self.sira)
        if self.indiriyor and self.aktif:
            if link_mi(url) and not sirada:
                self.indir_btn.ayarla("hazir", "Sıraya ekle")
            else:
                self.indir_btn.ayarla("ilerliyor", self.aktif.get("yazi") or "Başlıyor…", self.aktif.get("oran") or 0)
        elif self.indir_btn.durum != "bitti":
            self.indir_btn.ayarla("hazir", "İndir", 0)

    def _aktif_ilerleme(self, yazi=None, oran=None):
        if not self.aktif:
            return
        if yazi is not None:
            self.aktif["yazi"] = yazi
        if oran is not None:
            self.aktif["oran"] = oran
        if self.aktif_satir:
            try:
                self.aktif_satir[0].configure(text=self.aktif["yazi"])
                self.aktif_satir[1].set(self.aktif["oran"] or 0)
            except Exception:
                self.aktif_satir = None
        if self.indir_btn.durum == "ilerliyor":
            self.indir_btn.ayarla(yazi=self.aktif["yazi"], oran=self.aktif["oran"])

    def _ustune_gelince(self, satir, icindekiler):
        """Fare satırın üstündeyken zemin hafifçe aydınlanır. İçteki parçaya geçerken
        söndürmemek için fare gerçekten satırın dışına çıktı mı diye bakılır."""
        def gir(_):
            satir.configure(fg_color=RENK["yuzey"])
            for w in icindekiler:
                w.configure(fg_color=RENK["yuzey"])

        def cik(_):
            w = self.winfo_containing(*self.winfo_pointerxy())
            while w is not None:
                if w is satir or str(w).startswith(str(satir)):
                    return
                w = w.master
            satir.configure(fg_color="transparent")
            for w in icindekiler:
                w.configure(fg_color="transparent")
        for w in [satir, *icindekiler]:
            w.bind("<Enter>", gir, add="+")
            w.bind("<Leave>", cik, add="+")

    def _son_ekle(self, ad: str, ayrinti: str, yol: str | None):
        from datetime import datetime
        aylar = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()
        simdi = datetime.now()
        oge = {"ad": ad, "ayrinti": f"{ayrinti} · {simdi.day} {aylar[simdi.month - 1]} {simdi:%H:%M}",
               "yol": yol}
        self.ayar["son"] = [oge] + [o for o in self.ayar.get("son") or [] if o.get("yol") != yol][:9]
        if not self.smoke:
            ayar_yaz(self.ayar)
        self._son_listeyi_ciz()

    def _dosyayi_goster(self, yol: str | None):
        if yol and Path(yol).exists():
            subprocess.Popen(f'explorer /select,"{yol}"')
        elif yol and Path(yol).parent.exists():
            os.startfile(Path(yol).parent)
        else:
            self._klasoru_ac()

    # ---- link önizlemesi
    def _onizleme_iste(self, *_):
        """Yazmayı bitirmesini bekler (yarım sn), sonra bilgiyi arka planda alır."""
        if self.indir_btn.durum == "bitti":  # yeni link: düğme tekrar "İndir"
            self.indir_btn.ayarla("hazir", "İndir", 0)
        self._ana_dugme_guncelle()
        if self.onizleme_zamanlayici:
            self.after_cancel(self.onizleme_zamanlayici)
        self.onizleme_zamanlayici = self.after(500, self._onizleme_baslat)

    def _onizleme_baslat(self):
        self.onizleme_zamanlayici = None
        url = self.link.get().strip()
        anahtar = (url, self.liste.get())
        if anahtar == self.onizleme_anahtar:
            return
        self.onizleme_anahtar = anahtar
        self.onizleme_no += 1
        if not url.startswith("http"):
            self._onizleme_goster("bos")
            return
        if not self.hazir:  # yt-dlp hazır olunca tekrar denenir
            self.onizleme_anahtar = None
            self._onizleme_goster("bekliyor")
            return
        self._onizleme_goster("yukleniyor")
        threading.Thread(target=self._onizleme_is, args=(url, self.liste.get(), self.onizleme_no),
                         daemon=True).start()

    def _onizleme_is(self, url, liste, no):
        try:
            import yt_dlp
            s = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": not liste,
                 "extract_flat": "in_playlist", "logger": SessizGunluk()}
            with yt_dlp.YoutubeDL(s) as ydl:
                b = ydl.extract_info(url, download=False)
            if no != self.onizleme_no:
                return
            if b.get("_type") == "playlist":
                adet = b.get("playlist_count") or len([e for e in b.get("entries") or [] if e])
                ust = b.get("uploader") or b.get("channel") or ""
                meta = " · ".join(x for x in ("Oynatma listesi", f"{adet} video", ust) if x)
                ilk = next((e for e in b.get("entries") or [] if e), {}) or {}
                kapak = self._kapak_adresi(b) or self._kapak_adresi(ilk)
                rozetler, sure, bilgi = [], "", None
            else:
                meta = b.get("uploader") or b.get("channel") or b.get("extractor_key", "")
                kapak = self._kapak_adresi(b)
                rozetler, _ = video_rozetleri(b)
                sure, bilgi = sure_yaz(b.get("duration")), b
            veri = {"no": no, "baslik": b.get("title") or url, "meta": meta, "resim": None,
                    "rozetler": rozetler, "sure": sure, "bilgi": bilgi}
            self._gonder("onizleme", veri)
            if kapak:
                veri = dict(veri, resim=self._kapak_indir(kapak))
                if veri["resim"]:
                    self._gonder("onizleme", veri)
        except Exception:
            if no == self.onizleme_no:
                self._gonder("onizleme", {"no": no, "hata": True})

    # ---- kalite başına dosya boyutu
    def _boyutlari_hesapla(self):
        """yt-dlp'ye her kalite için "hangi dosyaları seçerdin?" diye sorulur (indirmeden);
        seçilen görüntü + sesin boyutları toplanır. Boyut yazmayan sitede boş kalır."""
        self._kalite_yazilarini_ayarla({}, None)
        if self.onizleme_bilgi:
            threading.Thread(target=self._boyutlar_is, daemon=True,
                             args=(self.onizleme_bilgi, self.uyumlu.get(), self.onizleme_no)).start()

    def _boyutlar_is(self, bilgi, uyumlu, no):
        import copy
        import yt_dlp
        boyutlar = {}
        try:
            for k in KALITELER:
                sirala = (["vcodec:h264"] if uyumlu else []) + ([f"res:{k[:-1]}"] if k.endswith("p") else [])
                s = {"quiet": True, "no_warnings": True, "logger": SessizGunluk(),
                     "format": "bv*+ba[ext=m4a]/bv*+ba/b"}
                if sirala:
                    s["format_sort"] = sirala
                with yt_dlp.YoutubeDL(s) as ydl:
                    secilen = ydl.process_ie_result(copy.deepcopy(bilgi), download=False)
                parcalar = secilen.get("requested_formats") or [secilen]
                olculer = [f.get("filesize") or f.get("filesize_approx") for f in parcalar]
                boyutlar[k] = sum(olculer) if all(olculer) else None
                if no != self.onizleme_no:
                    return
        except Exception as e:
            self._gonder("kayit", f"Boyut hesaplanamadı: {e}")
            return
        self._gonder("boyutlar", {"no": no, "boyutlar": boyutlar, "en": video_rozetleri(bilgi)[1]})

    def _kalite_yazilarini_ayarla(self, boyutlar: dict, en_kisa: int | None):
        self.kalite_yazilari = {k: f"{k}\n{kisa_boyut(boyutlar[k])}" if boyutlar.get(k) else k for k in KALITELER}
        self.kalite_sekme.configure(values=list(self.kalite_yazilari.values()))
        self.kalite_sekme.set(self.kalite_yazilari[self.kalite.get()])
        for k in KALITELER[1:]:  # videoda olmayan kaliteler soluk
            yok = en_kisa is not None and int(k[:-1]) > en_kisa
            try:
                self.kalite_sekme._buttons_dict[self.kalite_yazilari[k]].configure(
                    text_color=RENK["silik"] if yok else RENK["metin"])
            except Exception:
                pass
        self._kalite_durumu()

    # ---- pano: link kopyalayıp programa dönünce şerit
    def _pano_kontrol_iste(self, _=None):
        if not self.pano_zamanlayici:
            self.pano_zamanlayici = self.after(250, self._pano_kontrol)

    def _pano_kontrol(self):
        self.pano_zamanlayici = None
        if self.smoke or self.indiriyor or not self.hazir:
            return
        try:
            metin = self.clipboard_get().strip()
        except Exception:
            return
        if not link_mi(metin) or metin in (self.link.get().strip(), self.pano_onerilen):
            return
        self.pano_onerilen = metin
        self._onizleme_goster("pano", {"url": metin})

    def _panodan_al(self, url):
        self.link.delete(0, "end")
        self.link.insert(0, url)
        self.onizleme_son = ("bos", None)
        self._onizleme_iste()
        self._onizleme_baslat()

    # ---- sürükle-bırak
    def _birakma_hedefi(self, kok):
        """Linkin bırakılabilmesi için pencere ve içindeki her parça kaydedilir
        (Windows'ta her parça ayrı bir pencere sayılır)."""
        if not self.dnd:
            return
        for w in [kok, *self._torunlar(kok)]:
            if getattr(w, "_birakma_kayitli", False):
                continue
            try:
                w.drop_target_register(DND_TEXT, DND_FILES)
                w.dnd_bind("<<DropEnter>>", self._surukle_gir)
                w.dnd_bind("<<DropLeave>>", self._surukle_cik)
                w.dnd_bind("<<Drop>>", self._birak)
                w._birakma_kayitli = True
            except Exception:
                pass

    def _torunlar(self, w):
        for c in w.winfo_children():
            yield c
            yield from self._torunlar(c)

    def _surukle_gir(self, e):
        self.link_kutu.configure(border_color=RENK["vurgu"])
        return e.action

    def _surukle_cik(self, e):
        self.link_kutu.configure(border_color=RENK["cizgi"])
        return e.action

    def _birak(self, e):
        self.link_kutu.configure(border_color=RENK["cizgi"])
        url = None
        veri = (e.data or "").strip()
        if link_mi(veri):
            url = veri
        else:  # masaüstüne sürüklenmiş internet kısayolu (.url) da olabilir
            for yol in self.tk.splitlist(veri):
                if str(yol).lower().endswith(".url"):
                    try:
                        for satir in Path(yol).read_text(encoding="utf-8", errors="ignore").splitlines():
                            if satir.upper().startswith("URL=") and link_mi(satir[4:].strip()):
                                url = satir[4:].strip()
                                break
                    except Exception:
                        pass
                if url:
                    break
        if url and not self.indiriyor:
            self._panodan_al(url)
        elif not url:
            self._durum_yaz("Bırakılan şey bir link değil.")
        return e.action

    @staticmethod
    def _kapak_adresi(b: dict) -> str | None:
        if b.get("extractor_key") in ("Youtube", "YoutubeTab") or b.get("ie_key") == "Youtube":
            if b.get("id") and len(b["id"]) == 11:  # küçük jpg yeter, büyük webp'yi indirme
                return f"https://i.ytimg.com/vi/{b['id']}/mqdefault.jpg"
        if b.get("thumbnail"):
            return b["thumbnail"]
        kucukler = [t for t in b.get("thumbnails") or [] if t.get("url")]
        if not kucukler:
            return None
        # 320 px'e en yakın olan
        return min(kucukler, key=lambda t: abs((t.get("width") or 640) - 320))["url"]

    @staticmethod
    def _kapak_indir(url: str):
        import io
        from PIL import Image
        try:
            with http_istek(url, 10) as r:
                resim = Image.open(io.BytesIO(r.read())).convert("RGB")
        except Exception:
            return None
        # 16:9'a kırp (kenarlardan eşit), sonra iki kat boyuta küçült (yüksek DPI ekranlar için)
        g, y = resim.size
        hedef = 16 / 9
        if g / y > hedef:
            yeni_g = int(y * hedef)
            resim = resim.crop(((g - yeni_g) // 2, 0, (g - yeni_g) // 2 + yeni_g, y))
        else:
            yeni_y = int(g / hedef)
            resim = resim.crop((0, (y - yeni_y) // 2, g, (y - yeni_y) // 2 + yeni_y))
        return resim.resize((ONIZLEME_BOYUT[0] * 2, ONIZLEME_BOYUT[1] * 2), Image.LANCZOS)

    def _onizleme_goster(self, durum: str, veri: dict | None = None):
        R = RENK
        for c in self.onizleme.winfo_children():
            c.destroy()
        if durum != "pano":
            self.onizleme_son = (durum, veri)
        if durum in ("bos", "hata", "yukleniyor") and self.onizleme_bilgi:
            self.onizleme_bilgi = None
            self._kalite_yazilarini_ayarla({}, None)
        if durum == "pano":
            self._pano_seridi(veri["url"])
            self._birakma_hedefi(self.onizleme)
            return
        if durum in ("bos", "bekliyor", "hata"):
            yazi = {"bos": "Linki yapıştırınca videonun kapağı ve adı burada görünür.",
                    "bekliyor": "Program hazırlanıyor, bitince video bilgisi gelecek…",
                    "hata": "Bu linkten bilgi alınamadı. Yine de İndir'i deneyebilirsin."}[durum]
            self._etiket(self.onizleme, yazi, "silik", font=self._yazi(12), anchor="center").pack(expand=True)
            self._birakma_hedefi(self.onizleme)
            return
        kapak = ctk.CTkFrame(self.onizleme, fg_color=R["yuzey2"], corner_radius=4,
                             width=ONIZLEME_BOYUT[0], height=ONIZLEME_BOYUT[1])
        kapak.pack(side="left", padx=12, pady=12)
        kapak.pack_propagate(False)
        if veri and veri.get("resim"):
            self.onizleme_resim = ctk.CTkImage(light_image=veri["resim"], dark_image=veri["resim"],
                                               size=ONIZLEME_BOYUT)
            ctk.CTkLabel(kapak, text="", image=self.onizleme_resim).pack(fill="both", expand=True)
        if veri and veri.get("sure"):  # süre rozeti kapağın sağ altında
            ctk.CTkLabel(kapak, text=veri["sure"], font=self._yazi(11, kalin=True), text_color="#FFFFFF",
                         fg_color="#0B0B0C", corner_radius=3, height=18, width=10).place(
                relx=1.0, rely=1.0, x=-5, y=-5, anchor="se")
        yazi = ctk.CTkFrame(self.onizleme, fg_color="transparent")
        yazi.pack(side="left", fill="both", expand=True, padx=(4, 14), pady=14)
        if durum == "yukleniyor":
            self._etiket(yazi, "Video bilgisi alınıyor…", "soluk", font=self._yazi(13)).pack(fill="x")
            self._birakma_hedefi(self.onizleme)
            return
        self._etiket(yazi, kisalt(veri["baslik"], 110), font=self._yazi(14, kalin=True), justify="left",
                     wraplength=400).pack(fill="x", anchor="w")
        # Kanal adı ve yanında rozetler (4K, 60 fps, HDR) tek satırda
        alt = ctk.CTkFrame(yazi, fg_color="transparent")
        alt.pack(fill="x", anchor="w", pady=(6, 0))
        self._etiket(alt, kisalt(veri["meta"], 40), "soluk", font=self._yazi(12)).pack(side="left", padx=(0, 10))
        for ad in veri.get("rozetler") or []:
            ctk.CTkLabel(alt, text=ad, font=self._yazi(11, kalin=True), text_color=R["metin"],
                         fg_color=R["cizgi"], corner_radius=3, height=20, width=10).pack(side="left", padx=(0, 6))
        self._birakma_hedefi(self.onizleme)

    def _pano_seridi(self, url: str):
        """Önizleme alanında: "Panoda bir link var" + Yapıştır / Kapat."""
        R = RENK
        serit = ctk.CTkFrame(self.onizleme, fg_color="transparent")
        serit.pack(fill="both", expand=True, padx=12, pady=12)
        ctk.CTkFrame(serit, width=3, fg_color=R["vurgu"], corner_radius=0).pack(side="left", fill="y")
        sag = ctk.CTkFrame(serit, fg_color="transparent")
        sag.pack(side="right")
        ctk.CTkButton(sag, text="Yapıştır", width=96, height=32, corner_radius=KOSE, fg_color=R["vurgu"],
                      hover_color=R["vurgu_koyu"], text_color="#FFFFFF", font=self._yazi(12, kalin=True),
                      command=lambda: self._panodan_al(url)).pack(side="right")
        self._sade_dugme(sag, "Kapat", lambda: self._onizleme_goster(*self.onizleme_son), 72, 32).pack(
            side="right", padx=(0, 6))
        metin = ctk.CTkFrame(serit, fg_color="transparent")
        metin.pack(side="left", fill="both", expand=True, padx=(14, 10))
        self._etiket(metin, "PANODA BİR LİNK VAR", "silik", font=self._yazi(11, kalin=True)).pack(
            fill="x", pady=(16, 2))
        self._etiket(metin, kisalt(url, 58), "soluk", font=self._yazi(13)).pack(fill="x")

    def _yaz(self, metin: str):
        self.kayit.configure(state="normal")
        self.kayit.insert("end", metin + "\n")
        self.kayit.see("end")
        self.kayit.configure(state="disabled")

    def _yapistir(self):
        try:
            self.link.delete(0, "end")
            self.link.insert(0, self.clipboard_get().strip())
        except Exception:
            pass

    def _klasor_sec(self):
        yeni = filedialog.askdirectory(initialdir=self.klasor)
        if yeni:
            self.klasor = yeni
            self.klasor_etiket.configure(text=self._klasor_yazisi())
            self.ayar["klasor"] = yeni
            ayar_yaz(self.ayar)

    def _klasoru_ac(self):
        Path(self.klasor).mkdir(parents=True, exist_ok=True)
        os.startfile(self.klasor)

    def _iptal(self):
        if not self.indiriyor:
            return
        self.iptal_istendi = True
        self._durum_yaz("İptal ediliyor…")

    # ---- iş parçacığı -> arayüz
    def _olaylari_isle(self):
        """Kuyruktaki her mesajı ayrı ayrı işler. Biri hata verse bile döngü sürer
        (v1.0.2–1.0.3'te kart hatası döngüyü durdurup programı kilitlemişti)."""
        while True:
            try:
                tur, veri = self.olaylar.get_nowait()
            except queue.Empty:
                break
            try:
                if self._olay_isle(tur, veri) == "dur":
                    return
            except Exception as e:
                self._yaz(f"Arayüz hatası ({tur}): {e}")
        self.after(100, self._olaylari_isle)

    def _olay_isle(self, tur, veri):
        """Tek bir mesajı işler. "dur" dönerse pencere kapandı, döngü bitmeli."""
        if tur == "kayit":
            self._yaz(veri)
        elif tur == "durum":
            self._durum_yaz(veri)
        elif tur == "onizleme":
            if veri["no"] == self.onizleme_no:
                self._onizleme_goster("hata" if veri.get("hata") else "dolu", veri)
                self.onizleme_veri = None if veri.get("hata") else veri
                yeni_bilgi = None if veri.get("hata") else veri.get("bilgi")
                if yeni_bilgi is not self.onizleme_bilgi:  # kapak gelince tekrar hesaplama
                    self.onizleme_bilgi = yeni_bilgi
                    self._boyutlari_hesapla()
        elif tur == "baslik":
            oge = next((o for o in self.sira if o["id"] == veri["id"]), None)
            if oge is not None and not oge["baslik"]:
                oge["baslik"] = veri["baslik"]
                self._sira_degisti()
        elif tur == "boyutlar":
            if veri["no"] == self.onizleme_no and self.onizleme_bilgi:
                self._kalite_yazilarini_ayarla(veri["boyutlar"], veri["en"])
        elif tur == "son":
            self._son_ekle(**veri)
            self.son_yol = veri.get("yol")
            self._bitti_haber_ver(veri)
        elif tur == "oran":
            if self.indiriyor:
                self._aktif_ilerleme(oran=veri)
        elif tur == "dugme":
            self._aktif_ilerleme(veri["yazi"], veri.get("oran"))
        elif tur == "hazir":
            self.hazir = True
            self.indir_btn.ayarla("hazir", "İndir")
            self._sira_ilerlet()  # kapanırken sırada kalanlar varsa devam
            if self.link.get().strip() and not self.smoke:  # hazırlanırken yapıştırılmış link
                self._onizleme_baslat()
            self._pano_kontrol()
            if self.smoke and self.smoke[2] in ("guncelle", "kart"):
                pass  # _hazirla sürüm kontrolünden sonra kendisi devam eder
            elif self.smoke:
                self.link.insert(0, self.smoke[0])
                self.klasor = self.smoke[1]
                # biçim "video:1080:h264" gibi verilebilir (test: kalite ve uyumlu seçimi)
                parcalar = self.smoke[2].split(":")
                self.bicim.set(parcalar[0])
                if len(parcalar) > 1 and f"{parcalar[1]}p" in KALITELER:
                    self.kalite.set(f"{parcalar[1]}p")
                self.uyumlu.set("h264" in parcalar)
                self.indir()
        elif tur == "bitti":
            self.indiriyor = False
            self.iptal_btn.configure(state="disabled")
            veri = veri or {}
            oge = next((o for o in self.sira if o["id"] == veri.get("id")), None)
            if oge is not None:
                if veri.get("basarili"):
                    self.sira = [o for o in self.sira if o is not oge]  # "son indirilenler"e geçti
                else:
                    oge.update(durum="iptal" if veri.get("iptal") else "hata", hata=veri.get("hata", ""))
            self.aktif = None
            self.son_basarili = bool(veri.get("basarili"))
            self._sira_degisti()
            if self.smoke and not any(o["durum"] == "sirada" for o in self.sira):
                self.destroy()
                return "dur"
            if any(o["durum"] == "sirada" for o in self.sira):
                self._sira_ilerlet()
            elif self.son_basarili and self.link.get().strip() in ("", oge["url"] if oge else ""):
                # kutuda yeni bir link yoksa: "Bitti · Klasörde göster"
                self.indir_btn.ayarla("bitti", "Bitti · Klasörde göster", 1)
            else:
                self.indir_btn.ayarla("hazir", "İndir", 0)
                self._ana_dugme_guncelle()
        elif tur == "yeni_surum":
            notlar = veri["notlar"] or ["Hata düzeltmeleri ve iyileştirmeler."]
            self._bildirim(f"Yeni sürüm hazır: {veri['etiket']}",
                           "\n".join("• " + n for n in notlar),
                           [("Sonra", self._bildirimi_kapat, False),  # sonraki açılışta tekrar sorar
                            ("Güncelle", self._program_guncelle, True)])
        elif tur == "kurulum_bildir":
            self._bildirim("Kurulum tamam",
                           "Masaüstüne ve Başlat menüsüne kısayol eklendi.\n"
                           "İndirdiğin exe dosyasını artık silebilirsin.",
                           [("Tamam", self._bildirimi_kapat, True)], tur="kurulum")
        elif tur == "kart_kontrol":  # test: kart gerçekten ekranda mı?
            self.update()
            gorunur = bool(self.kart) and self.kart.winfo_ismapped()
            self._gonder("kayit", f"KART GORUNUR: {gorunur}")
            self.after(1500, self.destroy)  # ekran görüntüsü için kısa süre açık kalsın
            return "dur"
        elif tur == "kapat":
            self.destroy()
            return "dur"

    def _gonder(self, tur, veri=None):
        self.olaylar.put((tur, veri))
        if self.smoke_kayit and tur in ("kayit", "durum", "hazir", "bitti"):
            with open(self.smoke_kayit, "a", encoding="utf-8") as f:
                f.write(f"[{tur}] {veri or ''}\n")

    # ---- sol alt bildirim kartı
    def _bildirim(self, baslik: str, metin: str, dugmeler: list, tur: str = "guncelleme", sure: int = 0):
        """Sol alt köşede bir kez kayarak beliren kart. dugmeler: (yazı, komut, ana_düğme_mi).
        sure verilirse (ms) kart o kadar sonra kendiliğinden kapanır."""
        self._bildirimi_kapat()
        kart = ctk.CTkFrame(self, corner_radius=KOSE, border_width=1,
                            fg_color=RENK["yuzey2"], border_color=RENK["cizgi"])
        # Sabit genişlik: CustomTkinter place(width=…) kabul etmez (v1.0.2–1.0.3 hatası);
        # başlık etiketine verilen genişlik kartın en az bu kadar geniş olmasını sağlar.
        self._etiket(kart, baslik, width=300, font=self._yazi(14, kalin=True)).pack(fill="x", padx=16, pady=(14, 4))
        self._etiket(kart, metin, "soluk", justify="left", wraplength=290,
                     font=self._yazi(12)).pack(fill="x", padx=16)
        satir = ctk.CTkFrame(kart, fg_color="transparent")
        satir.pack(fill="x", padx=16, pady=(12, 14))
        for yazi, komut, ana in reversed(dugmeler):
            if ana:
                d = ctk.CTkButton(satir, text=yazi, width=90, height=30, command=komut, corner_radius=KOSE,
                                  fg_color=RENK["vurgu"], hover_color=RENK["vurgu_koyu"], text_color="#FFFFFF",
                                  font=self._yazi(12, kalin=True))
            else:
                d = self._sade_dugme(satir, yazi, komut, 90, 30)
            d.pack(side="right", padx=(6, 0))
        self.kart = kart
        self.kart_tur = tur
        if sure:
            self.after(sure, lambda: self._bildirimi_kapat() if self.kart is kart else None)
        # Aşağıdan yukarı tek seferlik kayma (yavaşlayarak durur)
        adim_sayisi, baslangic, bitis = 14, 140, -16
        def kaydir(i=0):
            if self.kart is not kart:
                return
            t = i / adim_sayisi
            y = baslangic + (bitis - baslangic) * (1 - (1 - t) ** 3)
            kart.place(x=16, rely=1.0, y=y, anchor="sw")
            if i < adim_sayisi:
                self.after(16, kaydir, i + 1)
        kaydir()

    def _bitti_haber_ver(self, veri: dict):
        """İndirme bitti: kart (güncelleme kartı açıksa onu kapatmaz), ses, pencere
        arkadaysa Windows bildirimi ve görev çubuğunda yanıp sönme."""
        yol = veri.get("yol")
        dosya_mi = bool(yol) and Path(yol).is_file()
        if self.kart_tur != "guncelleme":
            dugmeler = ([("Klasörde göster", lambda: self._dosyayi_goster(yol), False),
                         ("Oynat", lambda: self._oynat(yol), True)] if dosya_mi
                        else [("Klasörü aç", lambda: self._dosyayi_goster(yol), True)])
            self._bildirim("İndirildi", f"{kisalt(veri.get('ad', ''), 70)}\n{veri.get('ayrinti', '')}",
                           dugmeler, tur="bitti", sure=10000)
        if self.smoke:
            return
        if self.ayar.get("ses", True):
            try:
                import winsound
                winsound.MessageBeep(0x40)  # MB_ICONASTERISK: Windows'un bildirim sesi
            except Exception:
                pass
        try:
            import ctypes
            arkada = ctypes.windll.user32.GetForegroundWindow() != pencere_tutamaci(self)
        except Exception:
            arkada = False
        if arkada:
            ikon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "simge.ico"
            windows_bildirimi(self, "İndirme bitti", kisalt(veri.get("ad", ""), 120), ikon)
            gorev_cubugunu_yak(self)

    def _oynat(self, yol):
        self._bildirimi_kapat()
        try:
            os.startfile(yol)
        except Exception:
            self._dosyayi_goster(yol)

    def _bildirimi_kapat(self):
        if self.kart:
            self.kart.destroy()
            self.kart = None
            self.kart_tur = None

    def _oran_gonder(self, metin):
        def f(oran):
            self._gonder("oran", oran)
            self._gonder("durum", f"{metin} %{oran * 100:.0f}")
        return f

    # ---- açılış hazırlığı
    def _hazirla(self):
        ARAC_KLASORU.mkdir(parents=True, exist_ok=True)
        self._eski_exe_sil()
        if self.kuruldu:
            self._gonder("kayit", f"Program kuruldu: {KURULUM_KLASORU}")
            self._gonder("kurulum_bildir")
            self.ayar["kisayol_kontrol"] = True
            ayar_yaz(self.ayar)
        elif DONDURULMUS and not self.smoke and not self.ayar.get("kisayol_kontrol"):
            # Kurulu exe ilk kez açılıyor (ör. eski sürümden güncellendi): eksik kısayolları ekle
            if kisayollari_olustur(Path(sys.executable)):
                self._gonder("kayit", "Masaüstüne ve Başlat menüsüne kısayol eklendi.")
            self.ayar["kisayol_kontrol"] = True
            ayar_yaz(self.ayar)
        self._araclari_kur()
        if not self._ytdlp_hazirla():
            return
        self._gonder("oran", 0)
        self._gonder("durum", "Hazır. Linki yapıştırıp İndir'e bas.")
        self._gonder("hazir")
        if kurulu_kopya_mi():  # her açılışta sürüm/boyut güncel kalsın (güncellemeden sonra da)
            try:
                if kaldirma_kaydi_yaz(Path(sys.executable)):
                    self._gonder("kayit", "Program ekle veya kaldır listesine eklendi.")
            except Exception as e:
                self._gonder("kayit", f"Kaldırma kaydı yazılamadı: {e}")
        self._program_surum_kontrol()
        if self.smoke and self.smoke[2] == "kart":  # test: kart animasyonu bitsin, sonra kontrol et
            import time
            time.sleep(2)
            self._gonder("kart_kontrol")
        if self.smoke and self.smoke[2] == "guncelle":  # test: güncellemeyi düğmesiz dene
            if self.yeni_surum and DONDURULMUS:
                self._program_guncelle_is()
            else:
                self._gonder("kayit", "Güncellenecek yeni sürüm yok.")
                self._gonder("bitti")

    def _araclari_kur(self):
        for ad, exeler in (("ffmpeg", ["ffmpeg.exe", "ffprobe.exe"]), ("deno", ["deno.exe"])):
            yol = arac_bul(ad)
            if not yol:
                self._gonder("kayit", f"{ad} bulunamadı, bir kereliğine indiriliyor…")
                zip_yolu = ARAC_KLASORU / f"{ad}.zip"
                try:
                    dosya_indir(KAYNAK[ad], zip_yolu, self._oran_gonder(f"{ad} indiriliyor (ilk açılış)…"))
                    self._gonder("durum", f"{ad} çıkarılıyor…")
                    zipten_cikar(zip_yolu, exeler, ARAC_KLASORU)
                    yol = arac_bul(ad)
                    self._gonder("kayit", f"{ad} kuruldu.")
                except Exception as e:
                    self._gonder("kayit", f"UYARI: {ad} indirilemedi: {e}")
                finally:
                    zip_yolu.unlink(missing_ok=True)
            self.araclar[ad] = yol
            if yol:  # yt-dlp deno'yu PATH'te arar
                klasor = str(Path(yol).parent)
                if klasor not in os.environ["PATH"]:
                    os.environ["PATH"] = klasor + os.pathsep + os.environ["PATH"]
        if not self.araclar.get("ffmpeg"):
            self._gonder("kayit", "UYARI: ffmpeg yok – en yüksek kalite birleştirilemez.")
        if not self.araclar.get("deno"):
            self._gonder("kayit", "UYARI: deno yok – YouTube bazı kaliteleri vermeyebilir.")

    def _ytdlp_hazirla(self) -> bool:
        zip_yolu = ARAC_KLASORU / "yt-dlp.zip"
        surum_dosyasi = ARAC_KLASORU / "yt-dlp.surum"
        mevcut = surum_dosyasi.read_text().strip() if surum_dosyasi.exists() and zip_yolu.exists() else None

        self._gonder("durum", "yt-dlp güncellemesi kontrol ediliyor…")
        son = github_son_surum("yt-dlp/yt-dlp")
        son_etiket = son.get("tag_name") if son else None
        if son_etiket and son_etiket != mevcut:
            try:
                dosya_indir(KAYNAK["yt-dlp"], zip_yolu, self._oran_gonder("yt-dlp indiriliyor…"))
                surum_dosyasi.write_text(son_etiket)
                mevcut = son_etiket
            except Exception as e:
                self._gonder("kayit", f"yt-dlp güncellenemedi (internet?): {e}")

        if zip_yolu.exists():
            sys.path.insert(0, str(zip_yolu))  # yüklü olan yerine bu kullanılsın
        try:
            import yt_dlp
            kaynak = "güncel tek dosya" if zip_yolu.exists() else "bilgisayardaki kurulum"
            self._gonder("kayit", f"Program {SURUM} ({KOD_KAYNAGI} kod, çekirdek {CEKIRDEK}) · "
                                  f"yt-dlp {yt_dlp.version.__version__} ({kaynak})")
            return True
        except Exception as e:
            self._gonder("kayit", f"HATA: yt-dlp yüklenemedi: {e}")
            self._gonder("durum", "yt-dlp yok – internet bağlantısını kontrol edip programı yeniden aç.")
            if self.smoke:
                self._gonder("bitti")
            return False

    # ---- programın kendi güncellemesi
    def _eski_exe_sil(self):
        if DONDURULMUS:
            Path(sys.executable + ".old").unlink(missing_ok=True)

    def _program_surum_kontrol(self):
        """Yeni sürüm var mı? İki tür güncelleme var:
        - kod: sadece program.py iner (exe aynı kalır; Defender'a yeni exe gitmez),
        - exe: yeni sürüm bu exe'de olmayan bir şey istiyorsa (çekirdek) exe değişir."""
        son = github_son_surum(REPO)
        etiket = (son or {}).get("tag_name", "")
        if not son or surum_sayi(etiket) <= surum_sayi(SURUM):
            return
        varliklar = {a["name"]: a["browser_download_url"] for a in son.get("assets", [])}
        yeni = {"etiket": etiket, "notlar": surum_notlari(son.get("body", ""))}
        if CEKIRDEK and "program.py" in varliklar and "program.json" in varliklar:
            try:
                with http_istek(varliklar["program.json"], 15) as r:
                    bilgi = json.load(r)
                if bilgi.get("surum") == etiket.lstrip("v") and int(bilgi.get("cekirdek", 999)) <= CEKIRDEK:
                    if BASLATICI and BASLATICI.bozuk_surum() == bilgi["surum"]:
                        return  # bu sürüm bu bilgisayarda açılamadı; bir sonrakini bekle
                    yeni.update(tur="kod", url=varliklar["program.py"], bilgi=bilgi)
            except Exception as e:
                self._gonder("kayit", f"Sürüm bilgisi okunamadı: {e}")
        if "tur" not in yeni:
            if EXE_ADI not in varliklar:
                return
            yeni.update(tur="exe", url=varliklar[EXE_ADI])
        self.yeni_surum = yeni
        if self.kuruldu and yeni["tur"] == "kod" and not self.smoke:
            # Az önce kuruldu (exe GitHub'dan yeni indirildi ama içindeki kod eski olabilir):
            # son kodu sessizce al, bir sonraki açılışta devreye girer. Kart çıkmaz.
            self._gonder("kayit", f"Kurulumla birlikte son sürüm ({etiket}) alınıyor…")
            self._kod_guncelle_is(yeniden_ac=False)
            return
        self._gonder("kayit", f"Yeni sürüm var: {son['tag_name']} (şu an {SURUM}).")
        self._gonder("yeni_surum", self.yeni_surum)

    def _program_guncelle(self):
        if not self.yeni_surum:
            return
        if self.indiriyor:
            self._durum_yaz("Önce indirmenin bitmesini bekle, sonra güncelle.")
            return
        self._bildirimi_kapat()
        if not DONDURULMUS:
            self._yaz("Güncelleme sadece exe sürümünde çalışır (şu an Python ile açık).")
            return
        self.indir_btn.ayarla("pasif", "Güncelleniyor…")
        threading.Thread(target=self._program_guncelle_is, daemon=True).start()

    def _program_guncelle_is(self):
        if self.yeni_surum.get("tur") == "kod":
            self._kod_guncelle_is()
            return
        exe = Path(sys.executable)
        yeni = exe.with_name(exe.name + ".new")
        eski = exe.with_name(exe.name + ".old")
        try:
            dosya_indir(self.yeni_surum["url"], yeni, self._oran_gonder("Yeni sürüm indiriliyor…"))
            # Windows çalışan exe'nin üzerine yazdırmaz ama adını değiştirtir:
            eski.unlink(missing_ok=True)
            os.replace(exe, eski)
            os.replace(yeni, exe)
            bagimsiz_baslat(exe)
            self._gonder("kapat")
        except Exception as e:
            if not exe.exists() and eski.exists():
                os.replace(eski, exe)  # yarıda kaldıysa eskisini geri koy
            self._gonder("kayit", f"Güncelleme başarısız: {e}")
            self._gonder("durum", "Güncelleme yapılamadı – GitHub'dan elle indirebilirsin.")
            self._gonder("bitti")  # İNDİR düğmesi tekrar kullanılabilsin

    def _kod_guncelle_is(self, yeniden_ac: bool = True):
        """Sadece program kodunu günceller: indir → sha256 ve sözdizimi kontrolü → yerine koy →
        yeniden aç. Yeni kod açılamazsa açıcı onu bozuk işaretler ve exe'deki koda döner."""
        import hashlib
        klasor = ARAC_KLASORU / "kod"
        yeni = klasor / "program.py.new"
        bilgi = self.yeni_surum["bilgi"]
        try:
            klasor.mkdir(parents=True, exist_ok=True)
            dosya_indir(self.yeni_surum["url"], yeni, self._oran_gonder("Yeni sürüm indiriliyor…"))
            veri = yeni.read_bytes()
            if hashlib.sha256(veri).hexdigest() != bilgi.get("sha256"):
                raise ValueError("indirilen dosya bozuk (sha256 tutmuyor)")
            compile(veri, "program.py", "exec")  # sözdizimi hatası varsa yerine koyma
            os.replace(yeni, klasor / "program.py")
            (klasor / "program.json").write_text(json.dumps(bilgi, ensure_ascii=False), encoding="utf-8")
            if BASLATICI and BASLATICI.bozuk_surum() == bilgi["surum"]:
                (klasor / "bozuk.txt").unlink(missing_ok=True)
            if not yeniden_ac:
                self._gonder("kayit", f"Son sürüm alındı ({bilgi['surum']}), bir sonraki açılışta geçerli.")
                return
            bagimsiz_baslat(Path(sys.executable))
            self._gonder("kapat")
        except Exception as e:
            yeni.unlink(missing_ok=True)
            if not yeniden_ac:
                self._gonder("kayit", f"Son sürüm alınamadı: {e}")
                return
            self._gonder("kayit", f"Güncelleme başarısız: {e}")
            self._gonder("durum", "Güncelleme yapılamadı – GitHub'dan elle indirebilirsin.")
            self._gonder("bitti")

    # ---- indirme
    def indir(self):
        """Linki o anki seçimlerle sıraya ekler; bir şey inmiyorsa hemen başlar."""
        url = self.link.get().strip()
        if not self.hazir:
            return
        if not link_mi(url):
            self._durum_yaz("Geçerli bir link yapıştır (http… ile başlamalı).")
            return
        if any(o["url"] == url and o["durum"] in ("sirada", "iniyor") for o in self.sira):
            self._durum_yaz("Bu link zaten sırada.")
            return
        self.ayar.update(bicim=self.bicim.get(), kalite=self.kalite.get(), uyumlu=self.uyumlu.get())
        if not self.smoke:  # testler gerçek ayarları değiştirmesin
            ayar_yaz(self.ayar)
        eski = next((o for o in self.sira if o["url"] == url and o["durum"] in ("hata", "iptal")), None)
        if eski is not None:  # aynı link hata/iptal satırında duruyor: o satır o anki seçimlerle yeniden
            eski.update(bicim=self.bicim.get(), kalite=self.kalite.get(), uyumlu=self.uyumlu.get(),
                        liste=self.liste.get(), klasor=self.klasor)
            self._tekrar_dene(eski)
            self._ana_dugme_guncelle()
            return
        onizleme = self.onizleme_veri if self.onizleme_anahtar and self.onizleme_anahtar[0] == url else None
        oge = self._siraya_koy({"url": url, "bicim": self.bicim.get(), "kalite": self.kalite.get(),
                          "uyumlu": self.uyumlu.get(), "liste": self.liste.get(), "klasor": self.klasor,
                          "baslik": (onizleme or {}).get("baslik", "")})
        if not oge["baslik"] and not self.smoke:  # önizlemesi beklenmeden eklendi: başlığı arkada al
            threading.Thread(target=self._baslik_al, args=(oge["id"], url, oge["liste"]), daemon=True).start()
        if self.indiriyor:  # başka bir şey iniyordu: kutu boşalsın, sıradaki link yapıştırılabilsin
            self.link.delete(0, "end")
            self.onizleme_anahtar = None
            self._onizleme_goster("bos")
            self._durum_yaz("Sıraya eklendi.")
        self._sira_degisti()
        self._sira_ilerlet()
        self._ana_dugme_guncelle()

    def _secenekler(self, bicim: str, liste: bool, klasor: str, kalite: str = "En yüksek",
                    uyumlu: bool = False) -> dict:
        if liste:
            sablon = "%(playlist_title)s/%(playlist_index)03d - %(title)s.%(ext)s"
        else:
            sablon = "%(title)s [%(height)sp].%(ext)s" if bicim == "video" else "%(title)s.%(ext)s"

        uygulama = self

        class Gunluk:  # yt-dlp mesajlarını kayıt kutusuna yönlendirir
            def debug(self, m):
                if m.startswith("[download] Destination") or m.startswith("[Merger]"):
                    uygulama._gonder("kayit", m)

            def info(self, m):
                pass

            def warning(self, m):
                uygulama._gonder("kayit", "Uyarı: " + m)

            def error(self, m):
                uygulama._gonder("kayit", m)

        s = {
            "paths": {"home": klasor},
            "outtmpl": sablon,
            "noplaylist": not liste,
            "ignoreerrors": "only_download" if liste else False,
            "windowsfilenames": True,
            "progress_hooks": [self._ilerleme],
            "postprocessor_hooks": [self._islem],
            "logger": Gunluk(),
            "noprogress": True,
        }
        if self.araclar.get("ffmpeg"):
            s["ffmpeg_location"] = str(Path(self.araclar["ffmpeg"]).parent)

        if bicim == "video":
            # En iyi görüntü + en iyi ses. Ses olarak AAC (m4a) tercih edilir ki
            # MP4 her oynatıcıda sesli açılsın; yoksa herhangi en iyi ses.
            s["format"] = "bv*+ba[ext=m4a]/bv*+ba/b"
            s["merge_output_format"] = "mp4"
            # "En iyi"nin ne demek olduğunu sıralama belirler. Formatları silmez, öncelik verir:
            # - vcodec:h264 → önce H.264 olanlar (her cihazda açılır; YouTube'da en fazla 1080p)
            # - res:1080   → 1080p'yi aşmayan en büyüğü; yoksa en küçüğü. "res" kısa kenardır,
            #                dikey videolar (Shorts) da doğru ölçülür.
            sirala = []
            if uyumlu:
                sirala.append("vcodec:h264")
            if kalite.endswith("p"):
                sirala.append(f"res:{kalite[:-1]}")
            if sirala:
                s["format_sort"] = sirala
        else:
            s["format"] = "ba/b"
            s["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "0"},
                {"key": "FFmpegMetadata"},
            ]
        return s

    def _ilerleme(self, d):
        if self.iptal_istendi:
            raise Iptal()
        if d["status"] == "downloading":
            aktif = self.aktif
            if aktif is not None and not aktif.get("baslik") and d.get("info_dict", {}).get("title"):
                if not aktif.get("baslik_gitti"):  # olay bir kez gönderilsin
                    aktif["baslik_gitti"] = True
                    self._gonder("baslik", {"id": aktif["id"], "baslik": d["info_dict"]["title"]})
            toplam = d.get("total_bytes") or d.get("total_bytes_estimate")
            inen = d.get("downloaded_bytes", 0)
            bilgi = d.get("info_dict", {})
            parca = "görüntü" if bilgi.get("vcodec", "none") != "none" else "ses"
            kalite = f"{bilgi['height']}p" if bilgi.get("height") else bilgi.get("format_note", "")
            hiz = boyut_yaz(d.get("speed")) + "/s" if d.get("speed") else ""
            oran = inen / toplam if toplam else None
            yuzde = f"%{oran * 100:.0f}" if toplam else boyut_yaz(inen)
            dugme = " · ".join(x for x in (parca.capitalize(), yuzde, hiz, kalan_sure_yaz(d.get("eta"))) if x)
            self._gonder("dugme", {"yazi": dugme, "oran": oran})
            self._gonder("durum", f"İndiriliyor ({parca} {kalite}) {yuzde} · {boyut_yaz(toplam)} · {hiz}")
        elif d["status"] == "finished":
            self._gonder("oran", 1)

    def _islem(self, d):
        if d["status"] == "finished" and d.get("info_dict", {}).get("filepath"):
            self.son_dosya = d["info_dict"]["filepath"]
        if d["status"] == "started":
            ad = {"Merger": "Görüntü ve ses birleştiriliyor…",
                  "ExtractAudio": "MP3'e dönüştürülüyor…",
                  "FFmpegExtractAudio": "MP3'e dönüştürülüyor…"}.get(d.get("postprocessor"))
            if ad:  # dosya taşıma gibi küçük adımlarda durum satırı değişmesin
                self._gonder("durum", ad)
                self._gonder("dugme", {"yazi": ad.rstrip("…"), "oran": 1})

    def _indir_is(self, oge: dict):
        import yt_dlp
        url, bicim, liste, klasor = oge["url"], oge["bicim"], oge["liste"], oge["klasor"]
        basarili, iptal, hata = False, False, ""
        try:
            with yt_dlp.YoutubeDL(self._secenekler(bicim, liste, klasor, oge["kalite"], oge["uyumlu"])) as ydl:
                bilgi = ydl.extract_info(url, download=True)
            if bilgi and bilgi.get("_type") == "playlist":
                adet = len([e for e in bilgi.get("entries") or [] if e])
                self._gonder("kayit", f"✓ Liste bitti: {bilgi.get('title')} ({adet} öğe)")
                klasor_yolu = str(Path(self.son_dosya).parent) if self.son_dosya else None
                self._gonder("son", {"ad": bilgi.get("title") or "Oynatma listesi",
                                     "ayrinti": f"Liste · {adet} öğe", "yol": klasor_yolu})
            elif bilgi:
                if bicim == "video":
                    ayrinti = " · ".join(x for x in (
                        # kısa kenar: dikey video 1080×1920 ise "1080p" yazılsın
                        f"{min(bilgi.get('width') or bilgi['height'], bilgi['height'])}p" if bilgi.get("height") else "",
                        kodek_adi(bilgi.get("vcodec"))) if x)
                else:
                    ayrinti = "MP3"
                self._gonder("kayit", f"✓ İndirildi: {bilgi.get('title')} ({ayrinti})")
                yol = self.son_dosya or (bilgi.get("requested_downloads") or [{}])[0].get("filepath")
                self._gonder("son", {"ad": bilgi.get("title") or "Video", "ayrinti": ayrinti, "yol": yol})
            basarili = bool(bilgi)
            self._gonder("durum", "Tamamlandı.")
        except Iptal:
            iptal = True
            self._gonder("durum", "İptal edildi.")
            self._gonder("kayit", "İndirme iptal edildi (yarım dosyalar klasörde .part olarak kalabilir).")
        except Exception as e:
            if "Iptal" in repr(e):
                iptal = True
                self._gonder("durum", "İptal edildi.")
            else:
                import re
                # "ERROR: [youtube] abc123: Video unavailable" → "Video unavailable"
                hata = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*[^:\s]+:\s*)?", "", str(e)).strip()
                self._gonder("durum", "Hata oluştu – ayrıntı için 'Ayrıntılar'a bak.")
                self._gonder("kayit", f"HATA: {e}")
        finally:
            iptal = iptal or self.iptal_istendi
            self._gonder("bitti", {"id": oge["id"], "basarili": basarili and not iptal, "iptal": iptal,
                                   "hata": hata})


def main():
    if "--kaldir" in sys.argv:
        kaldir()
        return
    if "--smoke" in sys.argv:
        i = sys.argv.index("--smoke")
        uygulama = Uygulama(smoke=sys.argv[i + 1:i + 5])
        if uygulama.smoke[2] != "kart":  # kart testinde pencere görünür olmalı
            uygulama.withdraw()
    else:
        if DONDURULMUS and "--kuruldu" not in sys.argv and kendini_kur():
            return  # kurulu kopya açıldı, bu kopya kapanır
        uygulama = Uygulama(kuruldu="--kuruldu" in sys.argv)
    if BASLATICI:  # pencere kuruldu: açıcıya "bu kod sağlam açıldı" de
        BASLATICI.acilis_tamam()
    uygulama.mainloop()


if __name__ == "__main__":
    main()
