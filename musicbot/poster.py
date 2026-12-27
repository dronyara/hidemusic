"""The look of the tall cards (stats and profile): ready-made themes or every detail by hand.

A style is a flat dict. A ready-made theme only sets the background and the colors; the layout
(alignment, where the header sits, the order of sections, what is shown and the texts) stays the user's.
"""

import io
import math
import re

from PIL import Image, ImageDraw, ImageFilter

from . import amp
from .cards import (
    Badge, Draw, _accent, _background, _circle, _fit, _font, _open, _paste, _rgb, cover_colors, draw_badge, readable,
)

W, H = 1080, 1350
PAD = 80

DEFAULT = {
    "friendLayout": "list",
    "showSelf": False,
    "showFriendAvatars": False,
    "showServiceIcons": False,
    "theme": "cover",
    "bg": "cover",            # cover (blurred first picture) | color | gradient | image (uploaded)
    "color1": "#0e0e10",
    "color2": "#2a2433",
    "angle": 160,
    "blur": 70,
    "dim": 62,
    "text": "light",          # light | dark
    "accent": "auto",         # auto (from the first picture) | #rrggbb
    "align": "left",          # header and titles: left | center
    "header": "top",          # avatar and name: top | bottom
    "order": "artists",       # «итоги»: artists first | tracks first
    "shape": "auto",          # pictures in lists: auto (round artists, square tracks) | round | square
    "title": "",              # replaces the card's heading when set
    "footer": "слушай со мной",
    "showAvatar": True,
    "showCounts": True,
    "showBadge": True,
    "elements": None,         # a free layout from the editor (layout.py); None: the options above
    "listElements": None,     # the same for the top lists of the statistics card (they have other data)
}

# Ready-made themes: background and colors only.
THEMES: dict[str, tuple[str, dict]] = {
    **amp.THEMES,
    "xp": ("Windows XP", {"bg": "color", "color1": "#f0f5ff", "text": "dark", "accent": "#003c9b"}),
    "cover": ("Обложка", {"bg": "cover", "blur": 70, "dim": 62, "text": "light", "accent": "auto"}),
    "night": ("Ночь", {"bg": "color", "color1": "#0e0e10", "text": "light", "accent": "auto"}),
    "paper": ("Бумага", {"bg": "color", "color1": "#efebe3", "text": "dark", "accent": "#b4532a"}),
    "dusk": ("Сумерки", {"bg": "gradient", "color1": "#1b1530", "color2": "#0d3a40", "angle": 160,
                         "text": "light", "accent": "#f0b25a"}),
    "flyer": ("Флаер", {"bg": "gradient", "color1": "#e94f2c", "color2": "#1f1a2e", "angle": 200,
                        "text": "light", "accent": "#ffe7a3"}),
}
VISUAL = ("bg", "color1", "color2", "angle", "blur", "dim", "text", "accent")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_CHOICES = {"friendLayout": ("list", "grid"), "bg": ("cover", "color", "gradient", "image"), "text": ("light", "dark"), "align": ("left", "center"),
            "header": ("top", "bottom"), "order": ("artists", "tracks"), "shape": ("auto", "round", "square"),
            "theme": (*THEMES, "custom")}
_RANGES = {"blur": (0, 100), "dim": (0, 90), "angle": (0, 360)}


def normalize(raw: dict | None) -> dict:
    """A complete, valid style; a ready-made theme's colors win over stored ones."""
    style = dict(DEFAULT)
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
        elif key.startswith("show") and key in DEFAULT:
            style[key] = (value is True) if key == "showSelf" else bool(value)
        elif key in ("title", "footer") and isinstance(value, str):
            style[key] = value.strip()[:40]
        elif key in ("elements", "listElements") and isinstance(value, list):
            style[key] = value  # checked when drawn (layout.normalize)
    if style["theme"] in THEMES:
        style.update(THEMES[style["theme"]][1])
    return style


