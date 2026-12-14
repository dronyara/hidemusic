"""Synced lyrics from LRCLIB with YouTube Music fallback (free, no keys) for split «now playing» cards."""

import asyncio
import logging
import re
import time

import aiohttp
from ytmusicapi import YTMusic

log = logging.getLogger(__name__)

API = "https://lrclib.net/api"
CACHE_TTL = 3600
ERROR_TTL = 60
CACHE_LIMIT = 300
_LRC_LINE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]")
_CLEAN_RE = re.compile(r"\s*[\(\[](?:feat\.?|ft\.?|official|video|audio|lyrics|remaster|bonus|explicit)[^\)\]]*[\)\]]", re.I)


def parse_lrc(synced: str) -> list[tuple[float, str]]:
    """Parses LRC text into sorted (seconds, line) pairs, skipping empty/instrumental gaps."""
    out: list[tuple[float, str]] = []
    for raw in synced.splitlines():
        stamps = list(_LRC_LINE.finditer(raw))
        if not stamps:
            continue
        text = _LRC_LINE.sub("", raw).strip()
        if not text:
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
        active = 0
        for i, (ts, _) in enumerate(synced):
            if ts <= position + 0.5:
                active = i
            else:
                break
        start = max(0, min(active - 1, len(synced) - count))
        window = synced[start:start + count]
        return [line for _, line in window], active - start
    if plain:
        return plain[:count], -1
    return None


class Lyrics:
    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None
        self._yt: YTMusic | None = None
        # (artist, title) -> (monotonic_ts, synced_lines, plain_lines)
        self._cache: dict[tuple[str, str], tuple[float, list[tuple[float, str]], list[str]]] = {}

    def _yt_fetch(self, query: str) -> tuple[list[tuple[float, str]], list[str]]:
        """Sync fallback via YouTube Music (handles transliterated Russian artists like 'vyshel pokurit')."""
        if not self._yt:
            self._yt = YTMusic()
        hits = self._yt.search(query, filter="songs", limit=3) or []
        for hit in hits:
            vid = hit.get("videoId")
            if not vid:
                continue
            wp = self._yt.get_watch_playlist(vid) or {}
            lid = wp.get("lyrics")
            if not lid:
                continue
            data = self._yt.get_lyrics(lid, timestamps=True)
            if not data or not data.get("lyrics"):
                continue
            raw = data["lyrics"]
            if isinstance(raw, list):
                synced: list[tuple[float, str]] = []
                for line in raw:
                    text = (getattr(line, "text", None) or (line.get("text") if isinstance(line, dict) else "") or "").strip()
                    if not text or text in ("♪", "♫", "..."):
                        continue
                    start_ms = getattr(line, "start_time", None)
                    if start_ms is None and isinstance(line, dict):
                        start_ms = line.get("start_time")
                    if start_ms is not None:
                        synced.append((float(start_ms) / 1000.0, text))
                if synced:
                    synced.sort(key=lambda item: item[0])
                    return synced, []
            elif isinstance(raw, str):
                plain = [ln.strip() for ln in raw.splitlines() if ln.strip() and ln.strip() not in ("♪", "♫")]
                if plain:
                    return [], plain
        return [], []

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def _session(self) -> aiohttp.ClientSession:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=4),
                headers={"User-Agent": "HideMusic/1.5 (https://github.com/dronyara/hidemusic)"},
            )
        return self._http

    async def _fetch(self, artist: str, title: str, album: str | None, duration: int) -> tuple[list[tuple[float, str]], list[str]]:
        key = (artist.lower().strip(), title.lower().strip())
        cached = self._cache.get(key)
        if cached and time.monotonic() < cached[0]:
            return cached[1], cached[2]

        synced: list[tuple[float, str]] = []
        plain: list[str] = []
        had_error = False
        try:
            http = await self._session()
            clean_title = _CLEAN_RE.sub("", title).strip() or title
            primary_artist = artist.split(",")[0].strip() or artist
            params = {"artist_name": primary_artist, "track_name": clean_title}
            if album:
                params["album_name"] = album
            if duration:
                params["duration"] = str(int(duration))

            item = None
            async with http.get(f"{API}/get", params=params) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    if isinstance(data, dict):
                        item = data

            if not item or not (item.get("syncedLyrics") or item.get("plainLyrics")):
                async with http.get(f"{API}/search", params={"q": f"{primary_artist} {clean_title}"}) as resp:
                    if resp.status == 200:
                        results = await resp.json(content_type=None)
                        if isinstance(results, list):
                            # Prefer synced lyrics, closest duration if known.
                            with_synced = [r for r in results if isinstance(r, dict) and r.get("syncedLyrics")]
                            pool = with_synced or [r for r in results if isinstance(r, dict) and r.get("plainLyrics")]
                            if pool:
                                if duration:
                                    pool.sort(key=lambda r: abs(r["duration"] - duration) if r.get("duration") else float("inf"))
                                item = pool[0]

            if item:
                if raw_synced := item.get("syncedLyrics"):
                    synced = parse_lrc(raw_synced)
                if raw_plain := item.get("plainLyrics"):
                    plain = [ln.strip() for ln in raw_plain.splitlines() if ln.strip()]
            if not synced and not plain:
                try:
                    synced, plain = await asyncio.wait_for(
                        asyncio.to_thread(self._yt_fetch, f"{primary_artist} {clean_title}".strip()),
                        timeout=6,
                    )
                except Exception:
                    had_error = True
                    log.debug("YTMusic lyrics fallback failed for %s - %s", artist, title, exc_info=True)
        except Exception:
            had_error = True
            log.debug("LRCLIB lookup failed for %s - %s", artist, title, exc_info=True)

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
        synced, plain = await self._fetch(artist or "", title, album, duration)
        return pick_window(synced, plain, position, count=count)
