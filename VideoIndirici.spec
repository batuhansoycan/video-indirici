# PyInstaller yapılandırması — tek dosyalık VideoIndirici.exe üretir.
# Derleme:  pyinstaller VideoIndirici.spec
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
    + ["requests", "urllib3", "certifi", "brotli", "mutagen",
       # yt-dlp'nin ileride kullanabileceği standart kütüphane parçaları
       "sqlite3", "xml.etree.ElementTree", "http.cookiejar", "ctypes", "ctypes.wintypes",
       "hmac", "uuid", "secrets", "asyncio", "email.utils", "html.parser", "netrc",
       "shlex", "unicodedata", "lzma", "bz2", "gzip", "tarfile", "importlib.resources",
       "importlib.metadata", "zipimport", "concurrent.futures", "locale", "getpass"]
)

a = Analysis(
    ["video_indirici.py"],
    hiddenimports=gizli,
    datas=collect_data_files("customtkinter") + collect_data_files("certifi") + [("simge.ico", ".")],
    excludes=["PIL", "numpy", "PyInstaller"],
)
# yt-dlp ve çözücüsü paketten çıkarılır: çalışırken güncel sürümü indirilecek
a.pure = [m for m in a.pure if not m[0].split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]
a.datas = [d for d in a.datas if not d[0].replace("\\", "/").startswith(("yt_dlp/", "yt_dlp_ejs/"))]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="VideoIndirici",
    icon="simge.ico",
    console=False,
    upx=False,
)
