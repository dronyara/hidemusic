"""The user's profile card: their month in numbers, the track on repeat and favourite artists.

The numbers come from stats.fm or ListenBrainz when one is linked (the real listening, in every app),
else from what the user downloaded in the bot.
"""

import asyncio
import time
from collections import Counter
from dataclasses import dataclass, field

from . import poster
from .cards import Badge, _circle, _fit, _font, _open, _paste, _placeholder, _rounded, _square
from .db import Database
from .models import Track, plural
from .poster import PAD, W

MONTH = 30 * 86400


def _artist(track: Track) -> str:
    return track.artist.split(",")[0].strip()


@dataclass
class Profile:
    name: str
    username: str | None
    minutes_month: int | None = 0
    plays_month: int = 0
    tracks_month: int = 0
    on_repeat: tuple[Track, int] | None = None
    artists: list[tuple[str, int]] = field(default_factory=list)
    tracks: list[tuple[Track, int]] = field(default_factory=list)
    playlists: int = 0
    source: str = "в боте"  # where the numbers are from


    @property
    def metric(self):
        if self.minutes_month is None:
            return str(self.plays_month), plural(self.plays_month, ("скроббл", "скроббла", "скробблов")) + " за месяц"
        return str(self.minutes_month), plural(self.minutes_month, ("минута", "минуты", "минут")) + " за месяц"


async def build(db: Database, user_id: int, stats=None) -> Profile:
    """`stats`: the StatCards, to take the month from stats.fm / ListenBrainz when linked."""
    user = await db.get_user(user_id)
    base = dict(name=user.get("name") or "Без имени", username=user.get("username"),
                playlists=len(await db.list_playlists(user_id)))
    from .statcards import provider, PROVIDERS
    if stats and provider(user):
        try:
            period = await stats.period(user, 30)
            top = period.tracks[0] if period.tracks else None
            return Profile(
                **base, minutes_month=period.minutes, plays_month=period.plays, tracks_month=period.distinct,
                on_repeat=top if top and top[1] > 1 else None,
                artists=[(a[0], a[1]) for a in period.artists], tracks=period.tracks,
                source="HideMusic" if period.local else PROVIDERS[provider(user)],
            )
        except Exception:
            pass  # the service is down: the bot's own numbers are better than nothing
    month = await db.listens_since(user_id, int(time.time()) - MONTH)
    by_key = {t.key: t for t in month}
    counts = Counter(t.key for t in month)
    return Profile(
        **base,
        minutes_month=round(sum(t.duration or 180 for t in month) / 60),
        plays_month=len(month),
        tracks_month=len(counts),
        # "On repeat": the most played track of the month, if it was played more than once.
        on_repeat=next(((by_key[k], n) for k, n in counts.most_common(1) if n > 1), None),
        artists=Counter(_artist(t) for t in month if t.artist).most_common(5),
        tracks=[(by_key[k], n) for k, n in counts.most_common(5)],
    )


