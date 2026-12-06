import io
import math
from PIL import Image, ImageDraw, ImageFont
from typing import List, Optional, Tuple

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

def draw_thick_line(draw: ImageDraw.ImageDraw, p1: Tuple[float, float], p2: Tuple[float, float], color: Tuple[int, int, int], width: int):
    """Draws a smooth line with rounded caps."""
    draw.line([p1, p2], fill=color, width=width)
    r = width // 2
    draw.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=color)
    draw.ellipse([p2[0] - r, p2[1] - r, p2[0] + r, p2[1] + r], fill=color)

def draw_x_symbol(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float = 38, glow: bool = False):
    """Draws a vibrant neon crimson/pink X."""
    color = (255, 45, 85)
    glow_color = (120, 20, 40)
    
    offset = size
    if glow:
        # Subtle glow pass
        draw_thick_line(draw, (cx - offset, cy - offset), (cx + offset, cy + offset), glow_color, width=18)
        draw_thick_line(draw, (cx + offset, cy - offset), (cx - offset, cy + offset), glow_color, width=18)
        
    draw_thick_line(draw, (cx - offset, cy - offset), (cx + offset, cy + offset), color, width=11)
    draw_thick_line(draw, (cx + offset, cy - offset), (cx - offset, cy + offset), color, width=11)
    
    # White inner core highlight
    inner_offset = size - 6
    draw_thick_line(draw, (cx - inner_offset, cy - inner_offset), (cx + inner_offset, cy + inner_offset), (255, 210, 225), width=3)
    draw_thick_line(draw, (cx + inner_offset, cy - inner_offset), (cx - inner_offset, cy + inner_offset), (255, 210, 225), width=3)

def draw_o_symbol(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float = 38, glow: bool = False):
    """Draws a vibrant neon electric cyan O."""
    color = (0, 225, 255)
    glow_color = (0, 80, 110)
    width = 11
    
    if glow:
        draw.ellipse([cx - radius - 4, cy - radius - 4, cx + radius + 4, cy + radius + 4], outline=glow_color, width=width + 6)
        
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=color, width=width)
    # Inner white core
    draw.ellipse([cx - radius + 2, cy - radius + 2, cx + radius - 2, cy + radius - 2], outline=(210, 250, 255), width=2)

