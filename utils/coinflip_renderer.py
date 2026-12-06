import os
import math
from PIL import Image, ImageDraw, ImageFont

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

def create_coinflip_gif(outcome: str, output_path: str):
    """
    Creates an animated GIF of the coin flip:
    - Step 1: Real flip motion from the video (hand flicking coin into air and catching)
    - Step 2: Smooth reveal of the user's HEAD or TAIL asset with golden glow
    - Step 3: Hold on the result
    """
    head_img = Image.open("assets/coin_head.png").convert("RGBA")
    tail_img = Image.open("assets/coin_tail.png").convert("RGBA")
    coin_img = head_img if outcome == "heads" else tail_img

    frames = []
    w, h = 480, 360
    
    # Extract key frames from the flip video (1 to 44)
    # We step through the video frames
    flip_indices = [
        1, 4, 8, 12, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44
    ]
    
    for idx in flip_indices:
        fn = f"scratch/frame_{idx:02d}.jpg"
        if os.path.exists(fn):
            base = Image.open(fn).convert("RGBA")
            base = base.resize((w, h), Image.Resampling.LANCZOS)
            frames.append(base)

    # Now create reveal animation frames for the selected coin
    font_large = get_font(32, bold=True)
    font_sub = get_font(16, bold=True)
    label_text = "HEADS" if outcome == "heads" else "TAILS"
    label_color = (255, 215, 0)

    # 4 zoom-in / reveal frames
    reveal_scales = [0.3, 0.65, 0.95, 1.0]
    for s_idx, scale in enumerate(reveal_scales):
        # Create dark card background
        bg = Image.new("RGBA", (w, h), (14, 16, 24, 255))
        draw = ImageDraw.Draw(bg)
        
        # Subtle radiating rays
        cx, cy = w // 2, h // 2 - 20
        ray_count = 16
        for r_i in range(ray_count):
            ang = math.radians(r_i * (360 / ray_count) + s_idx * 5)
            rx = cx + math.cos(ang) * 260
            ry = cy + math.sin(ang) * 260
            draw.line([(cx, cy), (rx, ry)], fill=(28, 32, 48, 120), width=3)

        # Scaled coin
        cw = int(coin_img.width * scale)
        ch = int(coin_img.height * scale)
        scaled_coin = coin_img.resize((cw, ch), Image.Resampling.LANCZOS)
        
        # Golden glow behind coin
        glow_r = int(cw * 0.58)
        draw.ellipse([cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r], fill=(255, 215, 0, 40))
        
        # Paste coin centered
        bg.paste(scaled_coin, (cx - cw // 2, cy - ch // 2), scaled_coin)
        
        frames.append(bg.convert("RGB"))

    # Hold on final frame for 6 frames (with sparkling stars)
    final_bg = Image.new("RGBA", (w, h), (14, 16, 24, 255))
    f_draw = ImageDraw.Draw(final_bg)
    cx, cy = w // 2, h // 2 - 20

    # Draw dark rounded badge behind coin
    f_draw.ellipse([cx - 110, cy - 110, cx + 110, cy + 110], fill=(22, 26, 38))
    f_draw.ellipse([cx - 105, cy - 105, cx + 105, cy + 105], outline=(255, 215, 0), width=3)
    
    # Paste coin at 100% size
    final_bg.paste(coin_img, (cx - coin_img.width // 2, cy - coin_img.height // 2), coin_img)

    # Label underneath
    bbox = f_draw.textbbox((0, 0), label_text, font=font_large)
    tw = bbox[2] - bbox[0]
    # Drop shadow
    f_draw.text(((w - tw) // 2 + 2, h - 58), label_text, font=font_large, fill=(5, 5, 8))
    f_draw.text(((w - tw) // 2, h - 60), label_text, font=font_large, fill=label_color)

    # Sparkle stars in corners
    sparkles = [
        [(70, 70), (w - 70, 90), (90, h - 90), (w - 80, h - 80)],
        [(80, 85), (w - 85, 75), (105, h - 75), (w - 95, h - 95)],
        [(75, 75), (w - 75, 85), (95, h - 85), (w - 85, h - 85)],
    ]
    
    for f_idx in range(6):
        frame_copy = final_bg.copy()
        c_draw = ImageDraw.Draw(frame_copy)
        
        # Sparkle particles
        s_coords = sparkles[f_idx % len(sparkles)]
        for sx, sy in s_coords:
            sz = 3 + (f_idx % 3) * 2
            c_draw.polygon([(sx, sy - sz), (sx + sz, sy), (sx, sy + sz), (sx - sz, sy)], fill=(255, 235, 120))
            c_draw.ellipse([sx - 1, sy - 1, sx + 1, sy + 1], fill=(255, 255, 255))
            
        frames.append(frame_copy.convert("RGB"))

    # Save as animated GIF
    # durations: flip frames = 80ms, reveal = 90ms, hold = 300ms
    durations = [80] * len(flip_indices) + [90] * len(reveal_scales) + [350] * 6
    frames[0].save(
        output_path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0
    )
    print(f"Generated {output_path} ({len(frames)} frames, {os.path.getsize(output_path)/1024:.1f} KB)")

if __name__ == "__main__":
    create_coinflip_gif("heads", "assets/coinflip_heads.gif")
    create_coinflip_gif("tails", "assets/coinflip_tails.gif")
