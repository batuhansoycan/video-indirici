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

SURUM = os.environ.get("VIDEO_INDIRICI_SURUM") or "1.0.6"  # ortam değişkeni sadece test için
REPO = "batuhansoycan/video-indirici"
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
        with http_istek(f"https://api.github.com/repos/{repo}/releases/latest", 10) as r:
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
    ve biz kapanınca bozulur (PyInstaller ≥6.9 kuralı)."""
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
            return f"{b:.1f} {birim}"
        b /= 1024
    return f"{b:.1f} TB"


class Iptal(Exception):
    pass


# ---------------------------------------------------------------- uygulama

class Uygulama(ctk.CTk):
    def __init__(self, smoke: list | None = None, kuruldu: bool = False):
        super().__init__()
        self.kuruldu = kuruldu  # kendini_kur() az önce kurup bizi açtıysa
        self.kart = None  # sol alttaki bildirim kartı
        # Test modu: --smoke <link> <klasör> <bicim> <kayıt dosyası> → pencere gizli, indir, kapan
        self.smoke = smoke
        self.smoke_kayit = smoke[3] if smoke else None
        ctk.set_appearance_mode("system")
        self.title(f"{APP_ADI} {SURUM}")
        self.geometry("640x540")
        self.minsize(600, 510)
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

        self._arayuz_kur()
        self.after(100, self._olaylari_isle)
        threading.Thread(target=self._hazirla, daemon=True).start()

    # ---- arayüz
    def _arayuz_kur(self):
        p = {"padx": 18}
        ust = ctk.CTkFrame(self, fg_color="transparent")
        ust.pack(fill="x", pady=(16, 8), **p)
        ctk.CTkLabel(ust, text=APP_ADI, font=ctk.CTkFont(size=20, weight="bold")).pack(side="left")

        satir = ctk.CTkFrame(self, fg_color="transparent")
        satir.pack(fill="x", **p)
        self.link = ctk.CTkEntry(satir, placeholder_text="Video veya oynatma listesi linkini yapıştır")
        self.link.pack(side="left", fill="x", expand=True)
        self.link.bind("<Return>", lambda e: self.indir())
        ctk.CTkButton(satir, text="Yapıştır", width=80, command=self._yapistir).pack(side="left", padx=(8, 0))

        secim = ctk.CTkFrame(self, fg_color="transparent")
        secim.pack(fill="x", pady=(14, 0), **p)
        self.bicim = ctk.StringVar(value=self.ayar.get("bicim", "video"))
        ctk.CTkRadioButton(secim, text="Video (MP4)", variable=self.bicim, value="video",
                           command=self._kalite_durumu).pack(anchor="w")
        # Kalite satırı: sadece video seçiliyken kullanılabilir
        ks = ctk.CTkFrame(secim, fg_color="transparent")
        ks.pack(anchor="w", padx=(28, 0), pady=(6, 0))
        ctk.CTkLabel(ks, text="Kalite:").pack(side="left")
        kalite = self.ayar.get("kalite", KALITELER[0])
        self.kalite = ctk.StringVar(value=kalite if kalite in KALITELER else KALITELER[0])
        self.kalite_menu = ctk.CTkOptionMenu(ks, values=KALITELER, variable=self.kalite, width=110)
        self.kalite_menu.pack(side="left", padx=(8, 14))
        self.uyumlu = ctk.BooleanVar(value=bool(self.ayar.get("uyumlu", False)))
        self.uyumlu_kutu = ctk.CTkCheckBox(ks, text="Uyumlu (H.264): her cihazda açılır, en fazla 1080p",
                                           variable=self.uyumlu)
        self.uyumlu_kutu.pack(side="left")
        ctk.CTkRadioButton(secim, text="Sadece ses (MP3)", variable=self.bicim, value="ses",
                           command=self._kalite_durumu).pack(anchor="w", pady=(8, 0))
        self.liste = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(secim, text="Link bir oynatma listesindeyse listenin tamamını indir", variable=self.liste).pack(anchor="w", pady=(10, 0))

        kl = ctk.CTkFrame(self, fg_color="transparent")
        kl.pack(fill="x", pady=(14, 0), **p)
        ctk.CTkLabel(kl, text="Klasör:").pack(side="left")
        self.klasor_etiket = ctk.CTkLabel(kl, text=self.klasor, anchor="w")
        self.klasor_etiket.pack(side="left", fill="x", expand=True, padx=8)
        ctk.CTkButton(kl, text="Aç", width=50, command=self._klasoru_ac).pack(side="right")
        ctk.CTkButton(kl, text="Değiştir", width=80, command=self._klasor_sec).pack(side="right", padx=(0, 6))

        dugmeler = ctk.CTkFrame(self, fg_color="transparent")
        dugmeler.pack(fill="x", pady=(16, 0), **p)
        self.indir_btn = ctk.CTkButton(dugmeler, text="Hazırlanıyor…", height=40, state="disabled",
                                       font=ctk.CTkFont(size=15, weight="bold"), command=self.indir)
        self.indir_btn.pack(side="left", fill="x", expand=True)
        self.iptal_btn = ctk.CTkButton(dugmeler, text="İptal", width=80, height=40, state="disabled",
                                       fg_color="gray40", hover_color="gray30", command=self._iptal)
        self.iptal_btn.pack(side="left", padx=(8, 0))

        self.cubuk = ctk.CTkProgressBar(self)
        self.cubuk.set(0)
        self.cubuk.pack(fill="x", pady=(14, 4), **p)
        self.durum = ctk.CTkLabel(self, text="", anchor="w")
        self.durum.pack(fill="x", **p)

        self.kayit = ctk.CTkTextbox(self, height=90, font=ctk.CTkFont(size=12))
        self.kayit.pack(fill="both", expand=True, pady=(6, 16), **p)
        self.kayit.configure(state="disabled")
        self._kalite_durumu()

    def _kalite_durumu(self):
        durum = "normal" if self.bicim.get() == "video" else "disabled"
        self.kalite_menu.configure(state=durum)
        self.uyumlu_kutu.configure(state=durum)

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
            self.klasor_etiket.configure(text=yeni)
            self.ayar["klasor"] = yeni
            ayar_yaz(self.ayar)

    def _klasoru_ac(self):
        Path(self.klasor).mkdir(parents=True, exist_ok=True)
        os.startfile(self.klasor)

    def _iptal(self):
        self.iptal_istendi = True
        self.durum.configure(text="İptal ediliyor…")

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
            self.durum.configure(text=veri)
        elif tur == "oran":
            self.cubuk.set(veri)
        elif tur == "hazir":
            self.hazir = True
            self.indir_btn.configure(text="İNDİR", state="normal")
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
            self.indir_btn.configure(text="İNDİR", state="normal")
            self.iptal_btn.configure(state="disabled")
            if self.smoke:
                self.destroy()
                return "dur"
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
                           [("Tamam", self._bildirimi_kapat, True)])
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
    def _bildirim(self, baslik: str, metin: str, dugmeler: list):
        """Sol alt köşede bir kez kayarak beliren kart. dugmeler: (yazı, komut, ana_düğme_mi)."""
        self._bildirimi_kapat()
        kart = ctk.CTkFrame(self, corner_radius=12, border_width=1,
                            fg_color=("gray97", "gray16"), border_color=("gray70", "gray32"))
        # Sabit genişlik: CustomTkinter place(width=…) kabul etmez (v1.0.2–1.0.3 hatası);
        # başlık etiketine verilen genişlik kartın en az bu kadar geniş olmasını sağlar.
        ctk.CTkLabel(kart, text=baslik, width=300, font=ctk.CTkFont(size=14, weight="bold"),
                     anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        ctk.CTkLabel(kart, text=metin, justify="left", anchor="w", wraplength=290,
                     font=ctk.CTkFont(size=12)).pack(fill="x", padx=14)
        satir = ctk.CTkFrame(kart, fg_color="transparent")
        satir.pack(fill="x", padx=14, pady=(10, 12))
        for yazi, komut, ana in reversed(dugmeler):
            renk = {} if ana else {"fg_color": "transparent", "border_width": 1,
                                   "text_color": ("gray20", "gray85"), "hover_color": ("gray85", "gray25")}
            ctk.CTkButton(satir, text=yazi, width=90, height=30, command=komut, **renk).pack(side="right", padx=(6, 0))
        self.kart = kart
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

    def _bildirimi_kapat(self):
        if self.kart:
            self.kart.destroy()
            self.kart = None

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
        self._gonder("durum", "Hazır. Linki yapıştırıp İNDİR'e bas.")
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
            self._gonder("kayit", f"Program {SURUM} · yt-dlp {yt_dlp.version.__version__} ({kaynak})")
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
        son = github_son_surum(REPO)
        if not son or surum_sayi(son.get("tag_name", "")) <= surum_sayi(SURUM):
            return
        varlik = next((a for a in son.get("assets", []) if a["name"] == EXE_ADI), None)
        if not varlik:
            return
        self.yeni_surum = {"etiket": son["tag_name"], "url": varlik["browser_download_url"],
                           "notlar": surum_notlari(son.get("body", ""))}
        self._gonder("kayit", f"Yeni sürüm var: {son['tag_name']} (şu an {SURUM}).")
        self._gonder("yeni_surum", self.yeni_surum)

    def _program_guncelle(self):
        if not self.yeni_surum:
            return
        if self.indiriyor:
            self.durum.configure(text="Önce indirmenin bitmesini bekle, sonra güncelle.")
            return
        self._bildirimi_kapat()
        if not DONDURULMUS:
            self._yaz("Güncelleme sadece exe sürümünde çalışır (şu an Python ile açık).")
            return
        self.indir_btn.configure(state="disabled", text="Güncelleniyor…")
        threading.Thread(target=self._program_guncelle_is, daemon=True).start()

    def _program_guncelle_is(self):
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

    # ---- indirme
    def indir(self):
        url = self.link.get().strip()
        if not self.hazir or self.indiriyor:
            return
        if not url.startswith("http"):
            self.durum.configure(text="Geçerli bir link yapıştır (http… ile başlamalı).")
            return
        self.ayar.update(bicim=self.bicim.get(), kalite=self.kalite.get(), uyumlu=self.uyumlu.get())
        if not self.smoke:  # testler gerçek ayarları değiştirmesin
            ayar_yaz(self.ayar)
        self.indiriyor = True
        self.iptal_istendi = False
        self.indir_btn.configure(text="İndiriliyor…", state="disabled")
        self.iptal_btn.configure(state="normal")
        self.cubuk.set(0)
        threading.Thread(target=self._indir_is, args=(url, self.bicim.get(), self.liste.get(), self.klasor),
                         daemon=True).start()

    def _secenekler(self, bicim: str, liste: bool, klasor: str) -> dict:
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
            if self.uyumlu.get():
                sirala.append("vcodec:h264")
            if self.kalite.get().endswith("p"):
                sirala.append(f"res:{self.kalite.get()[:-1]}")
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
            toplam = d.get("total_bytes") or d.get("total_bytes_estimate")
            inen = d.get("downloaded_bytes", 0)
            bilgi = d.get("info_dict", {})
            parca = "görüntü" if bilgi.get("vcodec", "none") != "none" else "ses"
            kalite = f"{bilgi['height']}p" if bilgi.get("height") else bilgi.get("format_note", "")
            hiz = boyut_yaz(d.get("speed")) + "/s" if d.get("speed") else ""
            if toplam:
                self._gonder("oran", inen / toplam)
                yuzde = f"%{inen / toplam * 100:.0f}"
            else:
                yuzde = boyut_yaz(inen)
            self._gonder("durum", f"İndiriliyor ({parca} {kalite}) {yuzde} · {boyut_yaz(toplam)} · {hiz}")
        elif d["status"] == "finished":
            self._gonder("oran", 1)

    def _islem(self, d):
        if d["status"] == "started":
            ad = {"Merger": "Görüntü ve ses birleştiriliyor…",
                  "ExtractAudio": "MP3'e dönüştürülüyor…",
                  "FFmpegExtractAudio": "MP3'e dönüştürülüyor…"}.get(d.get("postprocessor"))
            if ad:  # dosya taşıma gibi küçük adımlarda durum satırı değişmesin
                self._gonder("durum", ad)

    def _indir_is(self, url, bicim, liste, klasor):
        import yt_dlp
        try:
            with yt_dlp.YoutubeDL(self._secenekler(bicim, liste, klasor)) as ydl:
                bilgi = ydl.extract_info(url, download=True)
            if bilgi and bilgi.get("_type") == "playlist":
                adet = len([e for e in bilgi.get("entries") or [] if e])
                self._gonder("kayit", f"✓ Liste bitti: {bilgi.get('title')} ({adet} öğe)")
            elif bilgi:
                if bicim == "video":
                    ayrinti = " · ".join(x for x in (
                        # kısa kenar: dikey video 1080×1920 ise "1080p" yazılsın
                        f"{min(bilgi.get('width') or bilgi['height'], bilgi['height'])}p" if bilgi.get("height") else "",
                        kodek_adi(bilgi.get("vcodec"))) if x)
                else:
                    ayrinti = "MP3"
                self._gonder("kayit", f"✓ İndirildi: {bilgi.get('title')} ({ayrinti})")
            self._gonder("durum", "Tamamlandı. Dosya klasörde – 'Aç' ile görebilirsin.")
        except Iptal:
            self._gonder("durum", "İptal edildi.")
            self._gonder("kayit", "İndirme iptal edildi (yarım dosyalar klasörde .part olarak kalabilir).")
        except Exception as e:
            if "Iptal" in repr(e):
                self._gonder("durum", "İptal edildi.")
            else:
                self._gonder("durum", "Hata oluştu – ayrıntı aşağıda.")
                self._gonder("kayit", f"HATA: {e}")
        finally:
            self._gonder("oran", 0 if self.iptal_istendi else 1)
            self._gonder("bitti")


if __name__ == "__main__":
    if "--kaldir" in sys.argv:
        kaldir()
        sys.exit(0)
    if "--smoke" in sys.argv:
        i = sys.argv.index("--smoke")
        uygulama = Uygulama(smoke=sys.argv[i + 1:i + 5])
        if uygulama.smoke[2] != "kart":  # kart testinde pencere görünür olmalı
            uygulama.withdraw()
    else:
        if DONDURULMUS and "--kuruldu" not in sys.argv and kendini_kur():
            sys.exit(0)  # kurulu kopya açıldı, bu kopya kapanır
        uygulama = Uygulama(kuruldu="--kuruldu" in sys.argv)
    uygulama.mainloop()
