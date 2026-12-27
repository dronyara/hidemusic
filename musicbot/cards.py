"""«Сейчас слушает» cards, drawn with Pillow."""

import colorsys
import io
import unicodedata
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

FONTS = Path(__file__).with_name("assets") / "fonts"
W, H = 1200, 600

THEMES = {
    "spotify": "Spotify",
    "glass": "Стекло",
    "minimal": "Минимал",
    "neon": "Неон",
    "custom": "Своя",
}


@dataclass
class CardData:
    name: str
    title: str
    artist: str
    album: str | None = None
    cover: bytes | None = None
    avatar: bytes | None = None
    progress: float | None = None  # 0..1 when known
    elapsed: str | None = None
    total: str | None = None
    caption: str = "сейчас слушает"
    badge: "Badge | None" = None  # where the user listens: Spotify, Lane, their own app…
    lyrics: list[str] | None = None  # 1..4 synced/plain lines for split lyrics layout
    lyric_active: int = -1  # index of the currently playing line inside `lyrics`


@dataclass
class Badge:
    name: str
    color: tuple[int, int, int]
    icon: bytes | None = None  # an uploaded icon for an app that isn't in the list


def _icon(data: bytes | None, size: int) -> Image.Image | None:
    if not data:
        return None
    try:
        image = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None
    image = ImageOps.fit(image, (size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def draw_badge(canvas: Image.Image, draw, x: int, y: int, badge: "Badge", light: bool = True,
               align: str = "right", size: int = 40) -> None:
    """A pill with the app's icon (or a colored dot with its first letter) and its name.
    `x` is the right edge for align="right", the left edge otherwise."""
    font = _font(700, int(size * 0.62))
    name = _fit(draw, badge.name, font, 360)
    width = size + 14 + int(draw.textlength(name, font=font)) + 22
    height = size + 12
    left = x - width if align == "right" else x
    draw.rounded_rectangle((left, y, left + width, y + height), height // 2,
                           fill=(0, 0, 0, 95) if light else (255, 255, 255, 170))
    ix, iy = left + 6, y + 6
    if icon := _icon(badge.icon, size):
        canvas.paste(icon, (ix, iy), icon)
    else:
        draw.ellipse((ix, iy, ix + size, iy + size), fill=badge.color)
        bright = sum(badge.color) / 3 > 170
        draw.text((ix + size / 2, iy + size / 2), (badge.name[:1] or "?").upper(), font=_font(800, int(size * 0.55)),
                  fill=(20, 20, 24) if bright else "white", anchor="mm")
    draw.text((ix + size + 14, y + height / 2), name, font=font,
              fill="white" if light else (24, 24, 28), anchor="lm")


@lru_cache(maxsize=32)
def _font(weight: int, size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONTS / f"Manrope-{weight}.ttf"), size)
    font.fallback_weight = weight  # what Draw needs to pick a fallback font of the same look
    return font


# Manrope has Latin and Cyrillic only. Japanese, Chinese and Korean come from Noto Sans CJK
# (fonts-noto-cjk in the Docker image); on a Windows dev machine from its own fonts.
_CJK = {
    "bold": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "C:/Windows/Fonts/YuGothB.ttc",
             "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/msyhbd.ttc"],
    "regular": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "C:/Windows/Fonts/YuGothM.ttc",
                "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/msyh.ttc"],
}


@lru_cache(maxsize=32)
def _fallbacks(weight: int, size: int) -> tuple[ImageFont.FreeTypeFont, ...]:
    return tuple(ImageFont.truetype(path, size) for path in _CJK["bold" if weight >= 700 else "regular"]
                 if Path(path).exists())


def _glyph(font: ImageFont.FreeTypeFont, char: str) -> bytes:
    image = Image.new("L", (font.size * 2, font.size * 2))
    ImageDraw.Draw(image).text((0, 0), char, font=font, fill=255)
    return image.tobytes()


@lru_cache(maxsize=64)
def _missing_glyph(font: ImageFont.FreeTypeFont) -> bytes:
    """What the font draws for a character it doesn't have (a private-use one)."""
    return _glyph(font, "\ue000")


@lru_cache(maxsize=8192)
def _has(font: ImageFont.FreeTypeFont, char: str) -> bool:
    return char.isspace() or _glyph(font, char) != _missing_glyph(font)


