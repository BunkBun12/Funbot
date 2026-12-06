import io
import os
from PIL import Image, ImageDraw, ImageFont
from typing import List

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
CARDS_DIR = os.path.join(ASSETS_DIR, "cards")
TABLE_BG_PATH = os.path.join(ASSETS_DIR, "table_bg.jpg")

SUIT_MAP = {
    "♠️": "spades",
    "♠": "spades",
    "♥️": "hearts",
    "♥": "hearts",
    "♦️": "diamonds",
    "♦": "diamonds",
    "♣️": "clubs",
    "♣": "clubs",
}

# In-memory card cache for instant rendering
_CARD_CACHE = {}
_ZOOMED_TABLE_BG = None

CARD_WIDTH = 110
CARD_HEIGHT = 170

def get_font(size: int, bold: bool = False):
    font_paths = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for p in font_paths:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()

def get_card_image(rank: str, suit: str, is_hidden: bool = False) -> Image.Image:
    if is_hidden:
        key = "card_back.png"
    else:
        suit_name = SUIT_MAP.get(suit, "spades")
        key = f"{rank}_{suit_name}.png"

    if key not in _CARD_CACHE:
        path = os.path.join(CARDS_DIR, key)
        if os.path.exists(path):
            img = Image.open(path).convert("RGBA")
            if img.size != (CARD_WIDTH, CARD_HEIGHT):
                img = img.resize((CARD_WIDTH, CARD_HEIGHT), Image.Resampling.LANCZOS)
            _CARD_CACHE[key] = img
        else:
            blank = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (255, 255, 255, 255))
            _CARD_CACHE[key] = blank

    return _CARD_CACHE[key]

def get_zoomed_table_background() -> Image.Image:
    """
    Crops the outer margins of the table so the cards and felt are zoomed in,
    making the game easy and clear to see on any device.
    """
    global _ZOOMED_TABLE_BG
    if _ZOOMED_TABLE_BG is None:
        if os.path.exists(TABLE_BG_PATH):
            raw = Image.open(TABLE_BG_PATH).convert("RGBA")
            # Crop to active blackjack felt: eliminates empty margins
            # Output size: 784 x 540
            crop_box = (120, 130, 904, 670)
            _ZOOMED_TABLE_BG = raw.crop(crop_box)
        else:
            _ZOOMED_TABLE_BG = Image.new("RGBA", (784, 540), (13, 77, 43, 255))
    return _ZOOMED_TABLE_BG.copy()

def render_cards_board(player_cards, dealer_cards, hide_dealer: bool = True, status_text: str = "") -> io.BytesIO:
    """
    Composites high-res cards onto the zoomed-in casino table background.
    """
    table = get_zoomed_table_background()
    tw, th = table.size # 784 x 540
    draw = ImageDraw.Draw(table)

    font_label = get_font(22)
    font_status = get_font(24)

    # Calculate scores for labels
    def calc_score(cards):
        tot = sum(c.value for c in cards)
        aces = sum(1 for c in cards if c.rank == "A")
        while tot > 21 and aces > 0:
            tot -= 10
            aces -= 1
        return tot

    p_score = calc_score(player_cards)
    d_score = calc_score(dealer_cards)
    d_score_str = f"{dealer_cards[0].value} + ?" if hide_dealer else str(d_score)

    # 1. Dealer Badge & Label (Top Area)
    draw.rounded_rectangle([tw // 2 - 140, 15, tw // 2 + 140, 55], radius=20, fill=(10, 25, 18, 210), outline=(212, 175, 55), width=2)
    draw.text((tw // 2, 35), f"DEALER: {d_score_str}", fill=(255, 255, 255), font=font_label, anchor="mm")

    # 2. Player Badge & Label (Middle Area)
    draw.rounded_rectangle([tw // 2 - 160, 248, tw // 2 + 160, 288], radius=20, fill=(10, 25, 18, 210), outline=(212, 175, 55), width=2)
    draw.text((tw // 2, 268), f"YOUR HAND: {p_score}", fill=(255, 215, 0), font=font_label, anchor="mm")

    # Helper to paste a hand of cards with drop shadows
    def paste_hand(cards, y_pos, hide_second=False):
        card_imgs = []
        for i, c in enumerate(cards):
            is_hid = (i == 1 and hide_second)
            card_imgs.append(get_card_image(c.rank, c.suit, is_hidden=is_hid))

        n = len(card_imgs)
        # Dynamic spacing to keep cards centered and prevent overflow when drawing 5+ cards
        spacing = min(18, max(4, (tw - 80 - n * CARD_WIDTH) // max(n - 1, 1)))
        total_w = n * CARD_WIDTH + (n - 1) * spacing
        start_x = (tw - total_w) // 2

        cur_x = start_x
        for c_img in card_imgs:
            # Card drop shadow
            shadow = Image.new("RGBA", (CARD_WIDTH + 8, CARD_HEIGHT + 8), (0, 0, 0, 140))
            table.paste(shadow, (cur_x + 4, y_pos + 4), mask=shadow)
            # Paste Card
            table.paste(c_img, (cur_x, y_pos), mask=c_img)
            cur_x += CARD_WIDTH + spacing

    # Paste Dealer Cards (y = 65, height = 170)
    paste_hand(dealer_cards, 65, hide_second=hide_dealer)

    # Paste Player Cards (y = 298, height = 170)
    paste_hand(player_cards, 298, hide_second=False)

    # 3. Status Banner (Bottom Area)
    if status_text:
        # Strip emoji characters that cause the missing glyph '[]' box on image
        display_text = status_text.replace("💵", "").replace("⏱️", "").replace("💥", "").replace("🎉", "").strip()
        display_text = " ".join(display_text.split())

        # Determine banner color based on win/loss
        if "Win" in display_text or "bust" in display_text or "Blackjack" in display_text:
            badge_color = (16, 120, 50, 235)
            text_color = (255, 255, 255)
        elif "Loss" in display_text or "Bust" in display_text or "Lost" in display_text or "Timed" in display_text:
            badge_color = (160, 25, 35, 235)
            text_color = (255, 255, 255)
        else:
            badge_color = (35, 45, 55, 235)
            text_color = (255, 215, 0)

        banner_w = min(tw - 60, max(360, len(display_text) * 16 + 60))
        draw.rounded_rectangle(
            [tw // 2 - banner_w // 2, th - 58, tw // 2 + banner_w // 2, th - 14],
            radius=20,
            fill=badge_color,
            outline=(212, 175, 55),
            width=2
        )
        draw.text((tw // 2, th - 36), display_text, fill=text_color, font=font_status, anchor="mm")

    buf = io.BytesIO()
    rgb_table = table.convert("RGB")
    rgb_table.save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf
