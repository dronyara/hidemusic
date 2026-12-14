"""Statistics cards: «итоги месяца», top artists, top tracks and «недавно слушал(а)».

The numbers come from stats.fm (Spotify / Apple Music history), else they are counted from the
ListenBrainz history (Lane, SoundCloud… through a scrobbler app).
"""

import asyncio
import re
import time
from collections import Counter
from collections import OrderedDict
from dataclasses import dataclass
from html import escape

from . import poster, wrapped
from .cards import Badge, _circle, _fit, _font, _open, _paste, _placeholder, _rounded, _square
from .models import Track, plural
from .nowplaying import Listening
from .poster import PAD, W

DAY_MS = 86400 * 1000
RANGES = {"week": ("за неделю", 7), "month": ("за месяц", 30), "year": ("за год", 365)}
KINDS = {
    "month": "📊 Итоги месяца",
    "artists": "👤 Топ артистов",
    "tracks": "🎵 Топ треков",
    "recent": "🕘 Недавно слушал(а)",
}
CACHE_SECONDS = 600


class NoData(Exception):
    """A card can't be made; the message is for the user."""


@dataclass
class Row:
    image: str | None
    title: str
    subtitle: str
    value: str = ""


@dataclass
class Card:
    jpeg: bytes
    caption: str

    def __post_init__(self) -> None:
        # Telegram refuses a whole inline answer over one caption longer than 1024 characters.
        if len(self.caption) > 1000:
            self.caption = self.caption[:1000].rsplit("\n", 1)[0]


def _period(days: int) -> tuple[int, int]:
    now = int(time.time() * 1000)
    return now - days * DAY_MS, now


def _streams(n: int | None) -> str:
    return f"{n} {plural(n, ('раз', 'раза', 'раз'))}" if n else ""