def _runs(text: str, font: ImageFont.FreeTypeFont) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """The text split into pieces, each with a font that has its characters."""
    fallbacks = _fallbacks(font.fallback_weight, font.size)
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for char in text:
        use = font
        if fallbacks and not _has(font, char):
            # The first font that has it; none: the main font's box, as before.
            use = next((f for f in fallbacks if _has(f, char)), font)
        if runs and runs[-1][1] is use:
            runs[-1] = (runs[-1][0] + char, use)
        else:
            runs.append((char, use))
    return runs


class Draw(ImageDraw.ImageDraw):
    """ImageDraw that falls back to a CJK font for characters Manrope lacks: «アメリカの女王» isn't boxes."""

    def text(self, xy, text, fill=None, font=None, anchor=None, *args, **kwargs):
        if isinstance(text, str):
            text = unicodedata.normalize("NFC", text)
        if not text or not hasattr(font, "fallback_weight"):
            return super().text(xy, text, fill, font, anchor, *args, **kwargs)
        runs = _runs(text, font)
        if len(runs) == 1 and runs[0][1] is font:
            return super().text(xy, text, fill, font, anchor, *args, **kwargs)
        anchor = anchor or "la"
        total = sum(super(Draw, self).textlength(piece, font=f) for piece, f in runs)
        x, y = xy
        x -= {"l": 0, "m": total / 2, "r": total}.get(anchor[0], 0)
        for piece, f in runs:
            super().text((x, y), piece, fill, f, "l" + anchor[1], *args, **kwargs)
            x += super().textlength(piece, font=f)

    def textlength(self, text, font=None, *args, **kwargs):
        if isinstance(text, str):
            text = unicodedata.normalize("NFC", text)
        if not hasattr(font, "fallback_weight"):
            return super().textlength(text, font, *args, **kwargs)
        return sum(super(Draw, self).textlength(piece, font=f) for piece, f in _runs(text, font))


def _open(data: bytes | None) -> Image.Image | None:
    if not data:
        return None
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None


def _square(image: Image.Image, size: int) -> Image.Image:
    return ImageOps.fit(image, (size, size), Image.LANCZOS)


def _rounded(image: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width-1, image.height-1), radius, fill=255)
    out = image.convert("RGBA")
    out.putalpha(mask)
    return out


def _paste(canvas: Image.Image, image: Image.Image, position: tuple[int, int]) -> None:
    """Pastes an RGBA image onto the RGB canvas using its transparency."""
    canvas.paste(image, position, image)


def _circle(image: Image.Image, size: int) -> Image.Image:
    out = _square(image, size).convert("RGBA")
    mask = Image.new("L", (size*3, size*3), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size*3-1, size*3-1), fill=255)
    out.putalpha(mask.resize(out.size, Image.Resampling.LANCZOS))
    return out


def _accent(cover: Image.Image | None, fallback=(139, 92, 246)) -> tuple[int, int, int]:
    """The most vivid of the cover's main colors, brightened enough to read on dark."""
    if not cover:
        return fallback
    small = cover.resize((64, 64)).quantize(6).convert("RGB")
    colors = sorted(small.getcolors(64 * 64), reverse=True)
    best = max(colors, key=lambda c: colorsys.rgb_to_hsv(*[v / 255 for v in c[1]])[1] * (c[0] ** 0.3))[1]
    h, s, v = colorsys.rgb_to_hsv(*[x / 255 for x in best])
    r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.45), max(v, 0.75))
    return int(r * 255), int(g * 255), int(b * 255)


