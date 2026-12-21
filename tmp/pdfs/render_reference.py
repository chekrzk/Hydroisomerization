from pathlib import Path

import pymupdf
from PIL import Image, ImageOps, ImageDraw

source = Path(r"C:\Users\vladc\OneDrive\Desktop\По гидроизомеризации\elibrary_89338019_60996835.pdf")
output = Path(__file__).parent / "reference"
output.mkdir(parents=True, exist_ok=True)
document = pymupdf.open(source)
page_images = []
for index, page in enumerate(document):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
    path = output / f"page-{index+1:02d}.png"
    pixmap.save(path)
    page_images.append(Image.open(path).convert("RGB"))

for sheet_index in range(0, len(page_images), 4):
    group = page_images[sheet_index:sheet_index+4]
    thumbs = []
    for offset, image in enumerate(group):
        thumb = image.copy()
        thumb.thumbnail((620, 880))
        canvas = Image.new("RGB", (650, 930), "white")
        canvas.paste(thumb, ((650-thumb.width)//2, 35))
        ImageDraw.Draw(canvas).text((20, 10), f"Page {sheet_index+offset+1}", fill="black")
        thumbs.append(ImageOps.expand(canvas, border=2, fill="#777777"))
    sheet = Image.new("RGB", (1304, 1864), "#dddddd")
    for position, thumb in enumerate(thumbs):
        sheet.paste(thumb, ((position % 2)*652, (position // 2)*932))
    sheet.save(output / f"contact-{sheet_index//4+1}.png")
print(f"pages={len(document)}")
