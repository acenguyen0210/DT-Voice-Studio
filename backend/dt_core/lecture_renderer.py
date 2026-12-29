"""Pillow visual frame renderer for DT Voice Studio AI Lecture & Knowledge Videos.

Supports 4 per-scene layouts at Full HD 16:9 (1920x1080) and 9:16 (1080x1920):
  - ``full_image`` : Full-bleed AI/uploaded visual with soft vignette & optional lower-third title
  - ``split``      : 50/50 Anh-Ky-Su-AI explainer split (visual panel + structured knowledge points)
  - ``slide``      : Modern presentation slide (progress bar, header, formula highlight, bullet cards)
  - ``quote``      : High-impact centered takeaway / section opener card
"""
from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any, Optional

import numpy as np

SLIDE_THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "teal_studio": {
        "bg_top": (12, 31, 38),
        "bg_bot": (7, 17, 24),
        "accent": (20, 184, 166),
        "accent2": (56, 189, 248),
        "card": (17, 42, 50),
        "card_border": (32, 74, 86),
        "title": (248, 250, 252),
        "body": (214, 232, 234),
        "muted": (148, 179, 184),
    },
    "tech_dark": {
        "bg_top": (13, 19, 36),
        "bg_bot": (7, 10, 21),
        "accent": (56, 189, 248),
        "accent2": (129, 140, 248),
        "card": (21, 30, 54),
        "card_border": (45, 62, 104),
        "title": (248, 250, 252),
        "body": (215, 226, 245),
        "muted": (148, 163, 184),
    },
    "chalkboard": {
        "bg_top": (22, 48, 38),
        "bg_bot": (13, 30, 24),
        "accent": (250, 204, 21),
        "accent2": (134, 239, 172),
        "card": (28, 60, 48),
        "card_border": (52, 92, 76),
        "title": (255, 255, 245),
        "body": (226, 240, 232),
        "muted": (165, 198, 182),
    },
    "academic_light": {
        "bg_top": (244, 249, 248),
        "bg_bot": (228, 239, 237),
        "accent": (15, 118, 110),
        "accent2": (2, 132, 199),
        "card": (255, 255, 255),
        "card_border": (203, 219, 217),
        "title": (15, 23, 42),
        "body": (51, 65, 85),
        "muted": (100, 116, 139),
    },
    "midnight": {
        "bg_top": (24, 24, 27),
        "bg_bot": (9, 9, 11),
        "accent": (45, 212, 191),
        "accent2": (168, 85, 247),
        "card": (34, 34, 39),
        "card_border": (63, 63, 70),
        "title": (250, 250, 250),
        "body": (212, 212, 216),
        "muted": (161, 161, 170),
    },
}

_FONT_CACHE: dict[tuple[int, bool], Any] = {}


def _load_font(size: int, bold: bool = False):
    from PIL import ImageFont

    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        ]
        if os.name == "nt"
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        ]
    )
    font = None
    for fp in candidates:
        if Path(fp).is_file():
            try:
                font = ImageFont.truetype(fp, size)
                break
            except OSError:
                pass
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _wrap_text_px(draw, text: str, font, max_width: int, max_lines: int = 4) -> list[str]:
    """Pixel-accurate word wrapping for Vietnamese Unicode text."""
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        cand = f"{cur} {word}"
        if draw.textlength(cand, font=font) <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = word
            if len(lines) >= max_lines:
                break
    if len(lines) < max_lines:
        lines.append(cur)
    elif words and lines:
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > max_width:
            last = last[:-1].rstrip()
        if last and not last.endswith("…"):
            lines[-1] = last + "…"
    return lines[:max_lines]