class Poster:
    """One tall card being drawn: background, palette and the shared header and footer."""

    def __init__(self, style: dict, first_picture: bytes | None, background: bytes | None, *, width: int = W, margin: int = PAD) -> None:
        self.xp_app = "GraphView"
        self.width = width
        self.margin = margin
        self.style = style
        picture = self.picture = _open(first_picture)
        self.accent = _rgb(style["accent"]) if style["accent"] != "auto" else _accent(picture)
        self.light = style["text"] == "light"
        self.title = (255, 255, 255) if self.light else (22, 22, 26)
        self.body = (226, 226, 232) if self.light else (58, 58, 66)
        self.muted = (255, 255, 255, 150) if self.light else (0, 0, 0, 120)
        canvas = _background((self.width, H), {**style, "blur": style["blur"] * 1.2}, picture, _open(background))
        if style["bg"] == "cover" and not picture:
            canvas = Image.new("RGB", (self.width, H), _rgb(style["color1"]))
        if style["bg"] in ("cover", "image"):
            # A soft light from the top left corner in the picture's own color.
            # Drawn at a quarter size: it's a soft blur anyway.
            glow = Image.new("RGBA", (self.width // 4, H // 4), (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse((-75, -88, 200, 125), fill=(*self.accent, 70))
            glow = glow.filter(ImageFilter.GaussianBlur(35)).resize((self.width, H), Image.BICUBIC)
            canvas.paste(glow, (0, 0), glow)
        if style["accent"] == "auto":
            self.accent = readable(self.accent, canvas, self.light)
        self.canvas = canvas
        if style.get("theme") == "xp":
            from .luna import PosterDraw
            self.draw = PosterDraw(canvas,"RGBA")
        else:
            self.draw = Draw(canvas, "RGBA")
        self.center = style["align"] == "center"
        # The header is 120 px: at the top the body starts under it, at the bottom it sits above the footer.
        self.body_top = 230 if style["header"] == "top" else PAD
        self.body_bottom = H - (250 if style["header"] == "bottom" else 110)

    @property
    def x(self) -> float:
        return self.width / 2 if self.center else self.margin

    @property
    def anchor(self) -> str:
        return "m" if self.center else "l"

    def text(self, y: float, text: str, font, fill, width: int | None = None) -> None:
        self.draw.text((self.x, y), _fit(self.draw, text, font, width or self.width - 2 * self.margin), font=font, fill=fill, anchor=self.anchor + "a")

    def header(self, name: str, avatar: bytes | None, subtitle: str, badge: Badge | None, *, name_size: int = 44) -> None:
        style, draw = self.style, self.draw
        y = PAD if style["header"] == "top" else H - 220
        face = _open(avatar) if style["showAvatar"] else None
        size = 96
        if self.center:
            if face:
                _paste(self.canvas, _circle(face, size), (int(self.width / 2 - size / 2), y - 10))
                y += size + 4
            self.text(y, name, _font(800, name_size), self.title)
            self.text(y + 56, subtitle, _font(700, 30), self.body)
        else:
            x = self.margin
            if face:
                _paste(self.canvas, _circle(face, size), (x, y))
                x += size + 24
            width = self.width - x - self.margin - (300 if badge and style["showBadge"] else 0)
            draw.text((x, y + 4), _fit(draw, name, _font(800, name_size), width), font=_font(800, name_size), fill=self.title)
            draw.text((x, y + 58), _fit(draw, subtitle, _font(700, 30), width), font=_font(700, 30), fill=self.body)
        if badge and style["showBadge"]:
            if self.center or style["header"] == "bottom":
                draw_badge(self.canvas, draw, self.width - 40, 40, badge, self.light, size=34)  # the free top corner
            else:
                draw_badge(self.canvas, draw, self.width - self.margin, y + 20, badge, self.light, size=34)

    def footer(self) -> None:
        if text := self.style["footer"]:
            self.draw.text((self.width / 2, H - 44), text, font=_font(700, 28), fill=self.muted, anchor="mm")

    @property
    def free(self) -> bool:
        return self.style["elements"] is not None

    def render_free(self, fields: dict, images: dict, lists: dict, badge: Badge | None) -> bytes:
        """The card from the user's own layout instead of the ready-made one."""
        from . import layout
        one, two = cover_colors(self.picture)
        data = layout.Data((W, H), {"title": self.title, "body": self.body, "muted": self.muted, "accent": self.accent,
                                    "cover": one, "cover2": two},
                           self.light, fields={"footer": self.style["footer"], **fields}, images=images, lists=lists,
                           badge=badge if self.style["showBadge"] else None)
        layout.draw_elements(self.canvas, layout.normalize(self.style["elements"], (W, H)), data)
        return self.jpeg()

    def jpeg(self) -> bytes:
        if self.style.get("theme") == "xp":
            from .luna import poster
            return poster(self.canvas, app=self.xp_app)
        buf = io.BytesIO()
        self.canvas.convert("RGB").save(buf, "JPEG", quality=90)
        return buf.getvalue()
