# =====================================
# HOME PAGE BANNER ARTWORK
# =====================================

# Tkinter can't draw gradients, soft shadows or smooth curves, so the
# Home page banner is rendered as an image with Pillow

import math
import os

from PIL import Image
from PIL import ImageDraw
from PIL import ImageFilter
from PIL import ImageFont

# Drawn at twice the size, then shrunk, for smooth edges
SUPERSAMPLE = 2

COLOR_PAGE_BG = (241, 244, 249)
COLOR_PRIMARY = (31, 95, 191)
COLOR_SUCCESS = (30, 158, 85)
COLOR_TEXT = (21, 32, 46)
COLOR_LINE = (227, 232, 240)
COLOR_LINE_DARK = (195, 206, 221)
COLOR_SOFT_BLUE = (234, 241, 252)

# Below this width (in unscaled units) only the text is shown
ILLUSTRATION_MIN_WIDTH = 1000

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


def load_font(size, bold=False):

    names = (
        ["calibrib.ttf", "segoeuib.ttf"]
        if bold
        else ["calibri.ttf", "segoeui.ttf"]
    )

    for name in names:

        try:
            return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
        except OSError:
            pass

    return ImageFont.load_default(size)


def text_width(draw, text, font):

    left, _, right, _ = draw.textbbox((0, 0), text, font=font)

    return right - left


def wrap_text(draw, text, font, max_width):

    lines = []
    line = ""

    for word in text.split():

        candidate = f"{line} {word}".strip()

        if line and text_width(draw, candidate, font) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate

    if line:
        lines.append(line)

    return lines


def gradient(width, height):

    # Bilinear upscaling of a 2x2 image gives a smooth diagonal blend
    corners = Image.new("RGB", (2, 2))

    corners.putpixel((0, 0), (12, 33, 64))
    corners.putpixel((1, 0), (28, 86, 176))
    corners.putpixel((0, 1), (20, 58, 118))
    corners.putpixel((1, 1), (52, 128, 236))

    return corners.resize((width, height), Image.BILINEAR).convert("RGBA")


