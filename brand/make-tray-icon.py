"""Makes brand/tray-icon.ico: the Digimo mark with no empty border, so it fills
the small tray square as much as it can. Background is transparent.

Run once after changing the mark (needs Pillow):  python brand/make-tray-icon.py
The shapes are the ones in digimo-toolbox-mark.svg.
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 8                                     # draw 8x larger, then shrink: smooth edges
DARK, GREEN = (17, 18, 20, 255), (0, 198, 165, 255)


def box(x, y, w, h):
    return [x * S, y * S, (x + w) * S, (y + h) * S]


def draw_mark():
    img = Image.new("RGBA", (320 * S, 360 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box(12, 78, 120, 118), radius=20 * S, fill=DARK)
    d.ellipse(box(12, 210, 120, 120), fill=DARK)
    d.rounded_rectangle(box(154, 210, 120, 120), radius=20 * S, fill=DARK)

    # The green piece is a rounded square turned 45 degrees around (214, 137).
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box(154, 78, 120, 118), radius=20 * S, fill=GREEN)
    layer = layer.rotate(-45, resample=Image.BICUBIC, center=(214 * S, 137 * S))
    img.alpha_composite(layer)
    return img


def tight_square(img):
    """Cut away every empty pixel, then centre it on the smallest square that fits."""
    img = img.crop(img.getchannel("A").getbbox())
    side = max(img.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.alpha_composite(img, ((side - img.width) // 2, (side - img.height) // 2))
    return sq


def main():
    big = tight_square(draw_mark()).resize((256, 256), Image.LANCZOS)
    sizes = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (256, 256)]
    big.save(os.path.join(HERE, "tray-icon.ico"), sizes=sizes)
    big.save(os.path.join(HERE, "tray-icon-256.png"))
    print("Saved brand/tray-icon.ico and brand/tray-icon-256.png")


if __name__ == "__main__":
    main()
