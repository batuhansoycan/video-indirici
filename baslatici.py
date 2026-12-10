"""
Video İndirici açıcısı: exe'nin giriş noktası.

Neden var: her sürümde yeni bir exe yayınlanınca Windows Defender'ın yapay zekâsı onu
"ilk kez görülen, imzasız program" sayıp yanlışlıkla karantinaya alabiliyor (1.0.6 olayı,
Wacatac.B!ml). Bu yüzden exe sabit tutulur; programın asıl kodu (video_indirici.py) GitHub'dan
ayrı bir dosya (program.py) olarak iner ve buradan yüklenir. Exe yalnızca CEKIRDEK değişince
(yeni bir kütüphane gerekince) yeniden derlenir.

Açılış sırası:
  1. Kod klasöründe program.py + program.json var mı? Varsa şunlar tutmalı:
     - program.json'daki "cekirdek" bu exe'nin CEKIRDEK'inden büyük değil,
     - program.py'nin sha256'sı program.json'dakiyle aynı,
     - o sürüm "bozuk" işaretli değil,
     - sürümü exe'nin içindeki koddan yeni.
  2. Tutuyorsa indirilen kod çalışır, tutmuyorsa exe'nin içindeki (gömülü) kod.
  3. İndirilen kod pencereyi açamadan hata verirse o sürüm bozuk işaretlenir ve program
     gömülü kodla yeniden açılır. Önceki açılış pencereye ulaşamadan kesildiyse
     (deneniyor.txt kalmışsa) o sürüm de bozuk sayılır.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

CEKIRDEK = 1  # exe'nin sürümü. Exe'ye yeni bir kütüphane girince artır (yeni exe derlenir).

_ARAC = Path(os.environ.get("VIDEO_INDIRICI_ARAC",
                            Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VideoIndirici"))
KOD_KLASORU = _ARAC / "kod"
DENENIYOR = KOD_KLASORU / "deneniyor.txt"
BOZUK = KOD_KLASORU / "bozuk.txt"


def _surum(s: str) -> tuple:
    try:
        return tuple(int(x) for x in str(s).lstrip("v").split("."))
    except ValueError:
        return (0,)


def bozuk_surum() -> str:
    try:
        return BOZUK.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def bozuk_isaretle(surum: str) -> None:
    try:
        KOD_KLASORU.mkdir(parents=True, exist_ok=True)
        BOZUK.write_text(surum, encoding="utf-8")
    except OSError:
        pass


def _islem_canli(pid: int) -> bool:
    """Bu numaralı işlem hâlâ çalışıyor mu? (aynı anda açılan ikinci kopya ayrımı için)"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        tutamac = k32.OpenProcess(0x100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED
        if not tutamac:
            return False
        try:
            return k32.WaitForSingleObject(tutamac, 0) == 0x102  # WAIT_TIMEOUT: hâlâ çalışıyor
        finally:
            k32.CloseHandle(tutamac)
    except Exception:
        return False


def acilis_tamam() -> None:
    """Program penceresi kurulunca çağrılır: indirilen kod sağlam açıldı."""
    try:
        DENENIYOR.unlink(missing_ok=True)
    except OSError:
        pass


def indirilen_kod() -> tuple[Path, dict] | None:
    """Kullanılabilir indirilmiş kod varsa (dosya, bilgi) döner."""
    if DENENIYOR.exists():
        # İçinde iki satır var: sürüm ve işlem numarası. O işlem hâlâ açılıyorsa (program aynı
        # anda iki kez açıldı) dokunma; işlem bitmiş ama işaret kalmışsa açılış pencereye
        # ulaşamamıştır.
        try:
            satirlar = DENENIYOR.read_text(encoding="utf-8").split()
            pid = int(satirlar[1]) if len(satirlar) > 1 else 0
            if not (pid and _islem_canli(pid)):
                bozuk_isaretle(satirlar[0] if satirlar else "")
                DENENIYOR.unlink()
        except (OSError, ValueError):
            pass
    kod = KOD_KLASORU / "program.py"
    try:
        bilgi = json.loads((KOD_KLASORU / "program.json").read_text(encoding="utf-8"))
        veri = kod.read_bytes()
    except (OSError, ValueError):
        return None
    if not isinstance(bilgi, dict) or not bilgi.get("surum"):
        return None
    if int(bilgi.get("cekirdek", 999)) > CEKIRDEK:  # bu exe'de olmayan bir şey istiyor
        return None
    if bilgi["surum"] == bozuk_surum():
        return None
    if hashlib.sha256(veri).hexdigest() != bilgi.get("sha256"):
        return None
    return kod, bilgi


def _yeniden_ac() -> None:
    subprocess.Popen([sys.executable, *sys.argv[1:]], close_fds=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def main() -> None:
    import video_indirici as gomulu  # exe'nin içindeki kod (her zaman çalışır)
    program, kaynak = gomulu, "gömülü"
    secilen = indirilen_kod()
    if secilen and _surum(secilen[1]["surum"]) > _surum(gomulu.SURUM):
        surum = secilen[1]["surum"]
        try:
            KOD_KLASORU.mkdir(parents=True, exist_ok=True)
            DENENIYOR.write_text(surum + "\n" + str(os.getpid()), encoding="utf-8")
            # Exe'nin içindeki modül aynı adı taşıdığı için normal "import" hep onu bulur;
            # indirilen dosya doğrudan yolundan yüklenir.
            spec = importlib.util.spec_from_file_location("video_indirici", secilen[0])
            mod = importlib.util.module_from_spec(spec)
            sys.modules["video_indirici"] = mod
            spec.loader.exec_module(mod)
            program, kaynak = mod, "indirilen"
        except Exception:
            bozuk_isaretle(surum)
            acilis_tamam()
            sys.modules["video_indirici"] = gomulu
    program.CEKIRDEK = CEKIRDEK
    program.KOD_KAYNAGI = kaynak
    program.BASLATICI = sys.modules[__name__]
    try:
        program.main()
        acilis_tamam()  # pencere açılmadan düzgün biten yollar da (kurulum, kaldırma)
    except Exception:
        if kaynak == "indirilen" and DENENIYOR.exists():  # pencere açılamadan çöktü
            bozuk_isaretle(program.SURUM)
            acilis_tamam()
            _yeniden_ac()  # yeni açılış gömülü kodla
            return
        raise


if __name__ == "__main__":
    main()