def _make_studio_backdrop(w: int, h: int, pal: dict[str, tuple[int, int, int]], *, seed: int = 1, rich: bool = False):
    """Smooth vertical gradient with subtle radial glow and geometric tech lines."""
    from PIL import Image, ImageDraw

    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    top = np.array(pal["bg_top"], dtype=np.float32)
    bot = np.array(pal["bg_bot"], dtype=np.float32)
    grad = (1.0 - yy) * top + yy * bot
    bg = np.broadcast_to(grad, (h, w, 3)).copy()

    # Subtle radial accent glow (top-right or bottom-left depending on scene seed)
    cx = w * (0.82 if seed % 2 == 1 else 0.18)
    cy = h * (0.22 if rich else 0.16)
    xs = np.linspace(0, w - 1, w, dtype=np.float32)[None, :]
    ys = np.linspace(0, h - 1, h, dtype=np.float32)[:, None]
    radius = max(w, h) * (0.62 if rich else 0.48)
    dist2 = ((xs - cx) ** 2 + (ys - cy) ** 2) / (radius * radius)
    glow = np.exp(-dist2 * 2.2)[:, :, None] * (0.22 if rich else 0.11)
    accent = np.array(pal["accent"], dtype=np.float32)
    bg = np.clip(bg * (1.0 - glow) + accent * glow, 0, 255).astype(np.uint8)

    img = Image.fromarray(bg, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle geometric dot/grid motif for tech explainer feel
    grid_alpha = 18 if pal["bg_top"][0] < 120 else 22
    grid_color = (*pal["accent"], grid_alpha)
    step = 72 if w >= 1600 else 56
    for gx in range(step, w, step):
        draw.line([(gx, 0), (gx, h)], fill=(*pal["muted"], 10), width=1)
    for gy in range(step, h, step):
        draw.line([(0, gy), (w, gy)], fill=(*pal["muted"], 10), width=1)
    if rich:
        # Layered abstract circles for offline full_image backdrop
        a2 = pal.get("accent2", pal["accent"])
        draw.ellipse([int(w * 0.60), int(h * 0.08), int(w * 1.05), int(h * 0.68)], outline=(*pal["accent"], 55), width=3)
        draw.ellipse([int(w * 0.66), int(h * 0.14), int(w * 0.99), int(h * 0.62)], outline=(*a2, 40), width=2)
        draw.ellipse([int(-w * 0.12), int(h * 0.56), int(w * 0.34), int(h * 1.12)], outline=grid_color, width=3)
    return img


def _fit_cover(art, target_w: int, target_h: int):
    """Center-crop and resize an image cleanly to fill ``(target_w, target_h)``."""
    from PIL import Image

    src_w, src_h = art.size
    if src_w <= 0 or src_h <= 0:
        return art.resize((target_w, target_h), Image.Resampling.LANCZOS)
    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(target_w, int(round(src_w * scale)))
    new_h = max(target_h, int(round(src_h * scale)))
    resized = art.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _paste_rounded(base_img, art_img, box: tuple[int, int, int, int], radius: int, border_color: tuple[int, int, int]):
    """Paste ``art_img`` cover-fitted inside ``box=(x, y, w, h)`` with rounded corners."""
    from PIL import Image, ImageDraw

    bx, by, bw, bh = box
    fitted = _fit_cover(art_img.convert("RGB"), bw, bh)
    mask = Image.new("L", (bw, bh), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius, fill=255)
    base_img.paste(fitted, (bx, by), mask)
    draw = ImageDraw.Draw(base_img, "RGBA")
    draw.rounded_rectangle(
        [bx, by, bx + bw - 1, by + bh - 1],
        radius=radius,
        outline=(*border_color, 180),
        width=3,
    )


def _draw_top_progress(draw, w: int, slide_num: int, total_slides: int, accent: tuple[int, int, int], muted: tuple[int, int, int]):
    bar_h = 8
    draw.rectangle([0, 0, w, bar_h], fill=(*muted, 45))
    ratio = max(0.05, min(1.0, float(slide_num) / max(1, total_slides)))
    draw.rectangle([0, 0, int(w * ratio), bar_h], fill=(*accent, 255))


def _extract_bullets(slide: dict[str, Any], max_items: int = 5) -> list[str]:
    bullets = [str(b).strip() for b in (slide.get("bullets") or []) if str(b).strip()]
    if bullets:
        return bullets[:max_items]
    raw_text = re.sub(r"\[[^\[\]]+\]", " ", str(slide.get("text") or "")).strip()
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_text) if s.strip()]
    return sents[:max_items]


