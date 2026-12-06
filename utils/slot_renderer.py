import io
import os
import random
from PIL import Image, ImageDraw, ImageFont

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
SLOTS_DIR = os.path.join(ASSETS_DIR, "slots")
SLOT_MACHINE_PATH = os.path.join(ASSETS_DIR, "slot_machine.jpg")

_SLOT_CACHE = {}
_ZOOMED_MACHINE_BG = None

SYMBOL_NAMES = ["seven", "bar", "bell", "coconut", "pear", "watermelon", "orange", "cherry"]

def get_slot_symbol(name: str) -> Image.Image:
    if name not in _SLOT_CACHE:
        path = os.path.join(SLOTS_DIR, f"{name}.png")
        if os.path.exists(path):
            _SLOT_CACHE[name] = Image.open(path).convert("RGBA")
        else:
            _SLOT_CACHE[name] = Image.new("RGBA", (50, 40), (200, 200, 200, 255))
    return _SLOT_CACHE[name]

def get_zoomed_machine_background() -> Image.Image:
    """
    Crops outer cabinet margins so the screen, displays, and reels are zoomed in,
    making the symbols large, vibrant, and clear on any screen.
    """
    global _ZOOMED_MACHINE_BG
    if _ZOOMED_MACHINE_BG is None:
        if os.path.exists(SLOT_MACHINE_PATH):
            raw = Image.open(SLOT_MACHINE_PATH).convert("RGBA")
            # Zoom into action area (Reels + Scoreboards)
            # Size: 700 x 425
            crop_box = (275, 30, 975, 455)
            _ZOOMED_MACHINE_BG = raw.crop(crop_box)
        else:
            _ZOOMED_MACHINE_BG = Image.new("RGBA", (700, 425), (40, 120, 60, 255))
    return _ZOOMED_MACHINE_BG.copy()

def get_font(size: int):
    font_paths = [
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for p in font_paths:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()

def render_slot_machine(credits_val: int, prize_val: int, reel_middle: list, reel_top: list = None, reel_bottom: list = None, status_text: str = "") -> io.BytesIO:
    bg = get_zoomed_machine_background()
    bw, bh = bg.size
    draw = ImageDraw.Draw(bg)

    font_lcd = get_font(23)
    font_banner = get_font(20)

    # 1. Update Credits and Prize LCD displays
    # LCD boxes
    draw.rectangle([145, 75, 250, 112], fill=(42, 40, 68))
    draw.rectangle([320, 75, 465, 112], fill=(42, 40, 68))

    # Format numbers
    cred_str = f"{credits_val:,}" if credits_val < 1000000 else f"{credits_val // 1000}k"
    prize_str = f"+{prize_val:,}" if prize_val > 0 else "0.00"

    draw.text((197, 93), cred_str, fill=(255, 255, 255), font=font_lcd, anchor="mm")
    draw.text((392, 93), prize_str, fill=(255, 215, 0) if prize_val > 0 else (255, 255, 255), font=font_lcd, anchor="mm")

    # 2. Clear Reel Windows with retro off-white
    reel_boxes = [
        (152, 148, 295, 392),
        (328, 148, 471, 392),
        (508, 148, 651, 392)
    ]
    for rx1, ry1, rx2, ry2 in reel_boxes:
        draw.rectangle([rx1, ry1, rx2, ry2], fill=(245, 245, 240))
        # Top/bottom inner shadow
        draw.line([(rx1, ry1), (rx2, ry1)], fill=(180, 180, 175), width=3)
        draw.line([(rx1, ry2), (rx2, ry2)], fill=(180, 180, 175), width=3)

    # 3. Paste Symbols onto Reels
    def paste_symbol(sym_name, rx, cy, target_w=98, opacity=255):
        sym_img = get_slot_symbol(sym_name)
        aspect = sym_img.height / sym_img.width
        target_h = int(target_w * aspect)
        # Resize with NEAREST for razor-sharp pixel art
        resized = sym_img.resize((target_w, target_h), Image.Resampling.NEAREST)
        if opacity < 255:
            r, g, b, a = resized.split()
            a = a.point(lambda p: int(p * (opacity / 255)))
            resized.putalpha(a)
        px = rx - target_w // 2
        py = cy - target_h // 2
        bg.paste(resized, (px, py), mask=resized)

    reels_x = [223, 400, 580]

    # Generate top and bottom symbols if not provided
    if not reel_top:
        reel_top = [random.choice(SYMBOL_NAMES) for _ in range(3)]
    if not reel_bottom:
        reel_bottom = [random.choice(SYMBOL_NAMES) for _ in range(3)]

    for idx, rx in enumerate(reels_x):
        # Top symbol (subtle 3D reel curve)
        paste_symbol(reel_top[idx], rx, 185, target_w=68, opacity=160)
        # Middle payline symbol (BIG, zoom scale!)
        paste_symbol(reel_middle[idx], rx, 270, target_w=98, opacity=255)
        # Bottom symbol (subtle 3D reel curve)
        paste_symbol(reel_bottom[idx], rx, 355, target_w=68, opacity=160)

    # 4. Glowing Red Payline
    draw.line([(140, 270), (665, 270)], fill=(225, 25, 35), width=2)
    # Yellow indicator arrows
    draw.polygon([(140, 264), (149, 270), (140, 276)], fill=(245, 215, 60))
    draw.polygon([(665, 264), (656, 270), (665, 276)], fill=(245, 215, 60))

    # 5. Result Banner at Bottom
    if status_text:
        # Strip any unsupported emojis for clean image drawing
        clean_text = status_text.replace("💵", "").replace("🔥", "").replace("✨", "").replace("💀", "").replace("🎰", "").strip()
        clean_text = " ".join(clean_text.split())

        is_win = prize_val > 0
        banner_bg = (16, 120, 50, 235) if is_win else (160, 25, 35, 235)
        banner_w = min(bw - 40, max(360, len(clean_text) * 16 + 60))

        draw.rounded_rectangle(
            [bw // 2 - banner_w // 2, bh - 38, bw // 2 + banner_w // 2, bh - 6],
            radius=12,
            fill=banner_bg,
            outline=(220, 180, 60),
            width=2
        )
        draw.text((bw // 2, bh - 22), clean_text, fill=(255, 255, 255), font=font_banner, anchor="mm")

    buf = io.BytesIO()
    rgb = bg.convert("RGB")
    rgb.save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf
