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
    minutes: int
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


def render(recap: Recap, name: str, avatar: bytes | None, covers: list[bytes | None], style: dict | None = None,
           badge: Badge | None = None, background: bytes | None = None) -> bytes:
    """The month in the user's style: minutes, plays, top artists and top tracks."""
    style = poster.normalize(style)
    p = poster.Poster(style, covers[0] if covers else None, background)
    draw = p.draw
    if p.free:
        from .layout import Row
        counts = style["showCounts"]
        return p.render_free(
            {"name": name, "subtitle": style["title"] or period_label(),
             "number": f"{recap.minutes:,}".replace(",", " "),
             "numberLabel": plural(recap.minutes, ("минута музыки", "минуты музыки", "минут музыки")),
             "summary": f"{recap.plays} {plural(recap.plays, ('прослушивание', 'прослушивания', 'прослушиваний'))}"
                        f" · {recap.distinct} {plural(recap.distinct, ('трек', 'трека', 'треков'))}"},
            {"avatar": avatar if style["showAvatar"] else None, "cover": covers[0] if covers else None},
            {"list": [Row(artist, value=str(n) if counts else "") for artist, n in recap.artists[:5]],
             "list2": [Row(t.title, t.artist, f"×{n}" if counts else "", covers[i] if i < len(covers) else None)
                       for i, (t, n) in enumerate(recap.tracks[:3])]},
            badge)
    p.header(name, avatar, style["title"] or period_label(), badge)

    # big numbers
    y = p.body_top
    p.text(y, f"{recap.minutes:,}".replace(",", " "), _font(800, 150), p.title)
    p.text(y + 170, plural(recap.minutes, ("минута музыки", "минуты музыки", "минут музыки")), _font(700, 40), p.accent)
    p.text(y + 228, f"{recap.plays} {plural(recap.plays, ('прослушивание', 'прослушивания', 'прослушиваний'))}"
                    f" · {recap.distinct} {plural(recap.distinct, ('трек', 'трека', 'треков'))}", _font(500, 30), p.body)
    y += 310

    def artists(y: int) -> int:
        draw.text((PAD, y), "Топ артистов", font=_font(700, 28), fill=p.muted)
        y += 50
        for i, (artist, plays) in enumerate(recap.artists[:5], 1):
            draw.text((PAD, y), str(i), font=_font(800, 36), fill=p.accent)
            draw.text((PAD + 50, y), _fit(draw, artist, _font(700, 36), 640), font=_font(700, 36), fill=p.title)
            if style["showCounts"]:
                draw.text((W - PAD, y + 6), str(plays), font=_font(500, 28), fill=p.body, anchor="ra")
            y += 52
        return y + 24

    def tracks(y: int) -> int:
        draw.text((PAD, y), "Топ треков", font=_font(700, 28), fill=p.muted)
        y += 50
        for i, (track, plays) in enumerate(recap.tracks[:3]):
            cover = _open(covers[i]) if i < len(covers) else None
            _paste(p.canvas, _rounded(_square(cover or _placeholder(72, p.accent), 72), 12), (PAD, y))
            width = W - PAD * 2 - 92 - (90 if style["showCounts"] else 0)
            draw.text((PAD + 92, y + 4), _fit(draw, track.title, _font(700, 32), width), font=_font(700, 32), fill=p.title)
            draw.text((PAD + 92, y + 42), _fit(draw, track.artist, _font(500, 24), width), font=_font(500, 24), fill=p.body)
            if style["showCounts"]:
                draw.text((W - PAD, y + 22), f"×{plays}", font=_font(700, 28), fill=p.accent, anchor="ra")
            y += 92
        return y + 24

    for section in ([tracks, artists] if style["order"] == "tracks" else [artists, tracks]):
        y = section(y)
    p.footer()
    return p.jpeg()


async def picture(db: Database, sharing, user_id: int, name: str) -> tuple[bytes, Recap] | None:
    recap = await build(db, user_id)
    if not recap:
        return None
    user = await db.get_user(user_id)
    covers = await asyncio.gather(*[sharing.fetch(t.cover) for t, _ in recap.tracks[:3]])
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
