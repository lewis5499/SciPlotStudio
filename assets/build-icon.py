"""Regenerate the Windows ICO and application PNG from editable SVG artwork.
Run with Python + Pillow + ImageMagick 7. No network or app runtime required.
"""
from io import BytesIO
from pathlib import Path
import struct
import subprocess
from PIL import Image

root = Path(__file__).resolve().parent

def raster(name, width):
    cmd = ["magick", "-background", "none", "-density", str(width),
           str(root / name), "-resize", f"{width}x{width}!", "PNG32:-"]
    return Image.open(BytesIO(subprocess.check_output(cmd))).convert("RGBA")

def dib(frame):
    """ICON DIB: bottom-up BGRA XOR pixels followed by DWORD-aligned AND rows."""
    width, height = frame.size
    xor = frame.tobytes("raw", "BGRA", 0, -1)
    and_stride = ((width + 31) // 32) * 4
    mask = bytearray(and_stride * height)
    alpha = frame.getchannel("A")
    for y in range(height):
        base = (height - 1 - y) * and_stride
        for x in range(width):
            if alpha.getpixel((x, y)) == 0:
                mask[base + x // 8] |= 0x80 >> (x % 8)
    # ICO DIB heights include the AND bitmap. BI_RGB accepts biSizeImage=0.
    head = struct.pack("<IiiHHIIiiII", 40, width, 2 * height, 1, 32,
                       0, 0, 0, 0, 0, 0)
    return head + xor + mask

if __name__ == "__main__":
    master = raster("sciplot.svg", 768)
    small = raster("sciplot-small.svg", 384)
    master.resize((512,512), Image.Resampling.LANCZOS).save(root / "sciplot.png")
    sizes = (16,20,24,28,32,40,48,56,64,96,128,256)
    directory, payload = bytearray(), bytearray()
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        frame = (small if size <= 32 else master).resize((size,size), Image.Resampling.LANCZOS)
        # Keep each DIB under 64 KiB, including its transparency mask.
        if size < 128:
            data = dib(frame)
        else:
            entry = BytesIO()
            frame.save(entry, format="PNG")
            data = entry.getvalue()
        directory += struct.pack("<BBBBHHII", size%256, size%256, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    (root / "sciplot.ico").write_bytes(struct.pack("<HHH", 0, 1, len(sizes)) + directory + payload)

