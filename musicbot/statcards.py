"""Statistics cards: «итоги месяца», top artists, top tracks and «недавно слушал(а)».

The numbers come from stats.fm (Spotify / Apple Music history), else they are counted from the
ListenBrainz history (Lane, SoundCloud… through a scrobbler app).
"""

import asyncio
import unicodedata
from .sources.ranking import squash, master_match
import re
import time
from collections import Counter
from collections import OrderedDict
from dataclasses import dataclass
from html import escape

from . import poster, wrapped
from .nowplaying import ListenBrainzUnavailable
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
PROVIDERS = {"statsfm":"stats.fm", "listenbrainz":"ListenBrainz", "lastfm":"Last.fm"}


def provider(user):
    selected = user.get("stat_source")
    if selected in PROVIDERS and user.get(selected):
        return selected
    return next((service for service in PROVIDERS if user.get(service)), None)


def source_key(user):
    service = provider(user)
    return user["id"], service, user.get(service)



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
    local: bool = False

    def __post_init__(self) -> None:
        # Telegram refuses a whole inline answer over one caption longer than 1024 characters.
        if len(self.caption) > 1000:
            self.caption = self.caption[:1000].rsplit("\n", 1)[0]


def _period(days: int) -> tuple[int, int]:
    now = int(time.time() * 1000)
    return now - days * DAY_MS, now


def _streams(n: int | None) -> str:
    return f"{n} {plural(n, ('раз', 'раза', 'раз'))}" if n else ""


def same_recording(artist, title, duration, credits, name, seconds):
    """Match catalog artwork without replacing the player's original display metadata."""
    def norm(text):
        return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())
    if not artist or not title or not credits or not name:
        return False
    def split_artists(value):
        return re.split(r",\s*|\s+(?:&|feat\.?|ft\.?|featuring)\s+", value, flags=re.I)

    names = split_artists(artist)
    credits = [part for credit in credits for part in split_artists(credit or "")]
    feat = re.search(r"\s*[\[(](?:feat\.?|ft\.?|featuring)\s+(.+)[\])]$",name,re.I)
    if feat and norm(name)!=norm(title):
        for guest in split_artists(feat[1]):
            if norm(guest) not in map(norm, credits):
                credits.append(guest)
        name = name[:feat.start()]
    if duration:
        if not seconds:
            return False
        # Catalog cuts can differ by a short intro. Only relax for exact joint credits.
        joint = (len(names) > 1 and norm(name) == norm(title)
                 and list(map(norm, names)) == list(map(norm, credits))
                 and not re.search(r"\b(remix|live|cover|edit|slowed|sped|version)\b", title, re.I))
        tolerance = max(3, min(8, duration * 0.03)) if joint else 3
        if abs(seconds-duration) > tolerance:
            return False
    left,right=norm(title),norm(name)
    if left!=right and not master_match(left,right,duration,seconds):
        # A second title in a different script, e.g. クロノスタシス - Chronostasis.
        if not duration:
            return False
        full,short=sorted((left,right),key=len,reverse=True)
        parts=re.split(r"\s+[-–—]\s+|\s*[/／]\s+|\s+[(（]",full.rstrip(")）"))
        if len(parts)!=2 or short not in parts or not all(parts):
            return False
        if not any(re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]",x) for x in parts):
            return False
        if not any(re.fullmatch(r"[a-z][a-z0-9 .,'’!?-]*",x) for x in parts):
            return False
        if re.search(r"\b(?:live|remix|mix|cover|version|edit|slowed|acoustic|instrumental|karaoke|remaster\w*|sped|demo|radio|reverb|nightcore)\b",full):
            return False
    def same(a,b):
        if norm(a)==norm(b):
            return True
        if duration and len(norm(a))>=5 and norm(a).replace(" ","")==norm(b).replace(" ",""):
            return True
        if bool(re.search("[а-яё]",norm(a))) == bool(re.search("[а-яё]",norm(b))):
            return False
        def latin(x):
            return squash(re.sub(r"(?<=[аеиоуыэюя])й", "", norm(x)))
        return squash(a)==squash(b) or bool(duration and latin(a)==latin(b))
    return norm(artist)==norm(", ".join(credits)) or (
        len(names)==len(credits) and all(same(a,b) for a,b in zip(names,credits)))