def cover_colors(cover: Image.Image | None, fallback=(139, 92, 246)) -> tuple[tuple, tuple]:
    """Two colors for a gradient «like the cover»: its main color and the most different of the others."""
    if not cover:
        return fallback, tuple(c // 3 for c in fallback)
    small = cover.convert("RGB").resize((64, 64)).quantize(5).convert("RGB")
    colors = sorted(small.getcolors(64 * 64), reverse=True)
    first = colors[0][1]
    second = max(colors[1:] or colors, key=lambda c: sum(abs(a - b) for a, b in zip(c[1], first)) * c[0] ** 0.3)[1]
    return tuple(first), tuple(second)


def _luminance(color) -> float:
    def channel(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in color[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def readable(accent: tuple[int, int, int], canvas: Image.Image, light: bool) -> tuple[int, int, int]:
    """The accent, unless it melts into the background (an orange cover on an orange gradient):
    then a pale warm or a deep color that reads on it."""
    ground = canvas.convert("RGB").resize((1, 1), Image.BOX).getpixel((0, 0))
    a, b = _luminance(accent), _luminance(ground)
    if (max(a, b) + 0.05) / (min(a, b) + 0.05) >= 2.2:
        return accent
    return (255, 232, 190) if light else (60, 36, 20)


def _fit(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> str:
    """Cuts the text with an ellipsis to fit the width."""
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _placeholder(size: int, color) -> Image.Image:
    """A cover for tracks without one: a note drawn with shapes (the font has no ♪)."""
    image = Image.new("RGB", (size, size), color)
    draw = ImageDraw.Draw(image)
    s = size / 100
    draw.ellipse((30 * s, 58 * s, 50 * s, 74 * s), fill="white")          # note head
    draw.rectangle((45 * s, 26 * s, 50 * s, 66 * s), fill="white")        # stem
    draw.polygon([(50 * s, 26 * s), (70 * s, 34 * s), (70 * s, 42 * s), (50 * s, 35 * s)], fill="white")  # flag
    return image


def _text_block(draw, x, y, width, card: CardData, colors: dict, sizes=(54, 38, 30)) -> int:
    """Title, artist, album; returns the y after the block."""
    title_font, artist_font, album_font = _font(800, sizes[0]), _font(700, sizes[1]), _font(500, sizes[2])
    draw.text((x, y), _fit(draw, card.title, title_font, width), font=title_font, fill=colors["title"])
    y += sizes[0] + 14
    if card.artist:
        draw.text((x, y), _fit(draw, card.artist, artist_font, width), font=artist_font, fill=colors["artist"])
        y += sizes[1] + 12
    if card.album:
        draw.text((x, y), _fit(draw, card.album, album_font, width), font=album_font, fill=colors["album"])
        y += sizes[2] + 12
    return y


def _progress(draw, x, y, width, card: CardData, track_color, fill_color, text_color) -> None:
    if card.progress is None:
        return
    draw.rounded_rectangle((x, y, x + width, y + 8), 4, fill=track_color)
    draw.rounded_rectangle((x, y, x + max(8, int(width * card.progress)), y + 8), 4, fill=fill_color)
    small = _font(500, 24)
    if card.elapsed:
        draw.text((x, y + 20), card.elapsed, font=small, fill=text_color)
    if card.total:
        draw.text((x + width, y + 20), card.total, font=small, fill=text_color, anchor="ra")


def _header(canvas: Image.Image, draw, card: CardData, x, y, color, avatar_size=96) -> None:
    avatar = _open(card.avatar)
    if avatar:
        _paste(canvas, _circle(avatar, avatar_size), (x, y))
    else:
        draw.ellipse((x, y, x + avatar_size, y + avatar_size), fill=(255, 255, 255, 60))
        draw.text((x + avatar_size / 2, y + avatar_size / 2), (card.name[:1] or "?").upper(),
                  font=_font(800, 44), fill="white", anchor="mm")
    tx = x + avatar_size + 28
    draw.text((tx, y + 2), _fit(draw, card.name, _font(800, 44), W - tx - 60), font=_font(800, 44), fill=color)
    draw.text((tx, y + 52), card.caption, font=_font(700, 34), fill=color)


def _spotify(card: CardData) -> Image.Image:
    green, dark_green = (30, 215, 96), (24, 172, 77)
    canvas = Image.new("RGB", (W, H), green)
    draw = Draw(canvas, "RGBA")  # on an RGB canvas this blends translucent fills
    _header(canvas, draw, card, 60, 46, "white")
    draw.rounded_rectangle((30, 200, W - 30, H - 30), 28, fill=dark_green)
    cover = _open(card.cover) or _placeholder(300, (20, 120, 60))
    _paste(canvas, _square(cover, 300).convert("RGBA"), (66, 236))
    x = 400
    _text_block(draw, x, 252, W - x - 70, card,
                {"title": "white", "artist": (230, 255, 236), "album": (200, 240, 212)})
    _progress(draw, x, 470, W - x - 70, card, (255, 255, 255, 70), "white", (225, 250, 232))
    return canvas


def _glass(card: CardData) -> Image.Image:
    cover = _open(card.cover)
    accent = _accent(cover)
    if cover:
        bg = _square(cover, W).crop((0, (W - H) // 2, W, (W + H) // 2)); bg = blur(bg, 40)
        canvas = Image.blend(bg, Image.new("RGB", (W, H), (10, 10, 16)), 0.55)
    else:
        canvas = Image.new("RGB", (W, H), (20, 20, 28))
    draw = Draw(canvas, "RGBA")  # on an RGB canvas this blends translucent fills
    draw.rounded_rectangle((40, 40, W - 40, H - 40), 32, fill=(255, 255, 255, 26), outline=(255, 255, 255, 50), width=2)
    art = cover or _placeholder(420, accent)
    _paste(canvas, _square(art, 420).convert("RGBA"), (90, 90))
    x = 560
    avatar = _open(card.avatar)
    if avatar:
        _paste(canvas, _circle(avatar, 56), (x, 104))
    draw.text((x + (72 if avatar else 0), 116), f"{card.name} · {card.caption}",
              font=_font(700, 28), fill=(255, 255, 255, 200))
    _text_block(draw, x, 200, W - x - 90, card,
                {"title": "white", "artist": (235, 235, 245), "album": (190, 190, 205)})
    _progress(draw, x, 450, W - x - 90, card, (255, 255, 255, 60), accent, (220, 220, 230))
    return canvas


def _minimal(card: CardData) -> Image.Image:
    cover = _open(card.cover)
    accent = _accent(cover, (30, 30, 30))
    canvas = Image.new("RGB", (W, H), (246, 246, 248))
    draw = Draw(canvas, "RGBA")  # on an RGB canvas this blends translucent fills
    draw.rectangle((0, 0, 14, H), fill=accent)
    art = cover or _placeholder(400, accent)
    _paste(canvas, _square(art, 400).convert("RGBA"), (W - 460, 100))
    x, width = 80, W - 460 - 80 - 60
    draw.text((x, 96), card.caption.upper(), font=_font(800, 24), fill=accent)
    draw.text((x, 132), _fit(draw, card.name, _font(700, 32), width), font=_font(700, 32), fill=(90, 90, 100))
    _text_block(draw, x, 230, width, card,
                {"title": (17, 17, 20), "artist": (60, 60, 70), "album": (130, 130, 140)})
    _progress(draw, x, 450, width, card, (220, 220, 226), accent, (120, 120, 130))
    return canvas


def _neon(card: CardData) -> Image.Image:
    cover = _open(card.cover)
    accent = _accent(cover, (236, 72, 153))
    canvas = Image.new("RGB", (W, H), (8, 8, 14))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-200, -260, 700, 640), fill=(*accent, 110))
    glow = blur(glow, 120)
    canvas.paste(glow, (0, 0), glow)
    draw = Draw(canvas, "RGBA")  # on an RGB canvas this blends translucent fills
    art = cover or _placeholder(360, accent)
    frame = Image.new("RGBA", (380, 380), (*accent, 255))
    _paste(canvas, _rounded(frame.convert("RGB"), 26), (70, 110))
    _paste(canvas, _square(art, 360).convert("RGBA"), (80, 120))
    x = 520
    _header(canvas, draw, card, x, 70, "white", avatar_size=72)
    _text_block(draw, x, 210, W - x - 70, card,
                {"title": "white", "artist": accent, "album": (170, 170, 190)})
    _progress(draw, x, 470, W - x - 70, card, (255, 255, 255, 40), accent, (190, 190, 210))
    return canvas


_RENDERERS = {"spotify": _spotify, "glass": _glass, "minimal": _minimal, "neon": _neon}


# ---------- «Своя» card: everything from the user's style ----------
DEFAULT_STYLE = {
    "format": "wide",        # wide 1200×600 | square 1080×1080
    "layout": "left",        # cover left | right | center (above the text)
    "bg": "cover",           # color | gradient | cover (the track's, blurred) | image (uploaded)
    "color1": "#7c3aed",
    "color2": "#db2777",
    "angle": 135,            # gradient direction in degrees, like CSS: 90 = left to right
    "blur": 45,              # 0..100, for cover and image backgrounds
    "dim": 40,               # 0..90 % darkening (lightening with dark text)
    "panel": True,           # a glass panel under the content
    "panelOpacity": 16,      # 0..100 %
    "panelColor": "auto",    # auto (white glass) | cover (a gradient of the cover's colors) | #rrggbb
    "accent": "auto",        # auto (from the cover) | #rrggbb
    "text": "light",         # light | dark
    "radius": 24,            # cover corners, 0..60
    "showHeader": True,      # avatar, name, caption
    "showAlbum": True,
    "showProgress": True,
    "showTime": True,
    "showBadge": True,       # where the user listens, top right
    "caption": "сейчас слушает",
    "elements": None,        # a free layout from the editor (layout.py); None: the options above
    "lyricsSide": "left",    # left | right
    "lyricsLines": 4,        # 3..5 lines on split lyrics cards
    "lyricsSize": "md",      # sm | md | lg
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_CHOICES = {"format": ("wide", "square"), "layout": ("left", "right", "center"),
            "bg": ("color", "gradient", "cover", "image"), "text": ("light", "dark"),
            "lyricsSide": ("left", "right"), "lyricsSize": ("sm", "md", "lg")}
_RANGES = {"blur": (0, 100), "dim": (0, 90), "panelOpacity": (0, 100), "radius": (0, 60), "angle": (0, 360),
           "lyricsLines": (3, 5)}


def normalize_style(raw: dict | None) -> dict:
    """A complete, valid style: unknown or broken values fall back to the defaults."""
    style = dict(DEFAULT_STYLE)
    for key, value in (raw or {}).items():
        if key in _CHOICES and value in _CHOICES[key]:
            style[key] = value
        elif key in _RANGES and isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            low, high = _RANGES[key]
            style[key] = int(min(max(value, low), high))
        elif key in ("color1", "color2") and isinstance(value, str) and _HEX.match(value):
            style[key] = value.lower()
        elif key == "accent" and isinstance(value, str) and (value == "auto" or _HEX.match(value)):
            style[key] = value.lower()
        elif key == "panelColor" and isinstance(value, str) and (value in ("auto", "cover") or _HEX.match(value)):
            style[key] = value.lower()
        elif key.startswith("show") and key in DEFAULT_STYLE or key == "panel":
            style[key] = bool(value)
        elif key == "caption" and isinstance(value, str):
            style[key] = value.strip()[:32]
        elif key == "elements" and isinstance(value, list):
            style[key] = value  # checked against the card size when drawn (layout.normalize)
    return style


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def blur(image: Image.Image, radius: float) -> Image.Image:
    """A Gaussian blur done on a quarter-size copy: looks the same for big radii, many times faster."""
    if radius < 6:
        return image.filter(ImageFilter.GaussianBlur(radius))
    w, h = image.size
    small = image.resize((max(1, w // 4), max(1, h // 4)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius / 4))
    return small.resize((w, h), Image.BICUBIC)


def _gradient(size: tuple[int, int], color1: str, color2: str, angle: int) -> Image.Image:
    """color1 to color2 in the CSS sense of `angle`: 180 is top to bottom, 90 left to right."""
    w, h = size
    color1 = _rgb(color1) if isinstance(color1, str) else color1
    color2 = _rgb(color2) if isinstance(color2, str) else color2
    side = int((w * w + h * h) ** 0.5) + 2
    # linear_gradient("L") runs from black at the top to white at the bottom, which is 180°.
    mask = Image.linear_gradient("L").resize((side, side)).rotate(180 - angle, resample=Image.BICUBIC)
    mask = mask.crop(((side - w) // 2, (side - h) // 2, (side - w) // 2 + w, (side - h) // 2 + h))
    return Image.composite(Image.new("RGB", size, color2), Image.new("RGB", size, color1), mask)


def _background(size: tuple[int, int], style: dict, cover: Image.Image | None, image: Image.Image | None) -> Image.Image:
    if style["bg"] == "color":
        return Image.new("RGB", size, _rgb(style["color1"]))
    if style["bg"] == "gradient":
        return _gradient(size, style["color1"], style["color2"], style.get("angle", 135))
    source = image if style["bg"] == "image" and image else cover
    if not source:
        return Image.new("RGB", size, _rgb(style["color1"]))
    radius = style["blur"] * 0.8
    if radius >= 6:
        # Blurred anyway: fit, blur and dim a quarter-size copy, then scale it up once.
        w, h = size
        bg = ImageOps.fit(source, (max(1, w // 4), max(1, h // 4)), Image.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(radius / 4)).resize(size, Image.BICUBIC)
    else:
        bg = ImageOps.fit(source, size, Image.LANCZOS)
        if radius:
            bg = blur(bg, radius)
    if style["dim"]:
        tint = (0, 0, 0) if style["text"] == "light" else (255, 255, 255)
        bg = Image.blend(bg, Image.new("RGB", size, tint), style["dim"] / 100)
    return bg


def custom_palette(style: dict, cover: bytes | None, background: bytes | None) -> tuple[tuple[int, int], dict, bool]:
    """(size, palette, light) of a «Своя» card, for the free layout editor."""
    style = normalize_style(style)
    size = (1200, 600) if style["format"] == "wide" else (1080, 1080)
    picture = _open(cover)
    light = style["text"] == "light"
    accent = _rgb(style["accent"]) if style["accent"] != "auto" else _accent(picture)
    if style["accent"] == "auto":
        small = {**style, "blur": style["blur"]}
        accent = readable(accent, _background((size[0] // 4, size[1] // 4), small, picture, _open(background)), light)
    one, two = cover_colors(picture)
    palette = {"title": (255, 255, 255) if light else (17, 17, 22), "body": (236, 236, 244) if light else (45, 45, 55),
               "muted": (255, 255, 255, 60) if light else (0, 0, 0, 40), "accent": accent, "cover": one, "cover2": two}
    return size, palette, light


def render_custom(card: CardData, style: dict, background: bytes | None = None) -> bytes:
    style = normalize_style(style)
    size = (1200, 600) if style["format"] == "wide" else (1080, 1080)
    w, h = size
    cover = _open(card.cover)
    accent = _rgb(style["accent"]) if style["accent"] != "auto" else _accent(cover)
    light = style["text"] == "light"
    colors = {"title": (255, 255, 255) if light else (17, 17, 22),
              "artist": (236, 236, 244) if light else (45, 45, 55),
              "album": (196, 196, 210) if light else (95, 95, 108)}
    muted = (255, 255, 255, 60) if light else (0, 0, 0, 40)

    canvas = _background(size, style, cover, _open(background))
    if style["accent"] == "auto":
        accent = readable(accent, canvas, light)
    if style["elements"] is not None:
        from . import layout  # layout builds on this module
        one, two = cover_colors(cover)
        data = layout.Data(
            size, {"title": colors["title"], "body": colors["artist"], "muted": muted, "accent": accent,
                   "cover": one, "cover2": two}, light,
            fields={"title": card.title, "artist": card.artist, "album": card.album or "", "name": card.name,
                    "caption": card.caption if card.caption != "сейчас слушает" else (style["caption"] or card.caption)},
            images={"cover": card.cover, "avatar": card.avatar},
            progress=(card.progress, card.elapsed or "", card.total or "") if card.progress is not None else None,
            badge=card.badge,
        )
        layout.draw_elements(canvas, layout.normalize(style["elements"], size), data)
        return layout.jpeg(canvas)
    draw = Draw(canvas, "RGBA")
    pad = 56
    if style["panel"] and style["panelOpacity"]:
        alpha = int(style["panelOpacity"] / 100 * 255)
        box = (28, 28, w - 28, h - 28)
        if style["panelColor"] == "auto":
            fill = (255, 255, 255, alpha) if light else (255, 255, 255, min(255, alpha * 3))
            draw.rounded_rectangle(box, 30, fill=fill, outline=(255, 255, 255, min(80, alpha + 20)) if light else None, width=2)
        else:
            # the user's color, or the cover's two colors as a gradient
            pw, ph = box[2] - box[0], box[3] - box[1]
            layer = (_gradient((pw, ph), *cover_colors(cover), 135) if style["panelColor"] == "cover"
                     else Image.new("RGB", (pw, ph), _rgb(style["panelColor"])))
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), 30, fill=alpha)
            canvas.paste(layer, box[:2], mask)

    center = style["layout"] == "center"
    top = pad
    if style["showHeader"]:
        caption = card.caption if card.caption != "сейчас слушает" else (style["caption"] or card.caption)
        avatar = _open(card.avatar)
        size_a = 72
        if center:
            line = f"{card.name} · {caption}"
            draw.text((w / 2, top + 8), _fit(draw, line, _font(700, 32), w - 2 * pad), font=_font(700, 32), fill=colors["artist"], anchor="ma")
            top += 70
        else:
            x = pad
            if avatar:
                _paste(canvas, _circle(avatar, size_a), (x, top))
                x += size_a + 22
            draw.text((x, top + 2), _fit(draw, card.name, _font(800, 34), w - x - pad), font=_font(800, 34), fill=colors["title"])
            draw.text((x, top + 42), caption, font=_font(700, 26), fill=accent)
            top += size_a + 34

    area_h = h - pad - top
    progress_h = 70 if style["showProgress"] and card.progress is not None else 0
    radius = style["radius"]

    if center:
        text_h = 64 + 50 + (44 if style["showAlbum"] and card.album else 0) + progress_h
        art = max(120, min(area_h - text_h - 24, w - 2 * pad))
        ax = (w - art) // 2
        _paste(canvas, _square(cover or _placeholder(art, accent), art).convert("RGBA"), (ax, top))
        y = top + art + 28
        tx, tw, anchor = w / 2, w - 2 * pad, "ma"
    else:
        art = min(area_h, int(w * (0.42 if style["format"] == "wide" else 0.5)))
        top += (area_h - art) // 2  # the cover sits in the middle of the free space
        ax = pad if style["layout"] == "left" else w - pad - art
        _paste(canvas, _square(cover or _placeholder(art, accent), art).convert("RGBA"), (ax, top))
        tx = ax + art + 44 if style["layout"] == "left" else pad
        tw = w - tx - pad if style["layout"] == "left" else ax - pad - 44
        text_h = 64 + 50 + (44 if style["showAlbum"] and card.album else 0) + progress_h
        y = top + max(0, (art - text_h) // 2)
        anchor = "la"

    def line(text: str, font, color, step: int) -> None:
        nonlocal y
        draw.text((tx, y), _fit(draw, text, font, tw), font=font, fill=color, anchor=anchor)
        y += step

    line(card.title, _font(800, 52), colors["title"], 64)
    if card.artist:
        line(card.artist, _font(700, 36), colors["artist"], 50)
    if style["showAlbum"] and card.album:
        line(card.album, _font(500, 28), colors["album"], 44)

    if progress_h:
        y += 10
        bar_x = tx - tw / 2 if center else tx
        draw.rounded_rectangle((bar_x, y, bar_x + tw, y + 8), 4, fill=muted)
        draw.rounded_rectangle((bar_x, y, bar_x + max(8, tw * card.progress), y + 8), 4, fill=accent)
        if style["showTime"]:
            small = _font(500, 24)
            if card.elapsed:
                draw.text((bar_x, y + 18), card.elapsed, font=small, fill=colors["album"])
            if card.total:
                draw.text((bar_x + tw, y + 18), card.total, font=small, fill=colors["album"], anchor="ra")

    if style["showBadge"] and card.badge:
        draw_badge(canvas, draw, w - 36, 32, card.badge, light, size=36)

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


# Where the badge goes on the ready-made themes: the free top right corner, on a light or dark ground.
_BADGE_SPOT = {"spotify": (W - 30, 24, True), "glass": (W - 60, 56, True), "minimal": (W - 60, 28, False),
               "neon": (W - 30, 20, True)}


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int,
                max_lines: int = 2) -> list[str]:
    """Word-wraps `text` into at most `max_lines` lines fitting `width`."""
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    for i, word in enumerate(words):
        candidate = f"{cur} {word}".strip()
        if not cur or draw.textlength(candidate, font=font) <= width:
            cur = candidate
        else:
            if len(lines) == max_lines - 1:
                cur = _fit(draw, f"{cur} {' '.join(words[i:])}", font, width)
                break
            lines.append(_fit(draw, cur, font, width))
            cur = word
    if cur:
        lines.append(_fit(draw, cur, font, width))
    return lines[:max_lines]


def _render_split_lyrics(card: CardData, theme: str, style: dict | None, background: bytes | None) -> bytes:
    """Split 1200x600 card: synced lyrics on the left, track + cover + timecode on the right."""
    cover = _open(card.cover)
    light = True
    panel_fill = (255, 255, 255, 24)
    panel_outline = (255, 255, 255, 45)
    accent = _accent(cover)

    if theme == "spotify":
        canvas = Image.new("RGB", (W, H), (30, 215, 96))
        panel_fill = (24, 172, 77, 255)
        panel_outline = None
        accent = (255, 255, 255)
    elif theme == "minimal":
        light = False
        accent = _accent(cover, (30, 30, 30))
        canvas = Image.new("RGB", (W, H), (246, 246, 248))
        panel_fill = (0, 0, 0, 12)
        panel_outline = (0, 0, 0, 22)
    elif theme == "neon":
        accent = _accent(cover, (236, 72, 153))
        canvas = Image.new("RGB", (W, H), (12, 12, 20))
        panel_fill = (255, 255, 255, 16)
        panel_outline = (*accent, 110)
    elif theme == "custom":
        st = normalize_style(style)
        light = st["text"] == "light"
        canvas = _background((W, H), st, cover, _open(background))
        accent = _rgb(st["accent"]) if st["accent"] != "auto" else readable(_accent(cover), canvas, light)
        panel_fill = (0, 0, 0, 90) if light else (255, 255, 255, 165)
        panel_outline = (255, 255, 255, 40) if light else (0, 0, 0, 25)
    else:  # glass
        if cover:
            bg = _square(cover, W).crop((0, (W - H) // 2, W, (W + H) // 2))
            bg = blur(bg, 40)
            canvas = Image.blend(bg, Image.new("RGB", (W, H), (10, 10, 16)), 0.55)
        else:
            canvas = Image.new("RGB", (W, H), (20, 20, 28))

    draw = Draw(canvas, "RGBA")
    if theme == "minimal":
        draw.rectangle((0, 0, 14, H), fill=accent)

    title_col = (255, 255, 255) if light else (17, 17, 22)
    artist_col = (230, 235, 242) if light else (60, 60, 70)
    album_col = (200, 210, 220, 210) if light else (120, 120, 132)
    muted_bar = (255, 255, 255, 65) if light else (0, 0, 0, 35)
    dim_lyric = (255, 255, 255, 92) if light else (24, 24, 32, 80)

    st = normalize_style(style)
    lyrics_right = st["lyricsSide"] == "right"
    max_lyrics = st["lyricsLines"]
    size_map = {"sm": (26, 21, 32, 26, 16), "md": (30, 25, 38, 32, 22), "lg": (35, 29, 44, 36, 24)}
    a_sz, o_sz, a_step, o_step, gap = size_map[st["lyricsSize"]]

    # Lyrics panel (left or right half)
    ly, lw, lh = 40, 545, 520
    lx = (W - 40 - lw) if lyrics_right else 40
    draw.rounded_rectangle((lx, ly, lx + lw, ly + lh), 28, fill=panel_fill, outline=panel_outline, width=2 if panel_outline else 0)

    pad_x = 38
    text_w = lw - pad_x * 2 - 14
    active_font = _font(800, a_sz)
    other_font = _font(700, o_sz)
    blocks: list[tuple[bool, list[str], ImageFont.FreeTypeFont, int]] = []
    for i, raw_line in enumerate((card.lyrics or [])[:max_lyrics]):
        is_active = i == card.lyric_active
        font = active_font if is_active else other_font
        wrapped = _wrap_lines(draw, raw_line, font, text_w, max_lines=2)
        if wrapped:
            step = a_step if is_active else o_step
            blocks.append((is_active, wrapped, font, step))

    total_h = sum(len(b[1]) * b[3] for b in blocks) + max(0, len(blocks) - 1) * gap
    cur_y = ly + max(28, (lh - total_h) // 2)
    for is_active, wrapped, font, step in blocks:
        block_h = len(wrapped) * step
        if is_active:
            draw.rounded_rectangle((lx + 20, cur_y + 4, lx + 26, cur_y + block_h - 4), 3, fill=accent)
        col = title_col if is_active else dim_lyric
        for ln in wrapped:
            draw.text((lx + pad_x + 6, cur_y), ln, font=font, fill=col)
            cur_y += step
        cur_y += gap

    # Track half: header, cover, track info, progress bar
    rw = W - 620 - 44
    rx = 44 if lyrics_right else 620
    avatar = _open(card.avatar)
    header_x = rx
    if avatar:
        _paste(canvas, _circle(avatar, 52), (rx, 44))
        header_x += 66
    name_max = rw - (header_x - rx) - (170 if card.badge else 0)
    draw.text((header_x, 44), _fit(draw, card.name, _font(800, 26), max(80, name_max)), font=_font(800, 26), fill=title_col)
    draw.text((header_x, 74), card.caption, font=_font(700, 20), fill=album_col)

    art = cover or _placeholder(180, accent)
    _paste(canvas, _square(art, 180).convert("RGBA"), (rx, 124))

    ty = 326
    draw.text((rx, ty), _fit(draw, card.title, _font(800, 42), rw), font=_font(800, 42), fill=title_col)
    ty += 54
    if card.artist:
        draw.text((rx, ty), _fit(draw, card.artist, _font(700, 30), rw), font=_font(700, 30), fill=artist_col)
        ty += 40
    if card.album:
        draw.text((rx, ty), _fit(draw, card.album, _font(500, 24), rw), font=_font(500, 24), fill=album_col)

    _progress(draw, rx, 496, rw, card, muted_bar, accent, album_col)

    if card.badge:
        badge_x = (rx + rw) if lyrics_right else (W - 36)
        draw_badge(canvas, draw, badge_x, 42, card.badge, light, size=32)

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


def render(card: CardData, theme: str = "spotify", style: dict | None = None, background: bytes | None = None) -> bytes:
    """A JPEG of the card. Theme "custom" draws it from the user's style."""
    if isinstance(theme, str) and theme.startswith("amp"):
        from . import amp
        if theme in amp.THEMES:
            return amp.track(card, theme)
    if theme == "xp":
        from .luna import track
        return track(card)
    if card.lyrics:
        return _render_split_lyrics(card, theme, style, background)
    if theme == "custom":
        return render_custom(card, style or {}, background)
    theme = theme if theme in _RENDERERS else "spotify"
    image = _RENDERERS[theme](card).convert("RGB")
    if card.badge:
        x, y, light = _BADGE_SPOT[theme]
        draw_badge(image, Draw(image, "RGBA"), x, y, card.badge, light, size=34)
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=90)
    return buf.getvalue()
