"""«Итоги месяца»: what a user listened to in the last 30 days, as a shareable picture."""

import asyncio
from html import escape
import time
from collections import Counter
from dataclasses import dataclass

from . import poster
from .cards import Badge, _fit, _font, _open, _paste, _placeholder, _rounded, _square
from .db import Database
from .models import Track, plural
from .poster import PAD, W

DAYS = 30
_SHORT = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
MIN_LISTENS = 5
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]


def period_label(days: int = DAYS) -> str:
    """«итоги · 3 ноя – 3 дек»: the card counts the last 30 days, not the calendar month."""
    end = time.localtime()
    start = time.localtime(time.time() - days * 86400)
    return f"итоги · {start.tm_mday} {_SHORT[start.tm_mon - 1]} – {end.tm_mday} {_SHORT[end.tm_mon - 1]}"


@dataclass
class Recap:
    plays: int
    minutes: int | None
    artists: list[tuple[str, int]]
    tracks: list[tuple[Track, int]]
    distinct: int


async def build(db: Database, user_id: int) -> Recap | None:
    listens = await db.listens_since(user_id, int(time.time()) - DAYS * 86400)
    if len(listens) < MIN_LISTENS:
        return None
    by_key = {t.key: t for t in listens}
    track_counts = Counter(t.key for t in listens)
    artist_counts = Counter(t.artist.split(",")[0].strip() for t in listens if t.artist)
    return Recap(
        plays=len(listens),
        minutes=round(sum(t.duration or 180 for t in listens) / 60),
        artists=artist_counts.most_common(5),
        tracks=[(by_key[k], n) for k, n in track_counts.most_common(5)],
        distinct=len(track_counts),
    )


def play_count(n):
    return f"{n} {plural(n, ('прослушивание', 'прослушивания', 'прослушиваний'))}" if n is not None else ""


def totals(recap):
    tracks = f"{recap.distinct} {plural(recap.distinct, ('трек', 'трека', 'треков'))}"
    if recap.minutes is None:
        value = recap.plays
        unit = plural(value, ("скроббл", "скроббла", "скробблов"))
        summary = f"Last.fm · {tracks}"
    else:
        value = recap.minutes
        unit = plural(value, ("минута музыки", "минуты музыки", "минут музыки"))
        summary = f"{play_count(recap.plays)} · {tracks}"
    return dict(number=f"{value:,}".replace(",", " "), numberLabel=unit, summary=summary)


def render(recap: Recap, name: str, avatar: bytes | None, covers: list[bytes | None], style: dict | None = None,
           badge: Badge | None = None, background: bytes | None = None) -> bytes:
    """The month in the user's style: minutes, plays, top artists and top tracks."""
    style = poster.normalize(style)
    if style["theme"] in poster.amp.THEMES:
        return poster.amp.recap(style,name,recap,covers,period_label())
    if style["theme"] == "xp":
        from . import xp_views
        return xp_views.recap(style,name,avatar,badge,recap,covers,totals(recap),period_label())
    p = poster.Poster(style, covers[0] if covers else None, background)
    draw = p.draw
    if p.free:
        from .layout import Row
        counts = style["showCounts"]
        return p.render_free(
            {"name": name, "subtitle": style["title"] or period_label(),
             **totals(recap)},
            {"avatar": avatar if style["showAvatar"] else None, "cover": covers[0] if covers else None},
            {"list": [Row(artist, artist=True, value=play_count(n) if counts else "") for artist, n in recap.artists[:5]],
             "list2": [Row(t.title, t.artist, play_count(n) if counts else "", covers[i] if i < len(covers) else None)
                       for i, (t, n) in enumerate(recap.tracks[:5])]},
            badge)
    if p.center and style["header"] == "bottom" and avatar and style["showAvatar"]:
        p.style = {**style, "showAvatar": False}
        face = _open(avatar)
        if face:
            from .cards import _circle
            _paste(p.canvas, _circle(face, 90), (495, 1020))
    p.header(name, avatar, style["title"] or period_label(), badge)
    y = p.body_top + (82 if p.center and avatar and style["showAvatar"] and style["header"] == "top" else 0)
    if style["header"] == "bottom":
        y += 36
    info = totals(recap)
    p.text(y, info["number"], _font(800, 104), p.title)
    p.text(y + 118, info["numberLabel"], _font(700, 34), p.accent)
    p.text(y + 165, info["summary"], _font(500, 28), p.body)
    y += 226

    def counted(x, top, title, plays, size):
        font = _font(700, size)
        suffix = "  ·  " + play_count(plays) if style["showCounts"] and plays is not None else ""
        small = _font(500, 25)
        text = _fit(draw, title, font, int(W - PAD - x - draw.textlength(suffix, font=small)))
        draw.text((x, top), text, font=font, fill=p.title, anchor="lm")
        if suffix:
            draw.text((x + draw.textlength(text, font=font), top), suffix, font=small, fill=p.body, anchor="lm")

    def artists(y):
        draw.text((PAD, y), "Топ артистов", font=_font(700, 28), fill=p.muted)
        y += 44
        for i, (artist, plays) in enumerate(recap.artists[:5], 1):
            draw.text((PAD, y+18), str(i), font=_font(800, 30), fill=p.accent, anchor="lm")
            counted(PAD + 46, y+18, artist, plays, 32)
            y += 42
        return y + 16

    def tracks(y):
        draw.text((PAD, y), "Топ треков", font=_font(700, 28), fill=p.muted)
        y += 46
        for i, (track, plays) in enumerate(recap.tracks[:5]):
            cover = _open(covers[i]) if i < len(covers) else None
            _paste(p.canvas, _square(cover or _placeholder(60, p.accent).convert("RGBA"), 10), (PAD, y))
            counted(PAD + 78, y+14, track.title, plays, 30)
            draw.text((PAD + 78, y+46), _fit(draw, track.artist, _font(500, 24), W-2*PAD-78),
                      font=_font(500, 24), fill=p.body, anchor="lm")
            y += 74
        return y + 12

    for section in ([tracks, artists] if style["order"] == "tracks" else [artists, tracks]):
        y = section(y)
    p.footer()
    return p.jpeg()


async def picture(db: Database, sharing, user_id: int, name: str) -> tuple[bytes, Recap] | None:
    recap = await build(db, user_id)
    if not recap:
        return None
    user = await db.get_user(user_id)
    covers = await asyncio.gather(*[sharing.fetch(t.cover) for t, _ in recap.tracks[:5]])
    avatar, badge, background = await asyncio.gather(sharing.avatar(user_id), sharing.badge(user),
                                                     sharing.background(user_id))
    style = sharing.saved_style(user, "stat_style")
    return await asyncio.to_thread(render, recap, name, avatar, list(covers), style, badge, background), recap


def caption(recap: Recap, bot_username: str) -> str:
    lines = ["📊 <b>Мои итоги за месяц</b>", ""]
    if recap.artists:
        lines.append(f"👤 Артист месяца: <b>{escape(recap.artists[0][0])}</b>")
    if recap.tracks:
        lines.append(f"🎵 Трек месяца: <b>{escape(recap.tracks[0][0].full_title)}</b>")
    lines += ["", f"🎧 @{bot_username}"]
    return "\n".join(lines)
