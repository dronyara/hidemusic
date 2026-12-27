"""Synced lyrics from LRCLIB with YouTube Music fallback (free, no keys) for split «now playing» cards."""

import asyncio
import logging
import re
import time
import unicodedata

import aiohttp
from ytmusicapi import YTMusic

log = logging.getLogger(__name__)

API = "https://lrclib.net/api"
CACHE_TTL = 3600
ERROR_TTL = 10
CACHE_LIMIT = 300
_LRC_LINE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]")
_CLEAN_RE = re.compile(r"\s*[\[(](?:official (?:music )?(?:audio|video)|audio|video|lyrics?|lyric video)[\])]", re.I)
_INSTRUMENTAL = re.compile(r"(?:^|[-–—(\[])\s*(?:instrumental(?: version)?|karaoke|инструментал|минус(?:овка)?|без слов)\s*[\])]?$", re.I)
_PLACEHOLDER = re.compile(
    r"(?:instrumental(?: version| track)?|this (?:song|track) is instrumental|music|no lyrics(?: available| found)?|"
    r"lyrics (?:(?:are )?(?:not available|unavailable|not found)|coming soon)(?: for this (?:song|track))?|инструментал(?:ьная композиция)?|без слов|"
    r"нет текста(?: песни)?|текст(?: песни)? (?:недоступен|не доступен|не найден|отсутствует)|"
    r"(?:this )?(?:song|track) (?:has no lyrics|is an instrumental)|instrumental music)", re.I)


