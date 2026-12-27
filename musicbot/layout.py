"""Free layout for every card: the user places elements on the canvas like in a graphics editor.

A layout is a list of elements in card pixels. Data elements show the card's values (the track title,
the cover, the top list…), the rest are the user's own: text, stickers and shapes. The Mini App editor
draws the same elements in HTML with the same fonts, so what is dragged there is what gets rendered.
"""

import io
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from .cards import Badge, Draw, _circle, _gradient, _fit, _font, _open, _placeholder, _rgb, _rounded, _square, draw_badge

STICKERS = Path(__file__).with_name("assets") / "stickers"  # Lucide icons, see CREDITS.txt
MAX_ELEMENTS = 40
TYPES = ("field", "image", "progress", "list", "badge", "text", "icon", "shape")
FIELDS = ("title", "artist", "album", "name", "caption", "username", "subtitle", "heading",
          "number", "numberLabel", "summary", "footer")
COLORS = ("title", "body", "muted", "accent", "cover")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID = re.compile(r"^[\w-]{1,24}$")


@dataclass
class Row:
    title: str
    subtitle: str = ""
    value: str = ""
    picture: bytes | None = None
    artist: bool = False


@dataclass
class Data:
    """What a card has to show; which of it is on the card is the layout's business."""
    size: tuple[int, int]
    palette: dict
    light: bool
    fields: dict[str, str] = field(default_factory=dict)
    images: dict[str, bytes | None] = field(default_factory=dict)
    lists: dict[str, list[Row]] = field(default_factory=dict)
    progress: tuple[float, str, str] | None = None
    badge: Badge | None = None


def stickers() -> list[str]:
    return sorted(p.stem for p in STICKERS.glob("*.png"))


@lru_cache(maxsize=64)
def _sticker(name: str) -> Image.Image | None:
    path = STICKERS / f"{name}.png"
    return Image.open(path).convert("RGBA") if path.exists() else None


def _num(value, low: float, high: float, default: float) -> float:
    return min(max(float(value), low), high) if isinstance(value, (int, float)) else default


def normalize(raw, size: tuple[int, int]) -> list[dict] | None:
    """A safe element list (None: the card uses its ready-made layout)."""
    if not isinstance(raw, list):
        return None
    w, h = size
    out = []
    for item in raw[:MAX_ELEMENTS]:
        if not isinstance(item, dict) or item.get("type") not in TYPES:
            continue
        el = {"type": item["type"], "id": item["id"] if isinstance(item.get("id"), str) and _ID.match(item["id"]) else f"e{len(out)}",
              "x": _num(item.get("x"), -w, w * 2, 0), "y": _num(item.get("y"), -h, h * 2, 0),
              "w": _num(item.get("w"), 8, w * 2, w / 2), "h": _num(item.get("h"), 4, h * 2, 100),
              "size": _num(item.get("size"), 8, 600, 40), "opacity": _num(item.get("opacity"), 0, 100, 100),
              "radius": _num(item.get("radius"), 0, 600, 0), "weight": item.get("weight") if item.get("weight") in (500, 700, 800) else 700,
              "align": item.get("align") if item.get("align") in ("l", "c", "r") else "l",
              "color": item.get("color") if item.get("color") in COLORS or (isinstance(item.get("color"), str) and _HEX.match(item["color"])) else "title"}
        if el["type"] in ("field", "image", "list"):
            allowed = {"field": FIELDS, "image": ("cover", "avatar"), "list": ("list", "list2")}[el["type"]]
            if item.get("field") not in allowed:
                continue
            el["field"] = item["field"]
        if el["type"] == "text":
            el["text"] = str(item.get("text") or "")[:80]
        if el["type"] == "icon":
            if item.get("icon") not in stickers():
                continue
            el["icon"] = item["icon"]
        if el["type"] == "shape":
            el["shape"] = item.get("shape") if item.get("shape") in ("rect", "circle", "line") else "rect"
        if el["type"] == "progress":
            el["showTime"] = bool(item.get("showTime", True))
        if el["type"] == "list":
            el["shape"] = item.get("shape") if item.get("shape") in ("round", "square") else "square"
        out.append(el)
    return out


