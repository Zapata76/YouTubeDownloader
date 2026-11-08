"""Rebuild the application icon from simple vector geometry (requires Pillow)."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
ASSETS.mkdir(exist_ok=True)
scale = 4
image = Image.new('RGBA', (256 * scale, 256 * scale), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
def box(coords):
    return tuple(value * scale for value in coords)
def polygon(points, fill):
    draw.polygon([(x * scale, y * scale) for x, y in points], fill=fill)
draw.rounded_rectangle(box((8, 8, 248, 248)), radius=52 * scale, fill='#132747')
draw.rounded_rectangle(box((30, 43, 218, 166)), radius=29 * scale, fill='#F0444D')
polygon([(96, 72), (96, 137), (150, 104)], 'white')
draw.ellipse(box((130, 130, 238, 238)), fill='#132747')
draw.ellipse(box((139, 139, 229, 229)), fill='#3874F6')
polygon([(175, 154), (193, 154), (193, 184), (206, 184), (184, 206), (162, 184), (175, 184)], 'white')
draw.rounded_rectangle(box((166, 211, 202, 217)), radius=3 * scale, fill='white')
image = image.resize((256, 256), Image.Resampling.LANCZOS)
image.save(ASSETS / 'youtube-downloader.png')
image.save(ASSETS / 'youtube-downloader.ico', sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
(ASSETS / 'youtube-downloader.svg').write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
<title>Youtube Downloader — video e download</title>
<rect x="8" y="8" width="240" height="240" rx="52" fill="#132747"/>
<rect x="30" y="43" width="188" height="123" rx="29" fill="#F0444D"/>
<path d="M96 72v65l54-33z" fill="white"/>
<circle cx="184" cy="184" r="54" fill="#132747"/>
<circle cx="184" cy="184" r="45" fill="#3874F6"/>
<path d="M175 154h18v30h13l-22 22-22-22h13z" fill="white"/>
<rect x="166" y="211" width="36" height="6" rx="3" fill="white"/>
</svg>
''', encoding='utf-8')
print('Icon assets generated')
