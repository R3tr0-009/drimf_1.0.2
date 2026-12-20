import os
from PIL import Image, ImageDraw, ImageFont

SIZES = [256, 128, 64, 48, 32, 16]

ICON_PRESETS = {
    "drimf_pulse": {
        "bg": (15, 16, 26, 255),
        "primary": (129, 140, 248, 255),
        "secondary": (34, 211, 238, 255),
        "text": (248, 250, 252, 255),
        "label": "D",
        "style": "pulse",
    },
    "drimf_cobalt": {
        "bg": (11, 18, 34, 255),
        "primary": (59, 130, 246, 255),
        "secondary": (147, 197, 253, 255),
        "text": (255, 255, 255, 255),
        "label": "D",
        "style": "ring",
    },
    "drimf_emerald": {
        "bg": (11, 22, 19, 255),
        "primary": (16, 185, 129, 255),
        "secondary": (110, 231, 183, 255),
        "text": (236, 253, 245, 255),
        "label": "D",
        "style": "slash",
    },
    "drimf_mono": {
        "bg": (16, 16, 18, 255),
        "primary": (228, 228, 231, 255),
        "secondary": (161, 161, 170, 255),
        "text": (250, 250, 250, 255),
        "label": "D",
        "style": "ring",
    },
}


def _load_font(size: int):
    for name in ("arialbd.ttf", "segoeui.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            pass
    return ImageFont.load_default()


def render_ico(preset_key: str, out_path: str):
    preset = ICON_PRESETS.get(preset_key, ICON_PRESETS["drimf_pulse"])
    frames = []

    for s in SIZES:
        img = Image.new("RGBA", (s, s), preset["bg"])
        draw = ImageDraw.Draw(img)
        pad = max(2, s // 14)

        draw.rounded_rectangle(
            [pad, pad, s - pad, s - pad],
            radius=max(4, s // 5),
            outline=preset["primary"],
            width=max(2, s // 22),
        )

        style = preset["style"]
        if style == "pulse":
            y_mid = int(s * 0.78)
            pts = [
                (pad * 2, y_mid),
                (int(s * 0.35), y_mid),
                (int(s * 0.48), int(s * 0.62)),
                (int(s * 0.62), int(s * 0.88)),
                (int(s * 0.75), y_mid),
                (s - pad * 2, y_mid),
            ]
            draw.line(pts, fill=preset["secondary"], width=max(2, s // 26))
        elif style == "ring":
            r_pad = max(4, s // 5)
            draw.ellipse(
                [r_pad, r_pad, s - r_pad, s - r_pad],
                outline=preset["secondary"],
                width=max(2, s // 28),
            )
        else:
            draw.polygon(
                [
                    (pad * 2, s - pad * 4),
                    (s - pad * 4, pad * 2),
                    (s - pad * 2, pad * 2),
                    (pad * 4, s - pad * 2),
                ],
                fill=preset["primary"],
            )

        font = _load_font(max(9, int(s * 0.38)))
        text = preset["label"]
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(
            ((s - tw) // 2, (s - th) // 2 - max(1, s // 24)),
            text,
            fill=preset["text"],
            font=font,
        )
        frames.append(img)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    frames[0].save(
        out_path,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=frames[1:],
    )


def make_all_icons():
    base = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(base, "icons")
    for key in ICON_PRESETS:
        render_ico(key, os.path.join(out_dir, f"{key}.ico"))
    render_ico("drimf_pulse", os.path.join(base, "icon.ico"))
    print("Generated icons in", out_dir)


if __name__ == "__main__":
    make_all_icons()
