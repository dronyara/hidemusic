"""What a user is listening to right now: stats.fm, ListenBrainz and Last.fm.

stats.fm has Spotify's extended API access and shows a user's current track with its position
(and Apple Music too); its public endpoint needs no keys. Last.fm covers players that scrobble
(Spotify, YouTube Music, Яндекс Музыка…) but doesn't know the position.
A direct Spotify login is limited by Spotify to five users per app.
"""

import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import quote

import aiohttp

log = logging.getLogger(__name__)
CACHE_LIMIT = 500


def _lru_set(cache: OrderedDict, key, value, limit: int = CACHE_LIMIT) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > limit:
        cache.popitem(last=False)

API = "https://ws.audioscrobbler.com/2.0/"
CACHE_SECONDS = 15
# Last.fm returns this grey star image when it has no cover.
_NO_COVER = "2a96cbd8b46e442fc41c2b86b821562f"


@dataclass
class Listening:
    title: str
    artist: str
    album: str | None
    cover: str | None
    playing: bool  # False: the last finished track
    position: float | None = None  # seconds into the track, when the service knows it
    duration: int = 0
    spotify_id: str | None = None
    played_at: int = 0  # unix time the listen started, for history entries


class LastFm:
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key
        self._http: aiohttp.ClientSession | None = None
        self._cache: OrderedDict[str, tuple[float, Listening | None]] = OrderedDict()

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def _call(self, method: str, **params) -> dict:
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        params = {"method": method, "api_key": self.api_key, "format": "json", **params}
        async with self._http.get(API, params=params) as resp:
            data = await resp.json(content_type=None)
        if "error" in data:
            raise LookupError(data.get("message") or "Last.fm error")
        return data

    async def user_exists(self, username: str) -> bool:
        try:
            await self._call("user.getinfo", user=username)
            return True
        except LookupError:
            return False

    async def listening(self, username: str) -> Listening | None:
        cached = self._cache.get(username.lower())
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        result = None
        try:
            data = await self._call("user.getrecenttracks", user=username, limit=1, extended=0)
            tracks = data.get("recenttracks", {}).get("track") or []
            track = tracks[0] if isinstance(tracks, list) and tracks else tracks or None
            if track:
                images = [i.get("#text") for i in track.get("image") or [] if i.get("#text")]
                cover = images[-1] if images and _NO_COVER not in images[-1] else None
                result = Listening(
                    title=track.get("name") or "",
                    artist=(track.get("artist") or {}).get("#text", ""),
                    album=(track.get("album") or {}).get("#text") or None,
                    cover=cover,
                    playing=(track.get("@attr") or {}).get("nowplaying") == "true",
                )
        except Exception:
            log.warning("Last.fm lookup failed for %s", username, exc_info=True)
        self._cache[username.lower()] = (time.monotonic(), result)
        return result


LISTENBRAINZ = "https://api.listenbrainz.org/1"
_LISTENBRAINZ_LINK = re.compile(r"(?:listenbrainz\.org/user/)?@?([\w.-]+)/?$", re.I)


def listenbrainz_id(text: str) -> str | None:
    match = _LISTENBRAINZ_LINK.search((text or "").strip().split("?")[0])
    val = match.group(1) if match else None
    return val if val and val not in (".", "..") and ".." not in val else None