def add_glows(image, glows):

    # Blurring at 1/8 size is far cheaper and looks the same once enlarged
    width, height = image.size

    small = Image.new("RGBA", (max(1, width // 8), max(1, height // 8)))
    draw = ImageDraw.Draw(small)

    for x, y, radius, color in glows:

        x, y, radius = x / 8, y / 8, radius / 8

        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    small = small.filter(ImageFilter.GaussianBlur(max(1, min(small.size) / 10)))

    image.alpha_composite(small.resize((width, height), Image.BILINEAR))


def add_shadow(image, box, radius, blur, offset, opacity):

    x0, y0, x1, y1 = box
    pad = blur * 3

    layer = Image.new("RGBA", (int(x1 - x0 + pad * 2), int(y1 - y0 + pad * 2)))

    ImageDraw.Draw(layer).rounded_rectangle(
        (pad, pad, pad + x1 - x0, pad + y1 - y0),
        radius=radius,
        fill=(5, 18, 40, opacity)
    )

    layer = layer.filter(ImageFilter.GaussianBlur(blur))

    image.alpha_composite(
        layer,
        (int(x0 - pad + offset[0]), int(y0 - pad + offset[1]))
    )


def draw_check(draw, cx, cy, size, width):

    draw.line(
        [
            (cx - size * 0.45, cy + size * 0.02),
            (cx - size * 0.12, cy + size * 0.32),
            (cx + size * 0.48, cy - size * 0.30)
        ],
        fill="white",
        width=int(width),
        joint="curve"
    )


def draw_illustration(image, cx, cy, u):

    card_w, card_h = 260 * u, 330 * u

    left, top = cx - card_w / 2, cy - card_h / 2
    right, bottom = left + card_w, top + card_h

    # Second page tilted behind the main one

    back = Image.new("RGBA", (int(card_w), int(card_h)))

    ImageDraw.Draw(back).rounded_rectangle(
        (0, 0, card_w - 1, card_h - 1),
        radius=20 * u,
        fill=(255, 255, 255, 70)
    )

    back = back.rotate(9, resample=Image.BICUBIC, expand=True)

    image.alpha_composite(
        back,
        (
            int(cx - back.width / 2 - 46 * u),
            int(cy - back.height / 2 + 10 * u)
        )
    )

    add_shadow(image, (left, top, right, bottom), 20 * u, 22 * u, (0, 18 * u), 120)

    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle((left, top, right, bottom), radius=20 * u, fill="white")

    # Header: Word badge and title

    badge = 46 * u

    draw.rounded_rectangle(
        (left + 24 * u, top + 24 * u, left + 24 * u + badge, top + 24 * u + badge),
        radius=12 * u,
        fill=COLOR_PRIMARY
    )

    draw.text(
        (left + 24 * u + badge / 2, top + 24 * u + badge / 2),
        "W",
        font=load_font(int(28 * u), bold=True),
        fill="white",
        anchor="mm"
    )

    def bar(x, y, width, height, color):

        draw.rounded_rectangle(
            (x, y, x + width, y + height),
            radius=height / 2,
            fill=color
        )

    bar(left + 84 * u, top + 32 * u, 118 * u, 12 * u, COLOR_LINE_DARK)
    bar(left + 84 * u, top + 54 * u, 74 * u, 9 * u, COLOR_LINE)

    # Body text

    inner_w = card_w - 48 * u

    bar(left + 24 * u, top + 98 * u, inner_w, 9 * u, COLOR_LINE)
    bar(left + 24 * u, top + 116 * u, inner_w * 0.82, 9 * u, COLOR_LINE)
    bar(left + 24 * u, top + 134 * u, inner_w * 0.6, 9 * u, COLOR_LINE)

    # Screenshot

    shot = (left + 24 * u, top + 160 * u, right - 24 * u, top + 268 * u)

    draw.rounded_rectangle(shot, radius=12 * u, fill=COLOR_SOFT_BLUE)

    sx0, sy0, sx1, sy1 = shot

    draw.ellipse(
        (sx0 + 22 * u, sy0 + 18 * u, sx0 + 44 * u, sy0 + 40 * u),
        fill=(156, 195, 255)
    )

    draw.polygon(
        [
            (sx0 + 12 * u, sy1 - 12 * u),
            (sx0 + 78 * u, sy0 + 42 * u),
            (sx0 + 128 * u, sy1 - 12 * u)
        ],
        fill=(141, 184, 247)
    )

    draw.polygon(
        [
            (sx0 + 86 * u, sy1 - 12 * u),
            (sx0 + 144 * u, sy0 + 30 * u),
            (sx1 - 12 * u, sy1 - 12 * u)
        ],
        fill=(97, 150, 232)
    )

    bar(left + 24 * u, top + 290 * u, inner_w * 0.5, 9 * u, COLOR_LINE)

    # "Done" tick overlapping the top-right corner

    tick_r = 28 * u
    tx, ty = right - 4 * u, top + 4 * u

    add_shadow(
        image,
        (tx - tick_r, ty - tick_r, tx + tick_r, ty + tick_r),
        tick_r, 10 * u, (0, 6 * u), 90
    )

    draw = ImageDraw.Draw(image)

    draw.ellipse(
        (tx - tick_r, ty - tick_r, tx + tick_r, ty + tick_r),
        fill=COLOR_SUCCESS,
        outline="white",
        width=int(5 * u)
    )

    draw_check(draw, tx, ty, 26 * u, 5 * u)

    # Floating "Ready to share" pill

    font = load_font(int(16 * u), bold=True)
    label = "Ready to share"

    pill_h = 46 * u
    pill_w = text_width(draw, label, font) + 64 * u

    px, py = left - 58 * u, bottom - 74 * u

    add_shadow(image, (px, py, px + pill_w, py + pill_h), pill_h / 2, 12 * u, (0, 8 * u), 100)

    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (px, py, px + pill_w, py + pill_h),
        radius=pill_h / 2,
        fill="white"
    )

    dot_r = 11 * u
    dot_x, dot_y = px + 26 * u, py + pill_h / 2

    draw.ellipse(
        (dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r),
        fill=COLOR_SUCCESS
    )

    draw_check(draw, dot_x, dot_y, 11 * u, 2.5 * u)

    draw.text(
        (px + 46 * u, dot_y),
        label,
        font=font,
        fill=COLOR_TEXT,
        anchor="lm"
    )


# Screenshot -> Word document -> shared, drawn under the banner text
FLOW_STEPS = ["Capture", "Generate", "Share"]

FLOW_TILE = 84
FLOW_LINK = 64
FLOW_CAPTION = 30


def flow_size(max_width, u):
    """(unit, height) of the flow, shrunk to fit max_width."""

    natural = (len(FLOW_STEPS) * FLOW_TILE
               + (len(FLOW_STEPS) - 1) * FLOW_LINK) * u

    k = u * min(1, max_width / natural)

    return k, (FLOW_TILE + FLOW_CAPTION) * k


def draw_screenshot_icon(draw, cx, cy, k):

    # A small picture in a frame, with selection corners round it
    x0, y0, x1, y1 = cx - 24 * k, cy - 18 * k, cx + 24 * k, cy + 18 * k

    draw.rounded_rectangle((x0, y0, x1, y1), radius=6 * k, fill="white")

    draw.ellipse(
        (x0 + 8 * k, y0 + 7 * k, x0 + 16 * k, y0 + 15 * k),
        fill=(156, 195, 255)
    )

    draw.polygon(
        [(x0 + 4 * k, y1 - 4 * k), (x0 + 20 * k, y0 + 14 * k),
         (x0 + 32 * k, y1 - 4 * k)],
        fill=(141, 184, 247)
    )

    draw.polygon(
        [(x0 + 22 * k, y1 - 4 * k), (x0 + 34 * k, y0 + 10 * k),
         (x1 - 4 * k, y1 - 4 * k)],
        fill=(97, 150, 232)
    )

    corner = 8 * k
    line = max(1, int(2.5 * k))
    pad = 6 * k

    for sx, sy in ((x0 - pad, y0 - pad), (x1 + pad, y0 - pad),
                   (x0 - pad, y1 + pad), (x1 + pad, y1 + pad)):

        dx = corner if sx < cx else -corner
        dy = corner if sy < cy else -corner

        draw.line([(sx, sy + dy), (sx, sy), (sx + dx, sy)],
                  fill="white", width=line, joint="curve")


def draw_word_icon(draw, cx, cy, k):

    # A page with a folded corner and the Word badge
    x0, y0, x1, y1 = cx - 19 * k, cy - 25 * k, cx + 19 * k, cy + 25 * k
    fold = 11 * k

    draw.polygon(
        [(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)],
        fill="white"
    )

    draw.polygon(
        [(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)],
        fill=COLOR_LINE_DARK
    )

    for i, part in enumerate((0.7, 0.55, 0.7)):

        y = y0 + 30 * k + i * 6 * k

        draw.rounded_rectangle(
            (x0 + 6 * k, y, x0 + 6 * k + (x1 - x0 - 12 * k) * part, y + 3 * k),
            radius=1.5 * k,
            fill=COLOR_LINE
        )

    badge = 22 * k
    bx, by = x0 - 8 * k, y0 + 6 * k

    draw.rounded_rectangle(
        (bx, by, bx + badge, by + badge),
        radius=5 * k,
        fill=COLOR_PRIMARY
    )

    draw.text(
        (bx + badge / 2, by + badge / 2),
        "W",
        font=load_font(int(15 * k), bold=True),
        fill="white",
        anchor="mm"
    )


def draw_share_icon(draw, cx, cy, k):

    # Paper plane with a green tick: the document is ready to send
    draw.polygon(
        [(cx - 24 * k, cy - 2 * k), (cx + 22 * k, cy - 20 * k),
         (cx + 8 * k, cy + 20 * k)],
        fill="white"
    )

    draw.polygon(
        [(cx - 2 * k, cy + 4 * k), (cx + 22 * k, cy - 20 * k),
         (cx + 2 * k, cy + 18 * k)],
        fill=COLOR_LINE_DARK
    )

    r = 10 * k
    tx, ty = cx + 16 * k, cy + 16 * k

    draw.ellipse(
        (tx - r, ty - r, tx + r, ty + r),
        fill=COLOR_SUCCESS,
        outline="white",
        width=max(1, int(2 * k))
    )

    draw_check(draw, tx, ty, 10 * k, 2.2 * k)


def draw_flow(image, x0, y, max_width, u):

    k, _ = flow_size(max_width, u)

    tile = FLOW_TILE * k
    link = FLOW_LINK * k

    overlay = Image.new("RGBA", image.size)
    glass = ImageDraw.Draw(overlay)

    centres = []

    for index in range(len(FLOW_STEPS)):

        left = x0 + index * (tile + link)

        glass.rounded_rectangle(
            (left, y, left + tile, y + tile),
            radius=22 * k,
            fill=(255, 255, 255, 30),
            outline=(255, 255, 255, 80),
            width=max(1, int(1.5 * k))
        )

        centres.append((left + tile / 2, y + tile / 2))

        # Dashed link with an arrowhead to the next tile
        if index < len(FLOW_STEPS) - 1:

            ly = y + tile / 2
            dash, space = 7 * k, 6 * k
            x = left + tile + 10 * k
            end = left + tile + link - 14 * k

            while x < end - 4 * k:

                glass.line(
                    [(x, ly), (min(x + dash, end - 4 * k), ly)],
                    fill=(255, 255, 255, 150),
                    width=max(1, int(2.5 * k))
                )

                x += dash + space

            glass.polygon(
                [(end - 6 * k, ly - 6 * k), (end + 4 * k, ly),
                 (end - 6 * k, ly + 6 * k)],
                fill=(255, 255, 255, 190)
            )

    image.alpha_composite(overlay)

    draw = ImageDraw.Draw(image)

    for (cx, cy), icon in zip(centres, (draw_screenshot_icon,
                                       draw_word_icon,
                                       draw_share_icon)):
        icon(draw, cx, cy, k)

    font = load_font(int(14 * k), bold=True)

    for (cx, _), label in zip(centres, FLOW_STEPS):

        draw.text(
            (cx, y + tile + 18 * k),
            label,
            font=font,
            fill=(201, 218, 245),
            anchor="mm"
        )


def draw_wave(image, u, wave_height):

    width, height = image.size

    def points(amplitude, base, phase):

        steps = 80

        return [
            (
                width * i / steps,
                base - amplitude * math.sin(math.pi * 2 * i / steps * 0.9 + phase)
            )
            for i in range(steps + 1)
        ] + [(width, height), (0, height)]

    overlay = Image.new("RGBA", image.size)

    ImageDraw.Draw(overlay).polygon(
        points(16 * u, height - wave_height * 0.75, 2.2),
        fill=(255, 255, 255, 38)
    )

    image.alpha_composite(overlay)

    ImageDraw.Draw(image).polygon(
        points(18 * u, height - wave_height * 0.5, 0.4),
        fill=COLOR_PAGE_BG
    )


def render_home_banner(width, height, scale, headline, chip_text):

    """Render the banner at width x height real pixels."""

    ss = SUPERSAMPLE
    u = scale * ss

    w, h = int(width * ss), int(height * ss)

    image = gradient(w, h)

    show_illustration = width / scale >= ILLUSTRATION_MIN_WIDTH

    art_cx = w - 240 * u
    wave_height = 70 * u
    content_mid = (h - wave_height) / 2 + 6 * u

    add_glows(image, [
        (art_cx, content_mid, 300 * u, (90, 160, 255, 150)),
        (w * 0.05, h * 0.95, 260 * u, (61, 139, 255, 90)),
        (w * 0.45, -60 * u, 200 * u, (120, 180, 255, 60))
    ])

    # Decorative rings and dot grid behind the illustration

    overlay = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(overlay)

    if show_illustration:

        for radius, alpha in ((235 * u, 34), (300 * u, 20)):

            draw.ellipse(
                (art_cx - radius, content_mid - radius,
                 art_cx + radius, content_mid + radius),
                outline=(255, 255, 255, alpha),
                width=int(2 * u)
            )

        gap = 22 * u
        dot = 2.2 * u

        for row in range(6):
            for column in range(4):

                x = art_cx + 170 * u + column * gap
                y = content_mid + 60 * u + row * gap

                draw.ellipse(
                    (x - dot, y - dot, x + dot, y + dot),
                    fill=(255, 255, 255, 55)
                )

    image.alpha_composite(overlay)

    if show_illustration:
        draw_illustration(image, art_cx, content_mid, u)

    # Text block

    draw = ImageDraw.Draw(image)

    x0 = 56 * u

    text_right = (art_cx - 240 * u) if show_illustration else (w - 56 * u)
    max_text = max(260 * u, text_right - x0)

    chip_font = load_font(int(13 * u), bold=True)
    body_font = load_font(int(18 * u))

    headline_size = 60

    while True:

        headline_font = load_font(int(headline_size * u), bold=True)

        widest = max(
            text_width(draw, f"{headline},", headline_font),
            text_width(draw, "welcome to Document Creation", headline_font)
        )

        if widest <= max_text or headline_size <= 30:
            break

        headline_size -= 2

    line_h = headline_size * 1.12 * u

    body_lines = wrap_text(
        draw,
        "Build polished OEM design documents and release notes from "
        "your screenshots.",
        body_font,
        min(max_text, 520 * u)
    )

    chip_h = 34 * u
    _, flow_h = flow_size(max_text, u)

    total = (
        chip_h + 26 * u
        + line_h * 2
        + 20 * u + len(body_lines) * 28 * u
        + 36 * u + flow_h
    )

    y = content_mid - total / 2

    # Greeting chip

    chip_text = chip_text.upper()
    chip_w = text_width(draw, chip_text, chip_font) + 52 * u

    overlay = Image.new("RGBA", image.size)

    ImageDraw.Draw(overlay).rounded_rectangle(
        (x0, y, x0 + chip_w, y + chip_h),
        radius=chip_h / 2,
        fill=(255, 255, 255, 34),
        outline=(255, 255, 255, 60),
        width=max(1, int(1 * u))
    )

    image.alpha_composite(overlay)

    draw = ImageDraw.Draw(image)

    dot_r = 4 * u

    draw.ellipse(
        (x0 + 18 * u - dot_r, y + chip_h / 2 - dot_r,
         x0 + 18 * u + dot_r, y + chip_h / 2 + dot_r),
        fill=(110, 231, 160)
    )

    draw.text(
        (x0 + 32 * u, y + chip_h / 2),
        chip_text,
        font=chip_font,
        fill=(214, 228, 250),
        anchor="lm"
    )

    y += chip_h + 26 * u

    # Headline

    draw.text((x0, y), f"{headline},", font=headline_font, fill="white")

    y += line_h

    draw.text(
        (x0, y),
        "welcome to Document Creation",
        font=headline_font,
        fill=(156, 199, 255)
    )

    y += line_h + 20 * u

    for line in body_lines:

        draw.text((x0, y), line, font=body_font, fill=(201, 218, 245))

        y += 28 * u

    y += 36 * u

    draw_flow(image, x0, y, max_text, u)

    draw_wave(image, u, wave_height)

    return image.convert("RGB").resize((int(width), int(height)), Image.LANCZOS)