def _color(el: dict, data: Data, alpha: bool = False):
    name = el["color"]
    rgb = data.palette[name] if name in data.palette else _rgb(name)
    a = int(255 * el["opacity"] / 100)
    if len(rgb) == 4:  # muted carries its own transparency
        a = rgb[3] * a // 255
    return (*rgb[:3], a) if alpha or a < 255 else tuple(rgb[:3])


def _text(draw, el: dict, text: str, data: Data) -> None:
    if not text:
        return
    font = _font(el["weight"], int(el["size"]))
    x = el["x"] + {"l": 0, "c": el["w"] / 2, "r": el["w"]}[el["align"]]
    for i, line in enumerate(text.split("\n")[:4]):
        draw.text((x, el["y"] + i * el["size"] * 1.2), _fit(draw, line, font, int(el["w"])), font=font,
                  fill=_color(el, data), anchor=el["align"].replace("c", "m") + "a")


def _list(canvas, draw, el: dict, rows: list[Row], data: Data) -> None:
    """Rows of a top list. Tall rows get pictures; short ones are a numbered text list."""
    y, row_h, width = el["y"], el["size"], el["w"]
    if el["field"] == "list2" and len(rows) == 5 and y == 950 and row_h == 96:
        row_h = 68  # Original monthly template had room for three tracks only.
    pictures = row_h >= 70
    accent = data.palette["accent"]
    for i, row in enumerate(rows[:6]):
        x = el["x"]
        if pictures:
            side = int(row_h - 16)
            art = _open(row.picture)
            image = _square(art, side) if art else _placeholder(side, tuple(c // 2 for c in accent))
            framed = _circle(image, side) if row.artist else image.convert("RGBA")
            canvas.paste(framed, (int(x), int(y)), framed)
            x += side + 20
            title_size = max(14, int(row_h * 0.3))
        else:
            title_size = max(12, int(row_h * 0.68))
        number_font = _font(800, title_size)
        draw.text((x, y + (row_h * 0.12 if pictures else 0)), str(i + 1), font=number_font, fill=accent)
        x += draw.textlength("5", font=number_font) + 18
        value_w = draw.textlength(row.value, font=_font(700, max(12, int(title_size * 0.75)))) + 16 if row.value else 0
        text_w = int(el["x"] + width - x - value_w)
        top = y + (row_h * 0.12 if pictures else 0)
        draw.text((x, top), _fit(draw, row.title, _font(700, title_size), text_w), font=_font(700, title_size),
                  fill=data.palette["title"])
        if pictures and row.subtitle:
            sub = max(12, int(title_size * 0.7))
            draw.text((x, top + title_size * 1.25), _fit(draw, row.subtitle, _font(500, sub), text_w), font=_font(500, sub),
                      fill=data.palette["body"])
        if row.value:
            draw.text((el["x"] + width, top + 4), row.value, font=_font(700, max(12, int(title_size * 0.75))),
                      fill=accent, anchor="ra")
        y += row_h


def draw_elements(canvas: Image.Image, elements: list[dict], data: Data) -> None:
    draw = Draw(canvas, "RGBA")
    for el in elements:
        kind = el["type"]
        if kind == "field":
            _text(draw, el, data.fields.get(el["field"], ""), data)
        elif kind == "text":
            _text(draw, el, el.get("text", ""), data)
        elif kind == "image":
            side = int(el["size"])
            picture = _open(data.images.get(el["field"]))
            if picture:
                image = _square(picture, side)
            elif el["field"] == "avatar":
                image = Image.new("RGB", (side, side), data.palette["accent"])
                ImageDraw.Draw(image).text((side / 2, side / 2), (data.fields.get("name", "?")[:1] or "?").upper(),
                                           font=_font(800, side // 2), fill="white", anchor="mm")
            else:
                image = _placeholder(side, tuple(c // 2 for c in data.palette["accent"]))
            image = image.convert("RGBA") if el["field"] == "cover" else _rounded(image, int(min(el["radius"], side / 2)))
            canvas.paste(image, (int(el["x"]), int(el["y"])), image)
        elif kind == "progress" and data.progress:
            fraction, elapsed, total = data.progress
            x, y, w = el["x"], el["y"], el["w"]
            thick = max(4, int(el["size"] / 5))
            draw.rounded_rectangle((x, y, x + w, y + thick), thick // 2, fill=data.palette["muted"])
            draw.rounded_rectangle((x, y, x + max(thick, w * fraction), y + thick), thick // 2, fill=_color(el, data))
            if el.get("showTime"):
                small = _font(500, max(12, int(el["size"] * 0.6)))
                draw.text((x, y + thick + 10), elapsed, font=small, fill=data.palette["body"])
                draw.text((x + w, y + thick + 10), total, font=small, fill=data.palette["body"], anchor="ra")
        elif kind == "list":
            _list(canvas, draw, el, data.lists.get(el["field"], []), data)
        elif kind == "badge" and data.badge:
            draw_badge(canvas, draw, int(el["x"]), int(el["y"]), data.badge, data.light, align="left", size=int(el["size"]))
        elif kind == "icon" and (sticker := _sticker(el["icon"])):
            side = int(el["size"])
            mask = sticker.getchannel("A").resize((side, side), Image.LANCZOS)
            if el["opacity"] < 100:
                mask = mask.point(lambda a: a * el["opacity"] // 100)
            canvas.paste(Image.new("RGB", (side, side), _color(el, data)[:3]), (int(el["x"]), int(el["y"])), mask)
        elif kind == "shape":
            box = (el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"])
            fill = _color(el, data, alpha=True)
            if el["color"] == "cover" and "cover2" in data.palette and el["shape"] != "line":
                # «like the cover»: its two colors as a gradient inside the shape
                sw, sh = max(1, int(el["w"])), max(1, int(el["h"]))
                mask = Image.new("L", (sw, sh), 0)
                a = int(255 * el["opacity"] / 100)
                if el["shape"] == "circle":
                    ImageDraw.Draw(mask).ellipse((0, 0, sw - 1, sh - 1), fill=a)
                else:
                    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), int(min(el["radius"], sw / 2, sh / 2)), fill=a)
                canvas.paste(_gradient((sw, sh), data.palette["cover"], data.palette["cover2"], 135),
                             (int(el["x"]), int(el["y"])), mask)
            elif el["shape"] == "circle":
                draw.ellipse(box, fill=fill)
            elif el["shape"] == "line":
                draw.rectangle((el["x"], el["y"], el["x"] + el["w"], el["y"] + max(2, el["h"] if el["h"] < 20 else 4)), fill=fill)
            else:
                draw.rounded_rectangle(box, int(min(el["radius"], el["w"] / 2, el["h"] / 2)), fill=fill)


def jpeg(canvas: Image.Image) -> bytes:
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


def palette_hex(palette: dict) -> dict:
    """For the editor: the same colors as CSS."""
    def css(c):
        return f"rgba({c[0]},{c[1]},{c[2]},{round(c[3] / 255, 2)})" if len(c) == 4 else "#%02x%02x%02x" % tuple(c[:3])
    return {k: css(v) for k, v in palette.items()}


# ---------- ready-made starting points for the editor ----------
def _f(field_, x, y, w, size, weight=700, color="title", align="l", **kw):
    return {"type": "field", "field": field_, "x": x, "y": y, "w": w, "size": size, "weight": weight,
            "color": color, "align": align, **kw}


def default_now(size: tuple[int, int]) -> list[dict]:
    w, h = size
    if w == h:  # square: cover on top, text under it
        return [
            {"type": "image", "field": "avatar", "x": 56, "y": 56, "size": 72, "radius": 36},
            _f("name", 150, 58, 560, 34, 800), _f("caption", 150, 100, 560, 26, 700, "accent"),
            {"type": "badge", "x": 790, "y": 66, "size": 34},
            {"type": "image", "field": "cover", "x": 290, "y": 170, "size": 500, "radius": 28},
            _f("title", 56, 710, w - 112, 56, 800, align="c"), _f("artist", 56, 786, w - 112, 38, 700, "body", "c"),
            _f("album", 56, 840, w - 112, 28, 500, "muted", "c"),
            {"type": "progress", "x": 56, "y": 920, "w": w - 112, "size": 40, "color": "accent", "showTime": True},
        ]
    return [
        {"type": "shape", "shape": "rect", "x": 28, "y": 28, "w": w - 56, "h": h - 56, "radius": 30, "color": "#ffffff", "opacity": 14},
        {"type": "image", "field": "avatar", "x": 56, "y": 56, "size": 72, "radius": 36},
        _f("name", 150, 58, 600, 34, 800), _f("caption", 150, 100, 600, 26, 700, "accent"),
        {"type": "badge", "x": w - 300, "y": 66, "size": 34},
        {"type": "image", "field": "cover", "x": 56, "y": 176, "size": 368, "radius": 24},
        _f("title", 468, 214, w - 524, 52, 800), _f("artist", 468, 284, w - 524, 36, 700, "body"),
        _f("album", 468, 336, w - 524, 28, 500, "muted"),
        {"type": "progress", "x": 468, "y": 420, "w": w - 524, "size": 40, "color": "accent", "showTime": True},
    ]


def default_poster(kind: str) -> list[dict]:
    """kind: month | list | profile | friends."""
    footer = _f("footer", 0, 1290, 1080, 28, 700, "muted", "c")
    head = [{"type": "image", "field": "avatar", "x": 80, "y": 80, "size": 96, "radius": 48},
            _f("name", 200, 84, 520, 44, 800), _f("subtitle", 200, 140, 520, 30, 700, "body"),
            {"type": "badge", "x": 760, "y": 100, "size": 34}]
    if kind == "friends":
        return head + [
            _f("heading", 80, 230, 920, 76, 800),
            {"type": "list", "field": "list", "x": 80, "y": 354, "w": 920, "size": 148, "shape": "square"},
            footer]
    if kind == "month":
        return head + [
            _f("number", 80, 230, 920, 110, 800), _f("numberLabel", 84, 358, 920, 34, 700, "accent"),
            _f("summary", 84, 408, 920, 30, 500, "body"),
            {"type": "text", "text": "Топ артистов", "x": 80, "y": 466, "w": 920, "size": 28, "weight": 700, "color": "muted"},
            {"type": "list", "field": "list", "x": 80, "y": 510, "w": 920, "size": 46},
            {"type": "text", "text": "Топ треков", "x": 80, "y": 756, "w": 920, "size": 28, "weight": 700, "color": "muted"},
            {"type": "list", "field": "list2", "x": 80, "y": 806, "w": 920, "size": 86},
            footer]
    if kind == "profile":
        return [
            {"type": "image", "field": "avatar", "x": 440, "y": 90, "size": 200, "radius": 100},
            _f("name", 0, 320, 1080, 60, 800, align="c"), _f("username", 0, 396, 1080, 32, 500, "body", "c"),
            {"type": "badge", "x": 420, "y": 452, "size": 34},
            _f("number", 0, 520, 1080, 120, 800, align="c"), _f("numberLabel", 0, 664, 1080, 36, 700, "accent", "c"),
            _f("summary", 0, 718, 1080, 30, 500, "body", "c"),
            {"type": "text", "text": "Любимые артисты", "x": 80, "y": 800, "w": 920, "size": 28, "weight": 700, "color": "muted"},
            {"type": "list", "field": "list", "x": 80, "y": 850, "w": 920, "size": 50},
            {"type": "text", "text": "На повторе", "x": 80, "y": 1120, "w": 920, "size": 28, "weight": 700, "color": "muted"},
            {"type": "list", "field": "list2", "x": 80, "y": 1166, "w": 920, "size": 100},
            footer]
    return head + [
        _f("heading", 80, 230, 920, 84, 800),
        {"type": "list", "field": "list", "x": 80, "y": 380, "w": 920, "size": 166, "shape": "round"},
        footer]