def render_slide_png(
    slide: dict[str, Any],
    out_path: Path,
    *,
    slide_num: int,
    total_slides: int,
    lecture_title: str = "",
    theme: str = "teal_studio",
    aspect_ratio: str = "16:9",
    illustration_path: Optional[Path] = None,
) -> Path:
    """Render a crisp Full HD PNG frame for one scene according to its layout."""
    from PIL import Image, ImageDraw

    w, h = (1080, 1920) if aspect_ratio == "9:16" else (1920, 1080)
    pal = SLIDE_THEMES.get(theme, SLIDE_THEMES["teal_studio"])
    accent = pal["accent"]
    layout = str(slide.get("layout") or "slide").strip().lower()
    if layout not in ("slide", "full_image", "split", "quote"):
        layout = "slide"
    has_img = illustration_path is not None and illustration_path.is_file()
    title = str(slide.get("title") or f"Slide {slide_num}").strip()
    formula = str(slide.get("formula") or "").strip()
    show_overlay = slide.get("show_title_overlay", True) is not False

    # ── Layout 1: Full-bleed AI / uploaded visual (Anh Ky Su AI visual scene) ──
    if layout == "full_image":
        if has_img and illustration_path is not None:
            try:
                art = Image.open(illustration_path).convert("RGB")
                img = _fit_cover(art, w, h)
            except Exception:
                img = _make_studio_backdrop(w, h, pal, seed=slide_num, rich=True)
        else:
            img = _make_studio_backdrop(w, h, pal, seed=slide_num, rich=True)

        # Bottom cinematic gradient scrim so lower-third title & subtitles pop cleanly
        scrim_h = int(h * (0.34 if aspect_ratio == "16:9" else 0.38))
        scrim_alpha = np.linspace(0, 215, scrim_h, dtype=np.uint8)[:, None]
        scrim_rgba = np.zeros((scrim_h, w, 4), dtype=np.uint8)
        scrim_rgba[:, :, 3] = scrim_alpha
        scrim_img = Image.fromarray(scrim_rgba, mode="RGBA")
        img_rgba = img.convert("RGBA")
        img_rgba.alpha_composite(scrim_img, (0, h - scrim_h))
        img = img_rgba.convert("RGB")
        draw = ImageDraw.Draw(img, "RGBA")
        _draw_top_progress(draw, w, slide_num, total_slides, accent, pal["muted"])

        pad = 72 if aspect_ratio == "16:9" else 60
        f_badge = _load_font(26, bold=True)
        f_title = _load_font(54 if aspect_ratio == "16:9" else 48, bold=True)
        f_sub = _load_font(30 if aspect_ratio == "16:9" else 28, bold=False)

        if show_overlay:
            # Top-left clean glass pill badge
            pill_text = f"{slide_num:02d} / {total_slides:02d}"
            pill_w = int(draw.textlength(pill_text, font=f_badge)) + 44
            draw.rounded_rectangle([pad, pad - 18, pad + pill_w, pad + 32], radius=24, fill=(10, 16, 26, 170), outline=(*accent, 220), width=2)
            draw.text((pad + 22, pad - 9), pill_text, font=f_badge, fill=(255, 255, 255))

            if has_img:
                # Subtle lower-third title card above subtitle safe zone
                bottom_safe = 148 if aspect_ratio == "16:9" else 300
                t_lines = _wrap_text_px(draw, title, f_title, w - pad * 2 - 48, max_lines=2)
                card_h = 38 + len(t_lines) * 64 + (44 if formula else 0)
                cy = h - bottom_safe - card_h
                draw.rounded_rectangle([pad, cy, w - pad, cy + card_h], radius=22, fill=(10, 15, 24, 178), outline=(*accent, 150), width=2)
                draw.rectangle([pad + 20, cy + 20, pad + 28, cy + card_h - 20], fill=(*accent, 255))
                ty = cy + 18
                for ln in t_lines:
                    draw.text((pad + 48, ty), ln, font=f_title, fill=(255, 255, 255))
                    ty += 64
                if formula:
                    draw.text((pad + 48, ty + 2), formula[:64], font=f_sub, fill=(*accent, 255))
            else:
                # Offline full_image fallback: dramatic centered title + subtitle highlight
                t_lines = _wrap_text_px(draw, title, _load_font(68 if aspect_ratio == "16:9" else 56, bold=True), w - pad * 2, max_lines=3)
                bullets = _extract_bullets(slide, max_items=2)
                sub_line = bullets[0] if bullets else ""
                s_lines = _wrap_text_px(draw, sub_line, f_sub, w - pad * 2 - 40, max_lines=3)
                total_h = len(t_lines) * 82 + (len(s_lines) * 44 + 30 if s_lines else 0)
                ty = (h - total_h) // 2 - 20
                draw.rounded_rectangle([pad, ty - 28, pad + 110, ty - 18], radius=5, fill=(*accent, 255))
                for ln in t_lines:
                    draw.text((pad, ty), ln, font=_load_font(68 if aspect_ratio == "16:9" else 56, bold=True), fill=pal["title"])
                    ty += 82
                if s_lines:
                    ty += 20
                    for ln in s_lines:
                        draw.text((pad, ty), ln, font=f_sub, fill=pal["body"])
                        ty += 44

        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path), format="PNG")
        return out_path

    # ── Layout 2: Quote / Key Takeaway / Section Opener ────────────────────────
    if layout == "quote":
        img = _make_studio_backdrop(w, h, pal, seed=slide_num, rich=True)
        draw = ImageDraw.Draw(img, "RGBA")
        _draw_top_progress(draw, w, slide_num, total_slides, accent, pal["muted"])
        pad = 120 if aspect_ratio == "16:9" else 84

        f_tag = _load_font(28, bold=True)
        f_big = _load_font(66 if aspect_ratio == "16:9" else 54, bold=True)
        f_sub = _load_font(34 if aspect_ratio == "16:9" else 32, bold=False)

        bullets = _extract_bullets(slide, max_items=2)
        main_quote = title if len(title) > 12 else (bullets[0] if bullets else title)
        sub_note = bullets[0] if bullets and bullets[0] != main_quote else (lecture_title or "")

        q_lines = _wrap_text_px(draw, main_quote, f_big, w - pad * 2 - 96, max_lines=4)
        s_lines = _wrap_text_px(draw, sub_note, f_sub, w - pad * 2 - 96, max_lines=3) if sub_note else []
        card_h = 120 + len(q_lines) * 82 + (len(s_lines) * 48 + 36 if s_lines else 0) + (70 if formula else 0)
        cy = max(120, (h - card_h) // 2)

        draw.rounded_rectangle([pad, cy, w - pad, cy + card_h], radius=30, fill=(*pal["card"], 235), outline=(*accent, 200), width=3)
        draw.rounded_rectangle([pad + 44, cy + 40, pad + 184, cy + 50], radius=5, fill=(*accent, 255))
        draw.text((pad + 204, cy + 28), f"CẢNH {slide_num} / {total_slides}", font=f_tag, fill=pal["muted"])

        ty = cy + 88
        for ln in q_lines:
            draw.text((pad + 48, ty), ln, font=f_big, fill=pal["title"])
            ty += 82
        if formula:
            ty += 12
            draw.text((pad + 48, ty), formula[:58], font=_load_font(40, bold=True), fill=accent)
            ty += 58
        if s_lines:
            ty += 22
            for ln in s_lines:
                draw.text((pad + 48, ty), ln, font=f_sub, fill=pal["body"])
                ty += 48

        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path), format="PNG")
        return out_path

    # ── Layout 3 & 4: Split (50/50) & Studio Slide ─────────────────────────────
    img = _make_studio_backdrop(w, h, pal, seed=slide_num, rich=False)
    draw = ImageDraw.Draw(img, "RGBA")
    _draw_top_progress(draw, w, slide_num, total_slides, accent, pal["muted"])

    pad = 80 if aspect_ratio == "16:9" else 64
    f_badge = _load_font(26, bold=True)
    f_title = _load_font(54 if aspect_ratio == "16:9" else 48, bold=True)
    f_body = _load_font(34 if aspect_ratio == "16:9" else 32, bold=False)
    f_formula = _load_font(38, bold=True)

    # Header bar
    badge_text = f"SLIDE {slide_num} / {total_slides}"
    badge_w = int(draw.textlength(badge_text, font=f_badge)) + 52
    draw.rounded_rectangle([pad, pad - 12, pad + badge_w, pad + 38], radius=25, fill=(*accent, 255))
    draw.text((pad + 26, pad - 4), badge_text, font=f_badge, fill=(255, 255, 255))
    if lecture_title:
        draw.text((pad + badge_w + 24, pad - 3), lecture_title[:58], font=f_badge, fill=pal["muted"])

    y = pad + 64
    use_split = (layout == "split") or has_img
    if use_split and aspect_ratio == "16:9":
        content_right = int(w * 0.51)
    else:
        content_right = w - pad
    text_area_w = content_right - pad

    # Title
    t_lines = _wrap_text_px(draw, title, f_title, text_area_w, max_lines=2)
    for ln in t_lines:
        draw.text((pad, y), ln, font=f_title, fill=pal["title"])
        y += 68
    y += 16

    # Formula card
    if formula:
        box_h = 92
        draw.rounded_rectangle(
            [pad, y, content_right, y + box_h],
            radius=18,
            fill=(*pal["card"], 245),
            outline=(*accent, 220),
            width=3,
        )
        draw.text((pad + 26, y + 22), formula[:52], font=f_formula, fill=accent)
        y += box_h + 22

    # Bullet cards
    bullets = _extract_bullets(slide, max_items=5)
    bottom_limit = (h - 720 if (use_split and aspect_ratio == "9:16") else h - 110)
    for idx_b, b in enumerate(bullets):
        wrapped = _wrap_text_px(draw, b, f_body, text_area_w - 84, max_lines=3)
        if not wrapped:
            continue
        card_h = 30 + len(wrapped) * 44
        if y + card_h > bottom_limit:
            break
        draw.rounded_rectangle(
            [pad, y, content_right, y + card_h],
            radius=18,
            fill=(*pal["card"], 235),
            outline=(*pal.get("card_border", accent), 140),
            width=2,
        )
        # Numbered accent circle
        cx, cy_b = pad + 32, y + 32
        draw.ellipse([cx - 14, cy_b - 14, cx + 14, cy_b + 14], fill=(*accent, 255))
        num_txt = str(idx_b + 1)
        nw = draw.textlength(num_txt, font=_load_font(20, bold=True))
        draw.text((cx - nw / 2, cy_b - 13), num_txt, font=_load_font(20, bold=True), fill=(255, 255, 255))
        ty = y + 15
        for ln in wrapped:
            draw.text((pad + 62, ty), ln, font=f_body, fill=pal["body"])
            ty += 44
        y += card_h + 16

    # Right (16:9) or Bottom (9:16) visual panel for split / illustrated slides
    if use_split:
        if aspect_ratio == "16:9":
            vx = content_right + 44
            vy = pad + 64
            vw = w - pad - vx
            vh = h - pad - 44 - vy
        else:
            vx = pad
            vy = max(y + 18, h - 690)
            vw = w - pad * 2
            vh = h - 160 - vy
        if vw > 120 and vh > 120:
            if has_img and illustration_path is not None:
                try:
                    art = Image.open(illustration_path)
                    _paste_rounded(img, art, (vx, vy, vw, vh), radius=24, border_color=accent)
                except Exception:
                    pass
            elif layout == "split":
                # Clean procedural tech card when split has no image yet
                draw.rounded_rectangle(
                    [vx, vy, vx + vw, vy + vh],
                    radius=24,
                    fill=(*pal["card"], 220),
                    outline=(*accent, 150),
                    width=3,
                )
                # Decorative geometric diagram lines inside panel
                mx, my = vx + vw // 2, vy + vh // 2
                r_big = min(vw, vh) // 3
                a2 = pal.get("accent2", accent)
                draw.ellipse([mx - r_big, my - r_big, mx + r_big, my + r_big], outline=(*accent, 120), width=4)
                draw.ellipse([mx - int(r_big * 0.65), my - int(r_big * 0.65), mx + int(r_big * 0.65), my + int(r_big * 0.65)], outline=(*a2, 110), width=3)
                for ang in range(0, 360, 60):
                    rad = math.radians(ang)
                    px = mx + int(r_big * math.cos(rad))
                    py = my + int(r_big * math.sin(rad))
                    draw.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(*accent, 220))
                lbl = _wrap_text_px(draw, title, _load_font(34, bold=True), vw - 64, max_lines=3)
                ly = my - (len(lbl) * 44) // 2
                for ln in lbl:
                    lw = draw.textlength(ln, font=_load_font(34, bold=True))
                    draw.text((mx - lw / 2, ly), ln, font=_load_font(34, bold=True), fill=pal["title"])
                    ly += 44

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG")
    return out_path
