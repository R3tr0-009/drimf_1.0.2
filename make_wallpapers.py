import os
from PIL import Image, ImageDraw

PRESETS = {
    "grid_indigo": ((10, 12, 24), (79, 70, 229), (34, 211, 238)),
    "aurora_emerald": ((8, 18, 18), (16, 185, 129), (56, 189, 248)),
    "sunset_slate": ((18, 13, 24), (236, 72, 153), (251, 146, 60)),
}


def make_wallpapers():
    base = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(base, "wallpapers")
    os.makedirs(out_dir, exist_ok=True)

    w, h = 1920, 1080
    for name, (bg, c1, c2) in PRESETS.items():
        img = Image.new("RGB", (w, h), bg)
        draw = ImageDraw.Draw(img)

        for x in range(0, w, 90):
            draw.line([(x, 0), (x, h)], fill=(255, 255, 255, 18), width=1)
        for y in range(0, h, 90):
            draw.line([(0, y), (w, y)], fill=(255, 255, 255, 18), width=1)

        draw.ellipse([w - 780, -260, w + 220, 740], fill=c1)
        draw.ellipse([-320, h - 640, 680, h + 360], fill=c2)

        overlay = Image.new("RGBA", (w, h), (10, 11, 16, 165))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        img.save(os.path.join(out_dir, f"{name}.png"), "PNG")
    print("Generated wallpapers in", out_dir)


if __name__ == "__main__":
    make_wallpapers()
