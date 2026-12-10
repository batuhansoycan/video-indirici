# PyInstaller yapılandırması — tek dosyalık VideoIndirici.exe üretir.
# Derleme:  pyinstaller VideoIndirici.spec
#
# Giriş noktası baslatici.py (açıcı). video_indirici.py exe'ye "gömülü kod" olarak girer;
# yeni sürümler bu dosyanın GitHub'dan inen kopyasıyla gelir, exe aynı kalır.
# Exe'ye yeni bir kütüphane eklersen baslatici.CEKIRDEK ve video_indirici.GEREKEN_CEKIRDEK'i artır.
#
# Önemli hile: yt-dlp exe'nin İÇİNE konmaz; program onu çalışırken GitHub'dan
# indirip günceller. Ama yt-dlp'nin ihtiyaç duyduğu Python modüllerinin (ssl,
# sqlite3, xml, requests, websockets…) exe'de bulunması gerekir. Bu yüzden
# yt-dlp'yi analiz için ekleyip bağımlılıklarını topluyor, sonra kendisini
# paketten çıkarıyoruz.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

gizli = (
    collect_submodules("yt_dlp")
    + collect_submodules("yt_dlp_ejs")
    + collect_submodules("websockets")
    + collect_submodules("Cryptodome")
    + ["video_indirici", "tkinterdnd2", "winsound", "winreg", "hashlib", "importlib.util",
       "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont",
       "requests", "urllib3", "certifi", "brotli", "mutagen",
       # yt-dlp'nin ileride kullanabileceği standart kütüphane parçaları
       "sqlite3", "xml.etree.ElementTree", "http.cookiejar", "ctypes", "ctypes.wintypes",
       "hmac", "uuid", "secrets", "asyncio", "email.utils", "html.parser", "netrc",
       "shlex", "unicodedata", "lzma", "bz2", "gzip", "tarfile", "importlib.resources",
       "importlib.metadata", "zipimport", "concurrent.futures", "locale", "getpass"]
)

a = Analysis(
    ["baslatici.py"],
    hiddenimports=gizli,
    datas=collect_data_files("customtkinter") + collect_data_files("certifi") + [("simge.ico", ".")],
    excludes=["numpy", "PyInstaller"],  # PIL lazım: önizleme kapak resmi
)
# yt-dlp ve çözücüsü paketten çıkarılır: çalışırken güncel sürümü indirilecek
a.pure = [m for m in a.pure if not m[0].split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]
a.datas = [d for d in a.datas if not d[0].replace("\\", "/").startswith(("yt_dlp/", "yt_dlp_ejs/"))]

# Dosya bilgileri (sağ tık → Özellikler → Ayrıntılar). Bilgisi boş exe'ler antivirüslerin
# yapay zekâ tahmininde daha şüpheli sayılıyor. Sürüm video_indirici.py'deki SURUM'dan okunur.
import re
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct, VSVersionInfo)

surum = re.search(r'^SURUM = .*?"(\d+\.\d+\.\d+)"', open("video_indirici.py", encoding="utf-8").read(), re.M).group(1)
sayilar = tuple(int(x) for x in surum.split(".")) + (0,)
bilgi = VSVersionInfo(
    ffi=FixedFileInfo(filevers=sayilar, prodvers=sayilar),
    kids=[
        StringFileInfo([StringTable("041F04B0", [  # Türkçe, Unicode
            StringStruct("CompanyName", "batuhansoycan"),
            StringStruct("FileDescription", "Video İndirici"),
            StringStruct("FileVersion", surum),
            StringStruct("InternalName", "VideoIndirici"),
            StringStruct("LegalCopyright", "MIT Lisansı - github.com/batuhansoycan/video-indirici"),
            StringStruct("OriginalFilename", "VideoIndirici.exe"),
            StringStruct("ProductName", "Video İndirici"),
            StringStruct("ProductVersion", surum),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x041F, 1200])]),
    ],
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="VideoIndirici",
    icon="simge.ico",
    version=bilgi,
    console=False,
    upx=False,
)