def render_tictactoe_board(
    board: List[Optional[str]],
    p1_name: str,
    p2_name: str,
    current_turn: str,
    bet: int,
    pot: int,
    winning_line: Optional[Tuple[int, int, int]] = None,
    winner_name: Optional[str] = None,
    is_draw: bool = False,
    tactical_badge: Optional[str] = None,
    tactical_banner: Optional[str] = None
) -> io.BytesIO:
    """
    Renders high-definition visual Tic-Tac-Toe board:
    - Glowing player banners (X in red, O in cyan) with dynamic high-tension turn indicators
    - Big central Prize Pool & Stakes badge
    - Dynamic tactical tension banner (sweating under pressure / block or lose)
    - 3x3 dark-glass board with neon X / O icons and position numbers
    - Glowing golden laser line through winning combo
    """
    w, h = 680, 560
    im = Image.new("RGB", (w, h), (18, 20, 28))
    draw = ImageDraw.Draw(im)

    font_title = get_font(20, bold=True)
    font_sub = get_font(13, bold=False)
    font_badge = get_font(12, bold=True)
    font_pot_lbl = get_font(11, bold=True)
    font_pot_val = get_font(16, bold=True)
    font_cell_num = get_font(14, bold=True)
    font_banner = get_font(18, bold=True)

    # 1. Subtle dark background grid lines
    for gx in range(0, w, 40):
        draw.line([(gx, 0), (gx, h)], fill=(24, 27, 38), width=1)
    for gy in range(0, h, 40):
        draw.line([(0, gy), (w, gy)], fill=(24, 27, 38), width=1)

    # 2. Top Header Bar: Player 1 (Left), Prize Pool (Center), Player 2 (Right)
    # Player 1 Badge (X - Red)
    p1_is_turn = (current_turn == "X" and not winner_name and not is_draw)
    p1_bg = (38, 22, 30) if p1_is_turn else (26, 29, 40)
    p1_outline = (255, 45, 85) if p1_is_turn else (42, 47, 65)
    draw.rounded_rectangle([25, 18, 230, 80], radius=12, fill=p1_bg, outline=p1_outline, width=2 if p1_is_turn else 1)
    draw.text((45, 36), "❌ " + (p1_name[:12] + ".." if len(p1_name) > 12 else p1_name), font=font_title, fill=(255, 75, 110), anchor="lm")
    status_p1 = (tactical_badge or "😰 SWEATING HARD...") if p1_is_turn else "⏳ WAITING SMUGLY"
    status_p1_color = (255, 175, 195) if p1_is_turn else (130, 140, 165)
    draw.text((45, 60), status_p1, font=font_badge if p1_is_turn else font_sub, fill=status_p1_color, anchor="lm")

    # Player 2 Badge (O - Cyan)
    p2_is_turn = (current_turn == "O" and not winner_name and not is_draw)
    p2_bg = (18, 34, 44) if p2_is_turn else (26, 29, 40)
    p2_outline = (0, 225, 255) if p2_is_turn else (42, 47, 65)
    draw.rounded_rectangle([w - 230, 18, w - 25, 80], radius=12, fill=p2_bg, outline=p2_outline, width=2 if p2_is_turn else 1)
    draw.text((w - 210, 36), "⭕ " + (p2_name[:12] + ".." if len(p2_name) > 12 else p2_name), font=font_title, fill=(0, 225, 255), anchor="lm")
    status_p2 = (tactical_badge or "😰 SWEATING HARD...") if p2_is_turn else "⏳ WAITING SMUGLY"
    status_p2_color = (130, 240, 255) if p2_is_turn else (130, 140, 165)
    draw.text((w - 210, 60), status_p2, font=font_badge if p2_is_turn else font_sub, fill=status_p2_color, anchor="lm")

    # Center Prize Pool Badge
    cx = w // 2
    draw.rounded_rectangle([cx - 90, 14, cx + 90, 84], radius=12, fill=(28, 32, 46), outline=(255, 205, 50), width=2)
    draw.text((cx, 32), "🏆 PRIZE POOL", font=font_pot_lbl, fill=(180, 190, 215), anchor="mm")
    if pot > 0:
        draw.text((cx, 53), f"🪙 {pot:,} CHIPS", font=font_pot_val, fill=(255, 215, 0), anchor="mm")
        draw.text((cx, 72), f"Bet: {bet:,} each", font=font_sub, fill=(160, 170, 195), anchor="mm")
    else:
        draw.text((cx, 53), "⚔️ CASUAL MATCH", font=font_pot_val, fill=(255, 215, 0), anchor="mm")
        draw.text((cx, 72), "Free friendly play", font=font_sub, fill=(160, 170, 195), anchor="mm")

    # 3. Winning / Draw / Tactical Pressure Banner
    if winner_name:
        banner_rect = [cx - 240, 92, cx + 240, 130]
        draw.rounded_rectangle(banner_rect, radius=8, fill=(255, 215, 0))
        payout_txt = f" (+{pot:,} chips!)" if pot > 0 else ""
        draw.text((cx, 111), f"👑 {winner_name.upper()} WINS!{payout_txt}", font=font_banner, fill=(20, 22, 30), anchor="mm")
        board_top = 148
    elif is_draw:
        banner_rect = [cx - 180, 92, cx + 180, 130]
        draw.rounded_rectangle(banner_rect, radius=8, fill=(70, 75, 95))
        draw.text((cx, 111), "🤝 CAT'S GAME — DRAW!", font=font_banner, fill=(240, 245, 255), anchor="mm")
        board_top = 148
    elif tactical_banner:
        banner_rect = [cx - 250, 92, cx + 250, 130]
        draw.rounded_rectangle(banner_rect, radius=8, fill=(35, 22, 32), outline=(255, 75, 95), width=1)
        draw.text((cx, 111), tactical_banner, font=font_cell_num, fill=(255, 185, 60), anchor="mm")
        board_top = 148
    else:
        board_top = 115

    # 4. The 3x3 Board Grid
    board_top = 150 if (winner_name or is_draw) else 115
    cell_size = 110
    gap = 12
    grid_total_w = 3 * cell_size + 2 * gap
    grid_start_x = (w - grid_total_w) // 2

    # Draw dark board container behind tiles
    draw.rounded_rectangle(
        [grid_start_x - 14, board_top - 14, grid_start_x + grid_total_w + 14, board_top + grid_total_w + 14],
        radius=18,
        fill=(22, 25, 36),
        outline=(36, 42, 60),
        width=2
    )

    cell_centers = []

    for idx in range(9):
        r = idx // 3
        c = idx % 3
        x1 = grid_start_x + c * (cell_size + gap)
        y1 = board_top + r * (cell_size + gap)
        x2 = x1 + cell_size
        y2 = y1 + cell_size
        cell_cx = (x1 + x2) // 2
        cell_cy = (y1 + y2) // 2
        cell_centers.append((cell_cx, cell_cy))

        val = board[idx]
        is_winning_tile = (winning_line and idx in winning_line)

        # Tile background
        if is_winning_tile:
            tile_bg = (35, 55, 42)
            tile_border = (45, 215, 115)
        elif val == "X":
            tile_bg = (34, 24, 32)
            tile_border = (65, 32, 45)
        elif val == "O":
            tile_bg = (20, 32, 42)
            tile_border = (25, 55, 75)
        else:
            tile_bg = (28, 32, 46)
            tile_border = (38, 44, 62)

        draw.rounded_rectangle([x1, y1, x2, y2], radius=14, fill=tile_bg, outline=tile_border, width=2)

        if val == "X":
            draw_x_symbol(draw, cell_cx, cell_cy, size=34, glow=is_winning_tile)
        elif val == "O":
            draw_o_symbol(draw, cell_cx, cell_cy, radius=34, glow=is_winning_tile)
        else:
            # Faint tile number (1-9) in top-left corner
            draw.text((x1 + 14, y1 + 14), str(idx + 1), font=font_cell_num, fill=(75, 85, 115), anchor="mm")

    # 5. Golden Laser Strike through winning combination
    if winning_line:
        p_start = cell_centers[winning_line[0]]
        p_end = cell_centers[winning_line[2]]
        # Extend line slightly past cell centers
        dx = p_end[0] - p_start[0]
        dy = p_end[1] - p_start[1]
        dist = math.hypot(dx, dy)
        if dist > 0:
            ux = dx / dist
            uy = dy / dist
            line_start = (p_start[0] - ux * 28, p_start[1] - uy * 28)
            line_end = (p_end[0] + ux * 28, p_end[1] + uy * 28)
            # Outer golden glow
            draw_thick_line(draw, line_start, line_end, (140, 110, 20), width=18)
            # Core laser
            draw_thick_line(draw, line_start, line_end, (255, 215, 0), width=9)
            draw_thick_line(draw, line_start, line_end, (255, 255, 220), width=3)

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    buf.seek(0)
    return buf
