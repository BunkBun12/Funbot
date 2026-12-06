import io
import math
import os
from PIL import Image, ImageDraw, ImageFont
from typing import Optional

def get_font(size: int, bold: bool = True):
    font_paths = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf"
    ]
    for p in font_paths:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()

def draw_revolver_cylinder(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float = 100,
    angle_offset: float = 0,
    active_is_bullet: bool = False,
    is_spinning: bool = False
):
    """
    Renders an authentic steel 6-chamber revolver cylinder wheel.
    """
    # 1. Outer Cylinder Base (Gunmetal Steel)
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(42, 45, 58), outline=(85, 92, 115), width=3)
    
    # Inner beveled rim
    draw.ellipse([cx - radius + 6, cy - radius + 6, cx + radius - 6, cy + radius - 6], outline=(30, 32, 42), width=2)

    chamber_dist = radius * 0.58
    chamber_r = radius * 0.24

    # 2. Six Chambers
    for i in range(6):
        # Base angle (top is -90 deg, i.e., 12 o'clock)
        deg = -90 + i * 60 + angle_offset
        rad = math.radians(deg)
        ch_x = cx + math.cos(rad) * chamber_dist
        ch_y = cy + math.sin(rad) * chamber_dist

        # Chamber hole
        draw.ellipse(
            [ch_x - chamber_r, ch_y - chamber_r, ch_x + chamber_r, ch_y + chamber_r],
            fill=(16, 17, 24),
            outline=(60, 65, 82),
            width=2
        )

        # Is this the top active chamber (i == 0)?
        if i == 0 and not is_spinning and active_is_bullet:
            # Bullet Loaded: Gold Brass Cartridge Head & Primer
            b_r = chamber_r - 2
            draw.ellipse([ch_x - b_r, ch_y - b_r, ch_x + b_r, ch_y + b_r], fill=(235, 185, 45), outline=(170, 130, 25), width=2)
            # Primer cap in center
            p_r = b_r * 0.4
            draw.ellipse([ch_x - p_r, ch_y - p_r, ch_x + p_r, ch_y + p_r], fill=(255, 225, 90), outline=(150, 110, 20), width=1)
            # Firing pin indent
            draw.ellipse([ch_x - 3, ch_y - 3, ch_x + 3, ch_y + 3], fill=(80, 50, 10))
        elif is_spinning:
            # Motion blur streak inside chamber
            draw.line([(ch_x - 6, ch_y), (ch_x + 6, ch_y)], fill=(35, 38, 50), width=3)

    # 3. Fluted cylinder scallops on the outer rim (between chambers)
    flute_r = radius * 0.22
    for i in range(6):
        deg = -60 + i * 60 + angle_offset
        rad = math.radians(deg)
        fx = cx + math.cos(rad) * (radius + 4)
        fy = cy + math.sin(rad) * (radius + 4)
        draw.ellipse([fx - flute_r, fy - flute_r, fx + flute_r, fy + flute_r], fill=(18, 20, 28))

    # 4. Central Ratchet Star & Ejector Pin
    star_r = radius * 0.25
    draw.ellipse([cx - star_r, cy - star_r, cx + star_r, cy + star_r], fill=(55, 60, 78), outline=(90, 98, 125), width=2)
    draw.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=(18, 20, 28), outline=(110, 118, 145), width=2)