def matched_cover(now, match):
    if now.cover:
        return now.cover
    if match.cover and same_recording(now.artist, now.title, now.duration,
            re.split(r",\s*|\s+&\s+",match.artist or ""), match.title, match.duration):
        return match.cover
    return None


class StatCards:
    """Statistics are fetched once per 10 minutes; the picture is drawn every time, so a new
    style (or the editor's preview) shows at once."""

    def __init__(self, sharing) -> None:
        self.sharing = sharing
        self._periods: OrderedDict[tuple, tuple[float, "Period"]] = OrderedDict()
        self._recent: OrderedDict[tuple, tuple[float, list[Listening]]] = OrderedDict()
        self._images: OrderedDict[str, bytes | None] = OrderedDict()
        self._art = OrderedDict()
        self._pending_art = {}
        self._jobs = {}
        self._art_slots = asyncio.Semaphore(8)
        self._photos: OrderedDict[tuple, tuple[float, str, str]] = OrderedDict()

    async def _shared(self, key, create):
        # Concurrent inline requests and previews reuse one fetch or one Telegram upload.
        if key not in self._jobs:
            task = asyncio.create_task(create())
            self._jobs[key] = task
            def finished(done):
                self._jobs.pop(key, None)
                if not done.cancelled():
                    done.exception()
            task.add_done_callback(finished)
        return await asyncio.shield(self._jobs[key])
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
        key = (source_key(db_user), kind, range_,
               db_user.get("stat_style"), db_user.get("platform"), db_user.get("platform_name"), bg_mtime, icon_v)
        cached = self._photos.get(key)
        if cached and time.monotonic() - cached[0] < (15 if kind=="recent" else CACHE_SECONDS):
            self._photos.move_to_end(key)
            return cached[1], cached[2]
        async def upload():
            card = await self.make(db_user, name, kind, range_)
            file_id = await self.sharing.stash_photo(db_user["id"], card.jpeg)
            if not card.local:
                self._put(self._photos, key, (time.monotonic(), file_id, card.caption), 200)
            return file_id, card.caption
        return await self._shared(("photo", key), upload)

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
        key = (*source_key(db_user), days)
        cached = self._periods.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        return await self._shared(("period", key), lambda: self._load_period(db_user, days, key))

    async def _load_period(self, db_user, days, key):
        service = provider(db_user)
        if service == "lastfm":
            client = self.sharing.lastfm
            args = db_user["lastfm"], db_user.get("lastfm_key")
            if days == 30:
                period = _count(await client.history(*args, days=30))
                period.minutes = None
            else:
                artists, songs = await client.tops(*args, days=days)
                period = Period(0, None, 0, artists, [
                    (Track("lf", "", t.title, t.artist, t.duration, t.cover, t.album), n) for t,n in songs])
        elif service == "statsfm":
            user = db_user["statsfm"]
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
            since = int(time.time()) - days * 86400
            try:
                listens = await self.sharing.listenbrainz.listens_since(user, since)
            except ListenBrainzUnavailable:
                listens = []
            if not listens:
                listens = await self.sharing.local_scrobbles(db_user["id"], since)
                period = _count(listens)
                period.local = True
                return period
            period = _count(listens)

        else:
            raise NoData("Подключи stats.fm, Last.fm или ListenBrainz во вкладке «Карточки»: статистика берётся оттуда")
        await self._fill_covers(period)
        self._put(self._periods, key, (time.monotonic(), period))
        return period

    async def _fetch(self, url):
        if not url:
            return None
        if url in self._images:
            return self._images[url]
        try:
            raw = await asyncio.wait_for(self.sharing.fetch(url), 2)
            if raw and await asyncio.to_thread(_open, raw) is not None:
                self._put(self._images, url, raw, 160)
                return raw
        except Exception:
            pass
        return None

    async def _lookup(self, key, lookup):
        entry = self._art.get(key)
        if entry and time.monotonic() < entry[0]:
            return entry[1]
        async def run():
            try:
                async with self._art_slots:
                    url = await asyncio.wait_for(lookup(), 4)
            except Exception:
                url = None
            self._put(self._art, key, (time.monotonic() + (3600 if url else 30), url), 512)
            return url
        if key not in self._pending_art:
            task = asyncio.create_task(run())
            self._pending_art[key] = task
            task.add_done_callback(lambda _: self._pending_art.pop(key, None))
        return await asyncio.shield(self._pending_art[key])

    async def _catalog(self, artist, title, duration, sc):
        def norm(t):
            return " ".join(unicodedata.normalize("NFC",t).casefold().split())
        if sc:
            tracks = await self.sharing.music.soundcloud.search(f"{artist} {title}",limit=6,expected_artist=artist)
            for hit in tracks:
                if norm(hit.artist)==norm(artist) and norm(hit.title)==norm(title) and (
                        not duration or abs(duration-hit.duration)<=3) and await self._fetch(hit.cover):
                    return hit.cover
            return None
        if title:
            rows = await self.sharing.db.conn.execute_fetchall(
                "SELECT cover FROM tracks WHERE title IN (?,?) AND artist=? AND cover LIKE 'https://%' "
                "AND source IN ('sp','dz','sc','vk') AND (?=0 OR abs(duration-?)<=3) LIMIT 3",
                (title,unicodedata.normalize('NFD',title),artist,duration,duration))
            for row in rows:
                if await self._fetch(row["cover"]):
                    return row["cover"]
        yt = self.sharing.music.youtube
        hits = await asyncio.to_thread(yt._query, f"{artist} {title}".strip(), "songs" if title else "artists", 6)
        for hit in hits:
            if title:
                credits = [a.get("name","") for a in hit.get("artists") or []]
                if not same_recording(artist, title, duration, credits, hit.get("title"), hit.get("duration_seconds")):
                    continue
            elif norm(hit.get("artist") or "")!=norm(artist):
                continue
            thumbs = hit.get("thumbnails") or []
            if thumbs and (url:=thumbs[-1].get("url")) and await self._fetch(url):
                return url
        return None

    async def artwork(self, track, platform=""):
        if track.cover and await self._fetch(track.cover):
            return track.cover
        artist = track.artist or ""
        title = unicodedata.normalize("NFC",track.title or "").removesuffix(" 🅴").strip()
        if not artist or not title:
            return None
        sc = "soundcloud" in (platform or getattr(track,"platform","") or "").casefold() or getattr(track,"source","")=="sc"
        if not sc and getattr(track,"source","")=="yt" and track.id:
            # Follow the audio ID only when the stored display metadata agrees as well.
            saved = await self.sharing.db.get_track(track.key)
            if (saved and saved.cover and saved.cover != track.cover and saved.title==title
                    and saved.artist==artist and abs(saved.duration-track.duration)<=3
                    and await self._fetch(saved.cover)):
                return saved.cover
        key = (artist,title,track.duration or 0,sc)
        url = await self._lookup(key, lambda: self._catalog(*key))
        if not url and not sc and track.duration and (platform or getattr(track,"platform","") or "").casefold() in (
                "", "listenbrainz", "last.fm", "скробблер", "hidemusic"):
            # External scrobblers may omit the player. Require title, artist and duration.
            sc_key = (artist, title, track.duration, True)
            return await self._lookup(sc_key, lambda: self._catalog(*sc_key))
        return url

    async def _fill_covers(self, period):
        async def artist_image(name, picture):
            if picture and await self._fetch(picture):
                return picture
            if name:
                return await self._lookup(("artist",name), lambda:self._catalog(name,"",0,False))
        async def fill(t):
            t.cover = await self.artwork(t)
        tasks = [artist_image(name,picture) for name,_,picture,_ in period.artists]
        images = await asyncio.gather(*tasks, *(fill(t) for t,_ in period.tracks))
        known = {_main_artist(t.artist): t.cover for t, _ in reversed(period.tracks) if t.cover}
        period.artists = [(name,n,images[i] or known.get(name),sub)
                          for i,(name,n,_,sub) in enumerate(period.artists)]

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
        covers = await asyncio.gather(*[self._fetch(t.cover) for t, _ in recap.tracks[:5]])
        avatar, badge, background = await self._extras(db_user)
        if period.local:
            style = {**(style or {}), "title": "Скробблы HideMusic · 30 дней"}
        jpeg = await asyncio.to_thread(wrapped.render, recap, name, avatar, list(covers), style, badge, background)
        me = await self.sharing.bot.me()
        return Card(jpeg, wrapped.caption(recap, me.username), period.local)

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
        if period.local:
            label += " · скробблы HideMusic"
        jpeg = await self._render(db_user, name, title, label, rows, kind == "artists", style)
        lines = [f"{'👤' if kind == 'artists' else '🎵'} <b>{title} {label}</b>", ""]
        lines += [f"{n}. {escape(r.title)}" + (f" — {escape(r.subtitle)}" if kind == "tracks" else "")
                  for n, r in enumerate(rows, 1)]
        return Card(jpeg, "\n".join(lines + ["", f"🎧 @{(await self.sharing.bot.me()).username}"]), period.local)

    async def _recent_listens(self, db_user: dict) -> list[Listening]:
        key = source_key(db_user)
        cached = self._recent.get(key)
        if cached and time.monotonic() - cached[0] < 15:
            return cached[1]
        recent: list[Listening] = []
        service = provider(db_user)
        if service == "lastfm":
            recent = await self.sharing.lastfm.history(db_user["lastfm"], db_user.get("lastfm_key"))
        elif service == "statsfm":
            recent = await self.sharing.statsfm.recent(db_user["statsfm"], 5)
        if service == "listenbrainz":
            try:
                recent = await self.sharing.listenbrainz.recent(db_user["listenbrainz"], 5)
            except ListenBrainzUnavailable:
                recent = []
            if not recent:
                return await self.sharing.local_scrobbles(db_user["id"], limit=5)
        urls = await asyncio.gather(*(self.artwork(t) for t in recent))
        for t, url in zip(recent, urls):
            t.cover = url
        self._put(self._recent, key, (time.monotonic(), recent))
        return recent

    async def _recent_card(self, db_user: dict, name: str, style: dict | None) -> Card:
        recent = await self._recent_listens(db_user)
        if not recent:
            raise NoData("Подключи stats.fm, Last.fm или ListenBrainz во вкладке «Карточки», и тут появятся последние треки")
        rows = [Row(r.cover, r.title, r.artist) for r in recent]
        local = all(r.platform == "HideMusic" for r in recent)
        label = "скробблы HideMusic" if local else "последние треки"
        jpeg = await self._render(db_user, name, "Недавно слушал(а)", label, rows, False, style)
        lines = ["🕘 <b>Недавно слушал(а)</b>", ""] + [f"• {escape(r.subtitle)} — {escape(r.title)}" for r in rows]
        return Card(jpeg, "\n".join(lines + ["", f"🎧 @{(await self.sharing.bot.me()).username}"]), local)

    async def _render(self, db_user: dict, name: str, title: str, subtitle: str, rows: list[Row],
                      round_images: bool, style: dict | None) -> bytes:
        images = await asyncio.gather(*[self._fetch(r.image) for r in rows])
        avatar, badge, background = await self._extras(db_user)
        return await asyncio.to_thread(render_list, name, avatar, title, subtitle, rows, list(images), round_images,
                                       style, badge, background)