class StatCards:
    """Statistics are fetched once per 10 minutes; the picture is drawn every time, so a new
    style (or the editor's preview) shows at once."""

    def __init__(self, sharing) -> None:
        self.sharing = sharing
        self._periods: OrderedDict[tuple, tuple[float, "Period"]] = OrderedDict()
        self._recent: OrderedDict[tuple, tuple[float, list[Listening]]] = OrderedDict()
        self._images: OrderedDict[str, bytes | None] = OrderedDict()
        self._photos: OrderedDict[tuple, tuple[float, str, str]] = OrderedDict()

    @staticmethod
    def _put(cache: OrderedDict, key, value, limit: int = 200) -> None:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)

    async def photo(self, db_user: dict, name: str, kind: str, range_: str = "month") -> tuple[str, str]:
        """(file_id, caption) of an uploaded card, for inline results and the share sheet."""
        bg = self.sharing.background_path(db_user["id"])
        bg_mtime = bg.stat().st_mtime if bg.exists() else 0
        icon_v = self.sharing.icon_version(db_user["id"])
        key = (db_user["id"], kind, range_, db_user.get("statsfm"), db_user.get("listenbrainz"),
               db_user.get("stat_style"), db_user.get("platform"), db_user.get("platform_name"), bg_mtime, icon_v)
        cached = self._photos.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            self._photos.move_to_end(key)
            return cached[1], cached[2]
        card = await self.make(db_user, name, kind, range_)
        file_id = await self.sharing.stash_photo(db_user["id"], card.jpeg)
        self._put(self._photos, key, (time.monotonic(), file_id, card.caption), 200)
        return file_id, card.caption

    async def make(self, db_user: dict, name: str, kind: str, range_: str = "month", style: dict | None = None) -> Card:
        """`style` overrides the saved one (the editor's preview). Raises NoData with a message for the user."""
        range_ = range_ if range_ in RANGES else "month"
        if style is None:
            style = self.sharing.saved_style(db_user, "stat_style")
        if kind == "month":
            return await self._month(db_user, name, style)
        if kind in ("artists", "tracks"):
            return await self._top(db_user, name, kind, range_, style)
        if kind == "recent":
            return await self._recent_card(db_user, name, style)
        raise NoData("Такой карточки нет")

    async def period(self, db_user: dict, days: int) -> "Period":
        """The listening of the last `days`: from stats.fm, else counted from the ListenBrainz history."""
        key = (db_user.get("statsfm"), db_user.get("listenbrainz"), days)
        cached = self._periods.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        if user := db_user.get("statsfm"):
            after, before = _period(days)
            stats, artists, tracks = await asyncio.gather(
                self.sharing.statsfm.stats(user, after, before),
                self.sharing.statsfm.top(user, "artists", after, before, 5),
                self.sharing.statsfm.top(user, "tracks", after, before, 5),
            )
            period = Period(
                plays=stats.get("count") or 0,
                minutes=round((stats.get("durationMs") or 0) / 60000),
                distinct=(stats.get("cardinality") or {}).get("tracks") or 0,
                artists=[(i["artist"]["name"], i.get("streams") or 0, i["artist"].get("image"),
                          ", ".join((i["artist"].get("genres") or [])[:2])) for i in artists if i.get("artist")],
                tracks=[(_track(i["track"]), i.get("streams") or 0) for i in tracks if i.get("track")],
            )
        elif user := db_user.get("listenbrainz"):
            listens = await self.sharing.listenbrainz.listens_since(user, int(time.time()) - days * 86400)
            period = _count(listens)
            await self._fill_covers(period)
        else:
            raise NoData("Подключи stats.fm или ListenBrainz во вкладке «Карточки»: статистика берётся оттуда")
        self._periods[key] = (time.monotonic(), period)
        return period

    async def _fill_covers(self, period: "Period") -> None:
        """Scrobbles without a MusicBrainz match have no cover: take it from the song on YouTube."""
        async def cover(track: Track) -> None:
            try:
                if match := await self.sharing.music.youtube.match(track):
                    track.cover = match.cover
            except Exception:
                pass

        await asyncio.gather(*[cover(t) for t, _ in period.tracks if not t.cover])
        known = {_main_artist(t.artist): t.cover for t, _ in reversed(period.tracks) if t.cover}
        period.artists = [(name, n, picture or known.get(name), sub) for name, n, picture, sub in period.artists]

    async def _fetch(self, url: str | None) -> bytes | None:
        if not url:
            return None
        if url not in self._images:
            if len(self._images) > 300:
                self._images.clear()
            self._images[url] = await self.sharing.fetch(url)
        return self._images[url]

    async def _extras(self, db_user: dict) -> tuple:
        """Avatar, badge and the uploaded background: the same for every card of the user."""
        return await asyncio.gather(self.sharing.avatar(db_user["id"]), self.sharing.badge(db_user),
                                    self.sharing.background(db_user["id"]))

    async def _month(self, db_user: dict, name: str, style: dict | None) -> Card:
        period = await self.period(db_user, 30)
        if not period.plays:
            raise NoData("За месяц прослушиваний нет: послушай что-нибудь, и тут появятся итоги")
        recap = wrapped.Recap(plays=period.plays, minutes=period.minutes, distinct=period.distinct,
                              artists=[(a[0], a[1]) for a in period.artists], tracks=period.tracks)
        covers = await asyncio.gather(*[self._fetch(t.cover) for t, _ in recap.tracks[:3]])
        avatar, badge, background = await self._extras(db_user)
        jpeg = await asyncio.to_thread(wrapped.render, recap, name, avatar, list(covers), style, badge, background)
        me = await self.sharing.bot.me()
        return Card(jpeg, wrapped.caption(recap, me.username))

    async def _top(self, db_user: dict, name: str, kind: str, range_: str, style: dict | None) -> Card:
        label, days = RANGES[range_]
        period = await self.period(db_user, days)
        if kind == "artists":
            rows = [Row(image, artist, subtitle, _streams(plays)) for artist, plays, image, subtitle in period.artists]
        else:
            rows = [Row(t.cover, t.title, t.artist, _streams(plays)) for t, plays in period.tracks]
        if not rows:
            raise NoData(f"Пусто {label}: послушай что-нибудь")
        title = "Топ артистов" if kind == "artists" else "Топ треков"
        jpeg = await self._render(db_user, name, title, label, rows, kind == "artists", style)
        lines = [f"{'👤' if kind == 'artists' else '🎵'} <b>{title} {label}</b>", ""]
        lines += [f"{n}. {escape(r.title)}" + (f" — {escape(r.subtitle)}" if kind == "tracks" else "")
                  for n, r in enumerate(rows, 1)]
        return Card(jpeg, "\n".join(lines + ["", f"🎧 @{(await self.sharing.bot.me()).username}"]))

    async def _recent_listens(self, db_user: dict) -> list[Listening]:
        key = (db_user.get("statsfm"), db_user.get("listenbrainz"))
        cached = self._recent.get(key)
        if cached and time.monotonic() - cached[0] < 60:
            return cached[1]
        recent: list[Listening] = []
        if db_user.get("statsfm"):
            recent = await self.sharing.statsfm.recent(db_user["statsfm"], 5)
        if not recent and db_user.get("listenbrainz"):
            recent = await self.sharing.listenbrainz.recent(db_user["listenbrainz"], 5)
        self._recent[key] = (time.monotonic(), recent)
        return recent

    async def _recent_card(self, db_user: dict, name: str, style: dict | None) -> Card:
        recent = await self._recent_listens(db_user)
        if not recent:
            raise NoData("Подключи stats.fm или ListenBrainz во вкладке «Карточки», и тут появятся последние треки")
        rows = [Row(r.cover, r.title, r.artist) for r in recent]
        jpeg = await self._render(db_user, name, "Недавно слушал(а)", "последние треки", rows, False, style)
        lines = ["🕘 <b>Недавно слушал(а)</b>", ""] + [f"• {escape(r.subtitle)} — {escape(r.title)}" for r in rows]
        return Card(jpeg, "\n".join(lines + ["", f"🎧 @{(await self.sharing.bot.me()).username}"]))

    async def _render(self, db_user: dict, name: str, title: str, subtitle: str, rows: list[Row],
                      round_images: bool, style: dict | None) -> bytes:
        images = await asyncio.gather(*[self._fetch(r.image) for r in rows])
        avatar, badge, background = await self._extras(db_user)
        return await asyncio.to_thread(render_list, name, avatar, title, subtitle, rows, list(images), round_images,
                                       style, badge, background)