def render_roulette_gif(
    status: str = "spin",  # "spin", "click", "bang"
    player_name: str = "Player",
    next_player_name: Optional[str] = None,
    pot: int = 0,
    round_num: int = 1,
    chambers_left: int = 6
) -> io.BytesIO:
    """
    Renders an animated GIF of the revolver cylinder wheel:
    - Realistic rotating steel cylinder wheel
    - Dynamic danger status displaying the player under pressure sweating
    - Integrated meme cartoon character avatar
    """
    w, h = 560, 330
    cx = 185
    cy = 175

    target_name = (next_player_name or player_name)
    if len(target_name) > 12:
        target_name = target_name[:11] + ".."
    
    # Calculate fatality risk
    safe_chambers = max(1, chambers_left)
    fatality_pct = (1.0 / safe_chambers) * 100.0
    
    if safe_chambers == 1:
        tension_label = "💀 CERTAIN DOOM! (1 in 1)"
        tension_sub = "100% FATAL RISK • NO ESCAPE"
        avatar_sweat = "💀 100% DEAD!"
    elif safe_chambers == 2:
        tension_label = "🔥 50/50 COIN FLIP! (1 in 2)"
        tension_sub = "50.0% FATAL RISK • MAXIMUM SWEAT"
        avatar_sweat = "🔥 50% SWEAT!"
    elif safe_chambers == 3:
        tension_label = "🚨 SWEATING BULLETS! (1 in 3)"
        tension_sub = "33.3% FATAL RISK • BRAIN FRIED"
        avatar_sweat = "😰 SWEATING..."
    elif safe_chambers == 4:
        tension_label = "😨 PRESSURE MOUNTING! (1 in 4)"
        tension_sub = "25.0% FATAL RISK • HANDS SHAKING"
        avatar_sweat = "😨 TREMBLING"
    elif safe_chambers == 5:
        tension_label = "😬 PALMS SWEATY! (1 in 5)"
        tension_sub = "20.0% FATAL RISK • NERVOUS GULP"
        avatar_sweat = "😬 GULP..."
    else:
        tension_label = "😰 ON THE SPOT (1 in 6)"
        tension_sub = "16.7% FATAL RISK • COLD SWEAT"
        avatar_sweat = "😰 GULP!"

    # Load cartoon guy asset if available
    guy_img = None
    guy_path = "assets/russian_roulette_guy.jpg"
    if os.path.exists(guy_path):
        try:
            guy_img = Image.open(guy_path).convert("RGBA").resize((130, 130), Image.Resampling.LANCZOS)
        except Exception:
            pass

    font_banner = get_font(19, bold=True)
    font_sub = get_font(12, bold=False)
    font_badge = get_font(11, bold=True)
    font_pot = get_font(15, bold=True)
    font_alert = get_font(12, bold=True)

    frames = []

    if status == "spin":
        num_frames = 8
        durations = [80] * num_frames
        for f in range(num_frames):
            im = Image.new("RGB", (w, h), (18, 20, 28))
            draw = ImageDraw.Draw(im)

            # Dark background grid
            for gx in range(0, w, 40):
                draw.line([(gx, 0), (gx, h)], fill=(24, 27, 38), width=1)
            for gy in range(0, h, 40):
                draw.line([(0, gy), (w, gy)], fill=(24, 27, 38), width=1)

            # Top Header
            draw.text((w // 2, 22), "🔄 SPINNING THE CYLINDER...", font=font_banner, fill=(255, 215, 0), anchor="mm")

            # Cylinder Wheel rotating
            angle = f * 45
            draw_revolver_cylinder(draw, cx, cy, radius=95, angle_offset=angle, is_spinning=True)

            # Top Firing Pin Indicator
            pin_y = cy - 105
            draw.polygon([(cx, pin_y + 10), (cx - 8, pin_y - 6), (cx + 8, pin_y - 6)], fill=(255, 60, 80))

            # Right Column: Nervous Player Card
            draw.rounded_rectangle([315, 52, w - 20, 160], radius=10, fill=(28, 22, 32), outline=(255, 75, 95), width=2)
            draw.text((330, 70), "🎯 ON THE FIRING LINE", font=font_badge, fill=(255, 90, 115))
            draw.text((330, 90), f"👉 {target_name}", font=font_pot, fill=(255, 225, 235))
            draw.text((330, 114), tension_label, font=font_alert, fill=(255, 180, 50))
            draw.text((330, 136), tension_sub, font=font_sub, fill=(255, 120, 130))

            # Character thumbnail
            if guy_img:
                im.paste(guy_img, (w - 155, 175))
                draw.rectangle([w - 155, 175, w - 25, 305], outline=(255, 75, 95), width=2)
                draw.text((w - 148, 180), avatar_sweat, font=font_badge, fill=(255, 75, 95))
                # Sweat drops decoration
                draw.ellipse([w - 165, 195 + (f % 4) * 3, w - 159, 203 + (f % 4) * 3], fill=(80, 200, 255))

            frames.append(im)

    elif status == "click":
        # 6 frames of *CLICK* survival
        num_frames = 6
        durations = [120] * num_frames
        for f in range(num_frames):
            im = Image.new("RGB", (w, h), (18, 20, 28))
            draw = ImageDraw.Draw(im)

            for gx in range(0, w, 40):
                draw.line([(gx, 0), (gx, h)], fill=(24, 27, 38), width=1)
            for gy in range(0, h, 40):
                draw.line([(0, gy), (w, gy)], fill=(24, 27, 38), width=1)

            # Green Banner
            draw.rounded_rectangle([20, 10, w - 20, 44], radius=8, fill=(35, 58, 42), outline=(45, 215, 115), width=2)
            draw.text((w // 2, 27), f"💨 *CLICK!* {player_name.upper()} SURVIVED!", font=font_banner, fill=(45, 220, 115), anchor="mm")

            # Cylinder Wheel Locked (Active chamber EMPTY)
            draw_revolver_cylinder(draw, cx, cy, radius=95, angle_offset=0, active_is_bullet=False)

            # Green pulse at firing pin
            pin_y = cy - 105
            p_color = (45, 220, 115) if f % 2 == 0 else (120, 255, 160)
            draw.polygon([(cx, pin_y + 10), (cx - 8, pin_y - 6), (cx + 8, pin_y - 6)], fill=p_color)

            # Right info: Highlighting NEXT player finding it tough!
            draw.rounded_rectangle([315, 52, w - 20, 160], radius=10, fill=(35, 22, 28), outline=(255, 75, 95), width=2)
            draw.text((330, 70), "⚠️ REVOLVER PASSED TO:", font=font_badge, fill=(255, 180, 50))
            draw.text((330, 90), f"👉 {target_name}", font=font_pot, fill=(255, 235, 240))
            draw.text((330, 114), tension_label, font=font_alert, fill=(255, 65, 85))
            draw.text((330, 136), tension_sub, font=font_sub, fill=(255, 120, 130))

            if guy_img:
                im.paste(guy_img, (w - 155, 175))
                draw.rectangle([w - 155, 175, w - 25, 305], outline=(255, 75, 95), width=2)
                draw.text((w - 148, 180), avatar_sweat, font=font_badge, fill=(255, 65, 85))
                # Sweating drops
                draw.ellipse([w - 165, 195 + (f % 4) * 3, w - 159, 203 + (f % 4) * 3], fill=(80, 200, 255))

            frames.append(im)

    else:  # "bang" (eliminated!)
        num_frames = 6
        durations = [120] * num_frames
        for f in range(num_frames):
            im = Image.new("RGB", (w, h), (26, 16, 20))
            draw = ImageDraw.Draw(im)

            for gx in range(0, w, 40):
                draw.line([(gx, 0), (gx, h)], fill=(34, 22, 28), width=1)
            for gy in range(0, h, 40):
                draw.line([(0, gy), (w, gy)], fill=(34, 22, 28), width=1)

            # Red Bang Banner
            draw.rounded_rectangle([20, 10, w - 20, 44], radius=8, fill=(65, 20, 28), outline=(255, 45, 65), width=2)
            draw.text((w // 2, 27), f"💥 *BANG!* {player_name.upper()} WAS SHOT!", font=font_banner, fill=(255, 60, 80), anchor="mm")

            # Cylinder Wheel Locked (Active chamber BULLET)
            draw_revolver_cylinder(draw, cx, cy, radius=95, angle_offset=0, active_is_bullet=True)

            # Fiery Explosion flash at top pin
            flash_sz = 14 + (f % 3) * 6
            fx = cx
            fy = cy - 95
            draw.ellipse([fx - flash_sz, fy - flash_sz, fx + flash_sz, fy + flash_sz], fill=(255, 220, 50))
            draw.ellipse([fx - flash_sz // 2, fy - flash_sz // 2, fx + flash_sz // 2, fy + flash_sz // 2], fill=(255, 255, 255))

            # Sparks flying
            sparks = [(-25, -20), (25, -20), (-35, 5), (35, 5), (0, -35)]
            for sx, sy in sparks:
                draw.line([(fx, fy), (fx + sx + f * 2, fy + sy - f * 2)], fill=(255, 140, 20), width=2)

            # Right info
            draw.rounded_rectangle([315, 52, w - 20, 160], radius=10, fill=(38, 22, 28), outline=(255, 45, 65), width=1)
            draw.text((330, 70), "RESULT: ELIMINATED", font=font_badge, fill=(255, 60, 80))
            draw.text((330, 90), f"💀 {player_name} is down!", font=font_pot, fill=(255, 225, 230))
            if pot > 0:
                draw.text((330, 114), f"🏆 {target_name} takes pot!", font=font_alert, fill=(255, 215, 0))
                draw.text((330, 136), f"Prize: {pot:,} chips", font=font_sub, fill=(255, 180, 195))
            else:
                draw.text((330, 114), f"🏆 {target_name} survived!", font=font_alert, fill=(255, 215, 0))
                draw.text((330, 136), "Better luck next standoff!", font=font_sub, fill=(255, 180, 195))

            if guy_img:
                im.paste(guy_img, (w - 155, 175))
                draw.rectangle([w - 155, 175, w - 25, 305], outline=(255, 45, 65), width=2)
                draw.text((w - 148, 180), "💀 DEAD!", font=font_badge, fill=(255, 60, 80))

            frames.append(im)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=0)
    buf.seek(0)
    return buf