@dataclass
class Period:
    plays: int
    minutes: int | None
    distinct: int
    artists: list[tuple[str, int, str | None, str]]  # name, plays, picture, subtitle
    tracks: list[tuple[Track, int]]
    local: bool = False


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
        tracks=[(Track("sc" if "soundcloud" in (listen.platform or "").casefold() else "lb", "", listen.title, listen.artist, listen.duration, listen.cover, listen.album), n)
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
    if style["theme"] in poster.amp.THEMES:
        return poster.amp.library(style,name,title,subtitle,rows,images,round_images)
    if style["theme"] == "xp":
        from . import xp_views
        return xp_views.library(style,name,avatar,badge,title,subtitle,rows,images,round_images)
    p = poster.Poster(style, images[0] if images else None, background)
    draw = p.draw
    if p.free:
        from . import layout
        return p.render_free(
            {"name": name, "subtitle": subtitle, "heading": style["title"] or title},
            {"avatar": avatar if style["showAvatar"] else None, "cover": images[0] if images else None},
            {"list": [layout.Row(r.title, r.subtitle, r.value if style["showCounts"] else "", images[i] if i < len(images) else None, artist=round_images)
                      for i, r in enumerate(rows[:5])]},
            badge)
    p.header(name, avatar, subtitle, badge)
    p.text(p.body_top, style["title"] or title, _font(800, 84), p.title)

    rounded = round_images
    size, gap, y = 140, 26, p.body_top + 150
    for i, row in enumerate(rows[:5]):
        image = _open(images[i]) if i < len(images) else None
        picture = _square(image, size) if image else _placeholder(size, tuple(c // 2 for c in p.accent))
        _paste(p.canvas, _circle(picture, size) if rounded else picture.convert("RGBA"), (PAD, y))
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