@dataclass
class Period:
    plays: int
    minutes: int
    distinct: int
    artists: list[tuple[str, int, str | None, str]]  # name, plays, picture, subtitle
    tracks: list[tuple[Track, int]]


_FEAT = re.compile(r"\s*(?:,|&|\bfeat\.?|\bft\.?|\bx\b)\s*", re.I)


def _main_artist(artist: str) -> str:
    """"Miyagi & Andy Panda" and "Miyagi feat. X" both count for Miyagi."""
    return _FEAT.split(artist)[0].strip() or artist


def _count(listens: list[Listening]) -> Period:
    """Statistics from a raw history (ListenBrainz keeps listens, not tops)."""
    tracks: Counter[tuple[str, str]] = Counter()
    artists: Counter[str] = Counter()
    sample: dict[tuple[str, str], Listening] = {}
    for listen in listens:
        key = (listen.artist.lower(), listen.title.lower())
        tracks[key] += 1
        # The first listen seen is the newest: it most likely has a cover.
        if key not in sample or (not sample[key].cover and listen.cover):
            sample[key] = listen
        artists[_main_artist(listen.artist)] += 1
    top_tracks = [(sample[k], n) for k, n in tracks.most_common(5)]
    # An artist's picture: the cover of their most played track.
    pictures: dict[str, str] = {}
    for key, _ in tracks.most_common():
        listen = sample[key]
        if listen.cover:
            pictures.setdefault(_main_artist(listen.artist), listen.cover)
    return Period(
        plays=len(listens),
        minutes=round(sum(listen.duration or 180 for listen in listens) / 60),
        distinct=len(tracks),
        artists=[(name, n, pictures.get(name), "") for name, n in artists.most_common(5)],
        tracks=[(Track("lb", "", listen.title, listen.artist, listen.duration, listen.cover, listen.album), n)
                for listen, n in top_tracks],
    )


def _track(raw: dict) -> Track:
    albums = raw.get("albums") or [{}]
    return Track("sp", ((raw.get("externalIds") or {}).get("spotify") or [""])[0], raw.get("name") or "",
                 ", ".join(a.get("name", "") for a in raw.get("artists") or []),
                 (raw.get("durationMs") or 0) // 1000, albums[0].get("image"), albums[0].get("name"))


def render_list(name: str, avatar: bytes | None, title: str, subtitle: str, rows: list[Row],
                images: list[bytes | None], round_images: bool = False, style: dict | None = None,
                badge: Badge | None = None, background: bytes | None = None) -> bytes:
    """A top-5 list in the user's style: big pictures, names and play counts."""
    style = poster.normalize(style)
    style["elements"] = style["listElements"]  # top lists keep their own layout
    p = poster.Poster(style, images[0] if images else None, background)
    draw = p.draw
    if p.free:
        from . import layout
        return p.render_free(
            {"name": name, "subtitle": subtitle, "heading": style["title"] or title},
            {"avatar": avatar if style["showAvatar"] else None, "cover": images[0] if images else None},
            {"list": [layout.Row(r.title, r.subtitle, r.value if style["showCounts"] else "", images[i] if i < len(images) else None)
                      for i, r in enumerate(rows[:5])]},
            badge)
    p.header(name, avatar, subtitle, badge)
    p.text(p.body_top, style["title"] or title, _font(800, 84), p.title)

    shape = style["shape"]
    rounded = round_images if shape == "auto" else shape == "round"
    size, gap, y = 140, 26, p.body_top + 150
    for i, row in enumerate(rows[:5]):
        image = _open(images[i]) if i < len(images) else None
        picture = _square(image, size) if image else _placeholder(size, tuple(c // 2 for c in p.accent))
        _paste(p.canvas, _circle(picture, size) if rounded else _rounded(picture, 20), (PAD, y))
        draw.text((PAD + size + 30, y + 14), str(i + 1), font=_font(800, 34), fill=p.accent)
        left = PAD + size + 80
        draw.text((left, y + 8), _fit(draw, row.title, _font(800, 42), W - left - PAD), font=_font(800, 42), fill=p.title)
        if row.subtitle:
            draw.text((left, y + 62), _fit(draw, row.subtitle, _font(500, 28), W - left - PAD),
                      font=_font(500, 28), fill=p.body)
        if row.value and style["showCounts"]:
            draw.text((left, y + (100 if row.subtitle else 66)), row.value, font=_font(700, 24), fill=p.accent)
        y += size + gap
    p.footer()
    return p.jpeg()
