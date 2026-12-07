"""simge.ico üretir: yuvarlak köşeli kırmızı kare + beyaz aşağı ok. Bir kez çalıştırılır."""
from pathlib import Path
from PIL import Image, ImageDraw

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([8, 8, S - 8, S - 8], radius=56, fill=(214, 48, 49, 255))
w = (255, 255, 255, 255)
d.rectangle([108, 50, 148, 140], fill=w)                 # ok gövdesi
d.polygon([(70, 128), (186, 128), (128, 190)], fill=w)    # ok ucu
d.rounded_rectangle([64, 204, 192, 220], radius=8, fill=w)  # taban çizgisi
hedef = Path(__file__).resolve().parent.parent / "simge.ico"
img.save(hedef, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("yazildi:", hedef)