def render(profile: Profile, avatar: bytes | None, repeat_cover: bytes | None, bot_username: str,
           style: dict | None = None, badge: Badge | None = None, background: bytes | None = None) -> bytes:
    """A 1080×1350 profile card for stories, in the user's style."""
    style = poster.normalize({"align": "center", "footer": f"@{bot_username}", **(style or {})})
    if style["theme"] in poster.amp.THEMES:
        return poster.amp.account(style,profile,avatar,repeat_cover)
    if style["theme"] == "xp":
        from . import xp_views
        return xp_views.account(style,profile,avatar,badge,repeat_cover)
    p = poster.Poster(style, repeat_cover, background)
    p.xp_app = "UserAccounts"
    draw, center = p.draw, p.center
    if p.free:
        from .layout import Row
        repeat = profile.on_repeat
        return p.render_free(
            {"name": style["title"] or profile.name, "username": f"@{profile.username}" if profile.username else "",
             "number": profile.metric[0],
             "numberLabel": profile.metric[1],
             "summary": f"{profile.tracks_month} {plural(profile.tracks_month, ('трек', 'трека', 'треков'))} за месяц"
                        f" · {profile.playlists} {plural(profile.playlists, ('плейлист', 'плейлиста', 'плейлистов'))}"},
            {"avatar": avatar if style["showAvatar"] else None, "cover": repeat_cover},
            {"list": [Row(artist, artist=True) for artist, _ in profile.artists[:5]],
             "list2": [Row(repeat[0].title, repeat[0].artist, f"×{repeat[1]}", repeat_cover)] if repeat else []},
            badge)

    # who
    y = PAD + 10
    if style["showAvatar"]:
        size = 200
        x = (W - size) // 2 if center else PAD
        if face := _open(avatar):
            _paste(p.canvas, _circle(face, size), (x, y))
        else:
            draw.ellipse((x, y, x + size, y + size), fill=(*p.accent, 255))
            draw.text((x + size / 2, y + size / 2), (profile.name[:1] or "?").upper(), font=_font(800, 90),
                      fill="white", anchor="mm")
        y += size + 30
    p.text(y, style["title"] or profile.name, _font(800, 60), p.title)
    y += 76
    if profile.username:
        p.text(y, f"@{profile.username}", _font(500, 32), p.body)
    y += 64
    if badge and style["showBadge"]:
        draw_x = int(W / 2 - 150) if center else PAD
        poster.draw_badge(p.canvas, draw, draw_x, y - 10, badge, p.light, align="left", size=34)
        y += 60

    # numbers
    if style["showCounts"]:
        tiles = [
            (profile.metric[0], profile.metric[1]),
            (str(profile.tracks_month), plural(profile.tracks_month, ("трек", "трека", "треков")) + " за месяц"),
            (str(profile.playlists), plural(profile.playlists, ("плейлист", "плейлиста", "плейлистов"))),
        ]
        tile_w, gap = 290, 25
        x = (W - 3 * tile_w - 2 * gap) // 2
        panel = (255, 255, 255, 26) if p.light else (0, 0, 0, 18)
        for value, label in tiles:
            draw.rounded_rectangle((x, y, x + tile_w, y + 160), 28, fill=panel)
            draw.text((x + tile_w / 2, y + 30), value, font=_font(800, 58), fill=p.title, anchor="ma")
            draw.text((x + tile_w / 2, y + 105), _fit(draw, label, _font(500, 24), tile_w - 20),
                      font=_font(500, 24), fill=p.body, anchor="ma")
            x += tile_w + gap
        y += 210

    def on_repeat(y: int) -> int:
        draw.text((PAD, y), "На повторе", font=_font(700, 28), fill=p.muted)
        y += 48
        if profile.on_repeat:
            track, plays = profile.on_repeat
            art = _open(repeat_cover) or _placeholder(170, p.accent)
            _paste(p.canvas, _square(art, 150).convert("RGBA"), (PAD, y))
            draw.text((PAD + 180, y + 14), _fit(draw, track.title, _font(800, 44), W - PAD * 2 - 180),
                      font=_font(800, 44), fill=p.title)
            draw.text((PAD + 180, y + 70), _fit(draw, track.artist, _font(700, 30), W - PAD * 2 - 180),
                      font=_font(700, 30), fill=p.body)
            draw.text((PAD + 180, y + 112), f"×{plays} за месяц", font=_font(700, 26), fill=p.accent)
            return y + 190
        draw.text((PAD, y + 6), "Пока ничего не слушал(а) по кругу", font=_font(500, 30), fill=p.body)
        return y + 80

    def artists(y: int) -> int:
        draw.text((PAD, y), "Любимые артисты", font=_font(700, 28), fill=p.muted)
        y += 52
        x = PAD
        for artist, _ in profile.artists[:5]:
            text = _fit(draw, artist, _font(700, 32), 400)
            width = draw.textlength(text, font=_font(700, 32)) + 48
            if x + width > W - PAD:
                x, y = PAD, y + 76
            draw.rounded_rectangle((x, y, x + width, y + 60), 30, fill=(*p.accent, 70), outline=(*p.accent, 190), width=2)
            draw.text((x + width / 2, y + 30), text, font=_font(700, 32), fill=p.title, anchor="mm")
            x += width + 16
        return y + 100

    sections = [on_repeat, artists] if style["order"] == "tracks" else [artists, on_repeat]
    for section in sections:
        y = section(y) + 20
    p.footer()
    return p.jpeg()


async def picture(db: Database, sharing, user_id: int, bot_username: str, style: dict | None = None) -> bytes:
    """`style` overrides the saved one (the editor's live preview)."""
    profile = await build(db, user_id, sharing.stats)
    user = await db.get_user(user_id)
    if style is None:
        style = sharing.saved_style(user, "profile_style")
    avatar, cover, badge, background = await asyncio.gather(
        sharing.avatar(user_id), sharing.fetch(profile.on_repeat[0].cover if profile.on_repeat else None),
        sharing.badge(user), sharing.background(user_id),
    )
    return await asyncio.to_thread(render, profile, avatar, cover, bot_username, style, badge, background)