class ListenBrainz:
    """Any player a scrobbler app can see: Lane, SoundCloud, Яндекс Музыка… (Pano Scrobbler on Android,
    Web Scrobbler in a browser). Free and needs no keys, unlike Last.fm. No position, like Last.fm."""

    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None
        self._cache: OrderedDict[str, tuple[float, Listening | None]] = OrderedDict()
        self._started: dict[str, tuple[str, float]] = {}  # user -> (track, first seen playing)

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def _get(self, path: str) -> dict:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=10), headers={"User-Agent": "musicbot (telegram)"},
            )
        async with self._http.get(LISTENBRAINZ + path) as resp:
            if resp.status == 404:
                raise LookupError("no such user")
            resp.raise_for_status()
            return (await resp.json(content_type=None)).get("payload") or {}

    async def check(self, user: str) -> str | None:
        try:
            await self._get(f"/user/{user}/listens?count=1")
        except LookupError:
            return "Такого профиля на ListenBrainz нет"
        except Exception:
            return "ListenBrainz сейчас не отвечает, попробуй позже"
        return None

    @staticmethod
    def _listening(listen: dict, playing: bool) -> Listening:
        meta = listen.get("track_metadata") or {}
        info = meta.get("additional_info") or {}
        mapping = meta.get("mbid_mapping") or {}
        release = mapping.get("caa_release_mbid") or info.get("release_mbid")
        return Listening(
            title=meta.get("track_name") or "",
            artist=meta.get("artist_name") or "",
            album=meta.get("release_name") or None,
            cover=f"https://coverartarchive.org/release/{release}/front-500" if release else None,
            playing=playing,
            duration=(info.get("duration_ms") or 0) // 1000 or int(info.get("duration") or 0),
        )

    async def recent(self, user: str, limit: int = 5) -> list[Listening]:
        listens = (await self._get(f"/user/{user}/listens?count={limit}")).get("listens") or []
        return [self._listening(item, False) for item in listens][:limit]

    async def listens_since(self, user: str, since: int, max_pages: int = 12) -> list[Listening]:
        """Every listen after `since` (unix time), newest first, as finished tracks with `played_at` set.
        Pages of 1000 go back in time; a year of heavy listening is capped at `max_pages` pages."""
        found: list[Listening] = []
        max_ts = None
        for _ in range(max_pages):
            path = f"/user/{user}/listens?count=1000&min_ts={since}" + (f"&max_ts={max_ts}" if max_ts else "")
            listens = (await self._get(path)).get("listens") or []
            for item in listens:
                listening = self._listening(item, False)
                listening.played_at = item.get("listened_at") or 0
                found.append(listening)
            if len(listens) < 1000:
                break
            max_ts = listens[-1].get("listened_at")
        return found

    async def _position(self, user: str, duration: int) -> float | None:
        """ListenBrainz doesn't say where in the track the user is. When the music plays on without
        a break, the current track started as the last scrobbled one ended: its start plus length."""
        listens = (await self._get(f"/user/{user}/listens?count=1")).get("listens") or []
        if not listens:
            return None
        info = (listens[0].get("track_metadata") or {}).get("additional_info") or {}
        length = (info.get("duration_ms") or 0) / 1000 or float(info.get("duration") or 0)
        if not length or not listens[0].get("listened_at"):
            return None
        position = time.time() - (listens[0]["listened_at"] + length)
        # A gap between the tracks (a pause, a skip) shows as a position outside the track: unknown then.
        if position < -5 or (duration and position > duration + 30):
            return None
        return max(0.0, min(position, duration)) if duration else max(0.0, position)

    def _seen(self, user: str, listening: Listening) -> float:
        """Unix time this playing track was first seen: a new track starts its own clock."""
        key = f"{listening.artist}|{listening.title}".lower()
        known = self._started.get(user.lower())
        if not known or known[0] != key:
            known = self._started[user.lower()] = (key, time.time())
        return known[1]

    async def watch(self, user: str) -> None:
        """Called every few seconds by the background poller: a track is seen soon after it starts,
        so its position is known even when the scrobbler left a gap before it."""
        now = (await self._get(f"/user/{user}/playing-now")).get("listens") or []
        if now:
            self._seen(user, self._listening(now[0], True))
        else:
            self._started.pop(user.lower(), None)

    async def listening(self, user: str) -> Listening | None:
        cached = self._cache.get(user.lower())
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            listening = cached[1]
            if listening and listening.playing and listening.position is not None:
                listening = Listening(**{**listening.__dict__,
                                         "position": listening.position + time.monotonic() - cached[0]})
            return listening
        result = None
        try:
            now = (await self._get(f"/user/{user}/playing-now")).get("listens") or []
            if now:
                result = self._listening(now[0], True)
                started = self._seen(user, result)
                try:
                    result.position = await self._position(user, result.duration)
                except Exception:
                    log.warning("ListenBrainz position failed for %s", user, exc_info=True)
                if result.position is None:
                    # a pause or a skip before this track: count from when the bot first saw it playing
                    since = time.time() - started
                    if not result.duration or since <= result.duration + 30:
                        result.position = min(since, result.duration) if result.duration else since
            elif recent := await self.recent(user, 1):
                result = recent[0]
        except Exception:
            log.warning("ListenBrainz lookup failed for %s", user, exc_info=True)
        _lru_set(self._cache, user.lower(), (time.monotonic(), result))
        return result


STATSFM = "https://api.stats.fm/api/v1"
STATSFM_CACHE_SECONDS = 8
# "https://stats.fm/user/abc", "stats.fm/abc", "@abc" -> "abc"
_STATSFM_LINK = re.compile(r"(?:stats\.fm/(?:user/)?)?@?([\w.-]+)/?$", re.I)


def statsfm_id(text: str) -> str | None:
    match = _STATSFM_LINK.search((text or "").strip().split("?")[0])
    val = match.group(1) if match else None
    return val if val and val not in (".", "..") and ".." not in val else None