def _norm(value: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")))


def _usable(text: str) -> bool:
    key = _norm(text)
    return bool(key and not _PLACEHOLDER.fullmatch(key) and not re.fullmatch(r"(?:verse|chorus|intro|outro|куплет|припев)(?: \d+)?", key))


# Compare complete artist credits across Cyrillic and Latin releases.
_LATIN = str.maketrans(dict(zip(
    "абвгдежзийклмнопрстуфхцчшщъыьэюя",
    ("a", "b", "v", "g", "d", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p",
     "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"),
    strict=True)))


def _same_artist(left, right):
    left, right = _norm(left), _norm(right)
    if left == right:
        return True
    # Require an actual change of script, not two similar spellings in the same alphabet.
    return (len(left) >= 5 and len(right) >= 5
            and len(re.findall("[а-я]", left)) != len(re.findall("[а-я]", right))
            and left.translate(_LATIN) == right.translate(_LATIN))


def _matches(artist, title, duration, candidate_artist, candidate_title, seconds) -> bool:
    if not isinstance(candidate_title, str) or not isinstance(candidate_artist, str):
        return False
    if _norm(title) != _norm(_CLEAN_RE.sub("", candidate_title)) or not _same_artist(artist, candidate_artist):
        return False
    if not duration:
        return True
    try:
        return abs(float(seconds) - duration) <= 3
    except (TypeError, ValueError):
        return False


def _plain(raw) -> list[str]:
    return [line.strip() for line in raw.splitlines() if _usable(line)] if isinstance(raw, str) else []


def parse_lrc(synced: str) -> list[tuple[float, str]]:
    """Parses LRC text into sorted (seconds, line) pairs, skipping empty/instrumental gaps."""
    out: list[tuple[float, str]] = []
    for raw in synced.splitlines():
        stamps = list(_LRC_LINE.finditer(raw))
        if not stamps:
            continue
        text = _LRC_LINE.sub("", raw).strip()
        if not _usable(text):
            continue
        for m in stamps:
            mins, secs, frac = int(m.group(1)), int(m.group(2)), m.group(3) or "0"
            ms = int(frac.ljust(3, "0")[:3])
            out.append((mins * 60 + secs + ms / 1000.0, text))
    out.sort(key=lambda item: item[0])
    return out


def pick_window(
    synced: list[tuple[float, str]],
    plain: list[str],
    position: float | None,
    count: int = 4,
) -> tuple[list[str], int] | None:
    """Returns (lines, active_index) around `position`, or None if no lyrics."""
    if synced:
        if position is None:
            return [line for _, line in synced[:count]], -1
        # Active line: last line whose timestamp has been reached (+0.5s lead for responsiveness).
        active = -1
        for i, (ts, _) in enumerate(synced):
            if ts <= position + 0.5:
                active = i
            else:
                break
        start = max(0, min(active - 1, len(synced) - count))
        window = synced[start:start + count]
        return [line for _, line in window], active - start
    if plain and position is None:
        return plain[:count], -1
    return None


class Lyrics:
    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None
        self._yt: YTMusic | None = None
        self._pending = {}
        self._cache: dict[tuple, tuple[float, list[tuple[float, str]], list[str]]] = {}

    def _yt_fetch(self, artist: str, title: str, duration: int) -> tuple[list[tuple[float, str]], list[str]]:
        query = f"{artist} {title}"
        if not self._yt:
            self._yt = YTMusic()
        hits = self._yt.search(query, filter="songs", limit=3) or []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            names = [a.get("name") for a in hit.get("artists") or [] if isinstance(a, dict) and a.get("name")]
            if not names or not _matches(artist, title, duration, ", ".join(names),
                                         hit.get("title"), hit.get("duration_seconds")):
                continue
            vid = hit.get("videoId")
            if not vid:
                continue
            wp = self._yt.get_watch_playlist(vid) or {}
            queue = wp.get("tracks")
            if queue and queue[0].get("videoId") != vid:
                continue
            lid = wp.get("lyrics")
            if not lid:
                continue
            try:
                data = self._yt.get_lyrics(lid, timestamps=True)
            except Exception:
                data = None
            if not data or not data.get("lyrics"):
                data = self._yt.get_lyrics(lid, timestamps=False)
            if not data or not data.get("lyrics"):
                continue
            raw = data["lyrics"]
            if isinstance(raw, list):
                synced: list[tuple[float, str]] = []
                for line in raw:
                    text = (getattr(line, "text", None) or (line.get("text") if isinstance(line, dict) else "") or "").strip()
                    if not _usable(text):
                        continue
                    start_ms = getattr(line, "start_time", None)
                    if start_ms is None and isinstance(line, dict):
                        start_ms = line.get("start_time", line.get("startTimeMs"))
                    if start_ms is not None:
                        synced.append((float(start_ms) / 1000.0, text))
                if synced:
                    synced.sort(key=lambda item: item[0])
                    return synced, []
                return [], []
            elif isinstance(raw, str):
                plain = _plain(raw)
                return [], plain
        return [], []

    async def close(self) -> None:
        for task in tuple(self._pending.values()):
            task.cancel()
        await asyncio.gather(*self._pending.values(), return_exceptions=True)
        if self._http:
            await self._http.close()

    async def _session(self) -> aiohttp.ClientSession:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=5),
                headers={"User-Agent": "HideMusic/1.5 (https://github.com/dronyara/hidemusic)"},
            )
        return self._http

    async def _fetch(self, artist: str, title: str, album: str | None, duration: int, timed: bool = False) -> tuple[list[tuple[float, str]], list[str]]:
        clean_title = _CLEAN_RE.sub("", title).strip()
        if not _norm(artist) or not _norm(clean_title) or _INSTRUMENTAL.search(clean_title):
            return [], []
        key = (_norm(artist), _norm(clean_title), _norm(album or ""), duration, timed)
        cached = self._cache.get(key)
        if cached and time.monotonic() < cached[0]:
            return cached[1], cached[2]

        synced: list[tuple[float, str]] = []
        plain: list[str] = []
        had_error = False
        try:
            http = await self._session()
            primary_artist = artist.split(",")[0].strip() or artist
            params = {"artist_name": primary_artist, "track_name": clean_title}
            if album:
                params["album_name"] = album
            if duration:
                params["duration"] = str(int(duration))

            def matches(item):
                return isinstance(item, dict) and _matches(
                    artist, clean_title, duration, item.get("artistName"), item.get("trackName"), item.get("duration"))

            search = {"q": f"{primary_artist} {clean_title}"}
            if timed and re.search("[a-z]", artist, re.I) and re.search("[а-яё]", clean_title, re.I):
                # Search both spellings, then verify every artist, the title and duration locally.
                search = {"track_name": clean_title}
            attempts = [("get", params), ("search", search)]
            if "track_name" not in search:
                attempts.append(("search", {"track_name": clean_title, "artist_name": primary_artist}))
            for route, query in attempts:
                try:
                    async with http.get(f"{API}/{route}", params=query) as resp:
                        if resp.status != 200:
                            had_error |= resp.status != 404
                            continue
                        data = await resp.json(content_type=None)
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    had_error = True
                    continue
                results = [data] if route == "get" else data
                if not isinstance(results, list):
                    continue
                candidates = [r for r in results if matches(r)]
                if not candidates:
                    continue
                candidates.sort(key=lambda r: (
                    timed and not r.get("syncedLyrics"),
                    _norm(artist) != _norm(r.get("artistName", "")),
                    bool(album and _norm(album) != _norm(r.get("albumName") or "")),
                    abs(float(r["duration"]) - duration) if duration else 0,
                    not r.get("syncedLyrics"),
                ))
                item = candidates[0]
                if item.get("instrumental") or _INSTRUMENTAL.search(item.get("trackName", "")):
                    break
                raw = item.get("syncedLyrics")
                synced = parse_lrc(raw) if isinstance(raw, str) else []
                plain = _plain(item.get("plainLyrics"))
                if timed and not synced and plain:
                    # A timed card needs actual timestamps. Try other verified sources.
                    continue
                if raw or item.get("plainLyrics"):
                    # A confirmed placeholder is a negative result, not a reason to try another recording.
                    break
            else:
                synced, plain = await asyncio.wait_for(
                    asyncio.to_thread(self._yt_fetch, artist, clean_title, duration), timeout=6)
        except Exception:
            had_error = True
            log.debug("Lyrics lookup failed for %s - %s", artist, title, exc_info=True)

        if key not in self._cache and len(self._cache) >= CACHE_LIMIT:
            self._cache.pop(next(iter(self._cache)))
        ttl = ERROR_TTL if (had_error and not synced and not plain) else CACHE_TTL
        self._cache[key] = (time.monotonic() + ttl, synced, plain)
        return synced, plain

    async def for_track(
        self, artist: str, title: str, album: str | None = None, duration: int = 0, position: float | None = None,
        count: int = 4,
    ) -> tuple[list[str], int] | None:
        if not title:
            return None
        key = (artist, title, album, duration, position is not None)
        if key not in self._pending:
            task = asyncio.create_task(self._fetch(artist or "", title, album, duration, timed=position is not None))
            self._pending[key] = task
            task.add_done_callback(lambda _: self._pending.pop(key, None))
        synced, plain = await asyncio.shield(self._pending[key])
        return pick_window(synced, plain, position, count=count)