class StatsFm:
    """The public stats.fm API (the one its own app uses). The profile must show "currently playing"."""

    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None
        self._cache: OrderedDict[str, tuple[float, Listening | None]] = OrderedDict()

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def _get(self, path: str) -> dict:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=10), headers={"User-Agent": "Mozilla/5.0 musicbot"},
            )
        async with self._http.get(STATSFM + path) as resp:
            try:
                data = await resp.json(content_type=None)
            except Exception:
                data = {}
        if resp.status >= 400:
            msg = data.get("message") if isinstance(data, dict) else None
            raise LookupError(msg or f"stats.fm HTTP {resp.status}")
        return data if isinstance(data, dict) else {}

    async def check(self, user: str) -> str | None:
        """None if the profile works for us, otherwise what's wrong (for the user)."""
        try:
            profile = (await self._get(f"/users/{user}")).get("item")
        except Exception:
            return "Такого профиля на stats.fm нет"
        if not profile:
            return "Такого профиля на stats.fm нет"
        privacy = profile.get("privacySettings") or {}
        if privacy.get("currentlyPlaying") is False:
            return "В stats.fm скрыто «Сейчас играет»: включи его в Настройки → Приватность"
        return None

    @staticmethod
    def _listening(track: dict, playing: bool, progress_ms: int | None) -> Listening:
        albums = track.get("albums") or [{}]
        spotify_ids = (track.get("externalIds") or {}).get("spotify") or []
        return Listening(
            title=track.get("name") or "",
            artist=", ".join(a.get("name", "") for a in track.get("artists") or []),
            album=albums[0].get("name"),
            cover=albums[0].get("image"),
            playing=playing,
            position=progress_ms / 1000 if progress_ms is not None else None,
            duration=(track.get("durationMs") or 0) // 1000,
            spotify_id=spotify_ids[0] if spotify_ids else None,
        )

    # statistics for the stats cards
    async def profile(self, user: str) -> dict:
        return (await self._get(f"/users/{user}")).get("item") or {}

    async def stats(self, user: str, after_ms: int, before_ms: int) -> dict:
        """{"count": streams, "durationMs": ..., "cardinality": {"tracks", "artists", "albums"}}."""
        return (await self._get(f"/users/{user}/streams/stats?after={after_ms}&before={before_ms}")).get("items") or {}

    async def top(self, user: str, kind: str, after_ms: int, before_ms: int, limit: int = 5) -> list[dict]:
        """kind: tracks | artists | albums | genres; items carry "streams" and the object under `kind[:-1]`."""
        path = f"/users/{user}/top/{kind}?after={after_ms}&before={before_ms}&limit={limit}"
        return (await self._get(path)).get("items") or []

    async def _streams_fallback(self, user: str, limit: int) -> list[Listening]:
        """Fallback when /streams/recent is empty (e.g. Apple Music or older listens)."""
        u = quote(user, safe="")
        items = (await self._get(f"/users/{u}/streams?limit={limit}")).get("items") or []
        ids = [i["trackId"] for i in items if i.get("trackId")]
        if not ids:
            return []
        unique_ids = list(dict.fromkeys(ids))
        tracks = (await self._get(f"/tracks/list?ids={','.join(map(str, unique_ids))}")).get("items") or []
        by_id = {t["id"]: t for t in tracks if t.get("id")}
        return [self._listening(by_id[tid], False, None) for tid in ids if tid in by_id][:limit]

    async def recent(self, user: str, limit: int = 5) -> list[Listening]:
        u = quote(user, safe="")
        try:
            items = (await self._get(f"/users/{u}/streams/recent?limit={limit}")).get("items") or []
        except LookupError:
            items = []
        # The API ignores the limit and sends the whole recent history.
        found = [self._listening(i["track"], False, None) for i in items if i.get("track")][:limit]
        return found or await self._streams_fallback(user, limit)

    async def listening(self, user: str) -> Listening | None:
        cached = self._cache.get(user.lower())
        if cached and time.monotonic() - cached[0] < STATSFM_CACHE_SECONDS:
            listening = cached[1]
            if listening and listening.playing and listening.position is not None:
                # Time went on since the request: so did the track.
                listening = Listening(**{**listening.__dict__,
                                         "position": listening.position + time.monotonic() - cached[0]})
            return listening
        result = None
        try:
            try:
                current = (await self._get(f"/users/{user}/streams/current")).get("item")
            except LookupError:
                current = None  # Apple Music accounts: stats.fm has no «playing now» for them («Not implemented»)
            if current and current.get("track"):
                result = self._listening(current["track"], bool(current.get("isPlaying", True)), current.get("progressMs"))
            else:
                # The last finished track. Apple Music shows up here about when a song ends.
                recent = await self.recent(user, 1)
                if recent:
                    result = recent[0]
        except Exception:
            log.warning("stats.fm lookup failed for %s", user, exc_info=True)
        _lru_set(self._cache, user.lower(), (time.monotonic(), result))
        return result
