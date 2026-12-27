import asyncio
import logging
import time
import re
from concurrent.futures import ThreadPoolExecutor

from ytmusicapi import YTMusic

from ..models import Track
from . import ranking, ydl
from .ranking import Candidate

log = logging.getLogger(__name__)

_GOOGLE_SIZE = re.compile(r"=w\d+-h\d+.*$")


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _ytm_cover(thumbnails: list[dict] | None) -> str | None:
    if not thumbnails:
        return None
    url = thumbnails[-1]["url"]
    # YT Music hands out 120px covers; the URL suffix picks the size.
    return _GOOGLE_SIZE.sub("=w544-h544-l90-rj", url) if "googleusercontent" in url else url


def _seconds(length: str | None) -> int:
    """"4:09" -> 249."""
    total = 0
    for part in (length or "").split(":"):
        if not part.isdigit():
            return 0
        total = total * 60 + int(part)
    return total


def _ydl_track(info: dict) -> Track:
    artists = info.get("artists") or []
    thumbs = info.get("thumbnails") or []
    return Track(
        source="yt",
        id=info["id"],
        title=info.get("track") or info.get("title") or "Без названия",
        artist=", ".join(artists) or info.get("uploader") or info.get("channel") or "",
        duration=int(info.get("duration") or 0),
        cover=info.get("thumbnail") or (thumbs[-1]["url"] if thumbs else None),
        album=info.get("album"),
    )


class YouTubeSource:
    code = "yt"

    def __init__(self) -> None:
        self._ytm = YTMusic()
        self._matches: dict[tuple[str, str, int, str], list[Track]] = {}

    async def search(self, query: str, limit: int = 30) -> list[Track]:
        return await asyncio.to_thread(self._search, query, limit)

    async def episodes(self, query: str) -> list[Track]:
        if not query.strip():
            return []
        if not hasattr(self, "_episodes"):
            self._episodes = {}
            self._episode_slots = asyncio.Semaphore(4)
        key = query.casefold().strip()
        cached = self._episodes.get(key)
        if cached and time.monotonic() - cached[0] < 300:
            return cached[1]
        hits = await asyncio.wait_for(asyncio.to_thread(self._query, query, "episodes", 10), 4)
        async def convert(hit):
            vid = hit.get("videoId")
            if hit.get("resultType") != "episode" or hit.get("live") or hit.get("isAvailable") is False:
                return
            if not vid or not hit.get("title"):
                return
            duration = hit.get("duration_seconds") or _seconds(hit.get("duration"))
            if not duration:
                async with self._episode_slots:
                    details = (await asyncio.to_thread(self._ytm.get_song, vid)).get("videoDetails") or {}
                if details.get("isLive") or details.get("isUpcoming"):
                    return
                duration = int(details.get("lengthSeconds") or 0)
            if 0 < duration <= 4 * 3600:
                return Track("pod",vid,hit["title"],(hit.get("podcast") or {}).get("name") or "YouTube",
                             duration,_ytm_cover(hit.get("thumbnails")),url=watch_url(vid))
        tasks = [asyncio.create_task(convert(t)) for t in hits[:10]]
        if not tasks:
            return []
        done, pending = await asyncio.wait(tasks,timeout=3.5)
        for t in pending:
            t.cancel()
        results = {}
        for t in tasks:
            if t in done and not t.cancelled() and not t.exception() and (item := t.result()):
                results[item.key] = item
        values = list(results.values())
        if values:
            if len(self._episodes) >= 64:
                self._episodes.pop(next(iter(self._episodes)))
            self._episodes[key] = time.monotonic(),values
        return values

    def _query(self, query: str, kind: str | None, limit: int) -> list[dict]:
        try:
            return self._ytm.search(query, filter=kind, limit=limit)
        except Exception:
            log.warning("YT Music search (%s) failed for %r", kind or "top", query, exc_info=True)
            return []

    def _search(self, query: str, limit: int) -> list[Track]:
        # Songs (official audio), videos (everything only uploaded as a clip) and the overall top,
        # which knows the artist the query names. All three at once.
        with ThreadPoolExecutor(3) as pool:
            songs, videos, top = pool.map(lambda args: self._query(query, *args), [("songs", 20), ("videos", 20), (None, 8)])

        candidates: list[Candidate] = []
        for position, item in enumerate(songs):
            if track := self._ytm_track(item):
                candidates.append(Candidate(track, ranking.views(item.get("views")), True, position=position))
        for position, item in enumerate(videos):
            if video := self._video_candidate(item):
                video.position = position
                candidates.append(video)
        for item in top:
            if item.get("category") != "Top result":
                continue
            found = None
            if item.get("resultType") == "song" and (track := self._ytm_track(item)):
                found = Candidate(track, ranking.views(item.get("views")))
            elif item.get("resultType") == "video":
                found = self._video_candidate(item)
            if found:
                found.top = True
                candidates.append(found)
        for position, (track, plays) in enumerate(self._artist_top_songs(query, top)):
            candidates.append(Candidate(track, plays, is_song=True, artist_hit=True, position=position))

        tracks = ranking.rank(query, candidates)
        return tracks[:limit] or self._search_ydl(query, limit)

    def _artist_top_songs(self, query: str, top: list[dict]) -> list[tuple[Track, float]]:
        """When the query is an artist's name (in any alphabet), that artist's hits."""
        wanted = ranking.squash(query)
        for item in top[:3]:
            if item.get("resultType") != "artist":
                continue
            artist = (item.get("artists") or [{}])[0]
            name = artist.get("name") or item.get("artist") or ""
            if not artist.get("id") or ranking.similar(wanted, ranking.squash(name)) < 0.8:
                continue
            try:
                songs = (self._ytm.get_artist(artist["id"]).get("songs") or {}).get("results") or []
            except Exception:
                log.warning("Could not load top songs of %s", name, exc_info=True)
                return []
            return [(track, ranking.views(song.get("views"))) for song in songs if (track := self._ytm_track(song))]
        return []

    @staticmethod
    def _video_candidate(item: dict) -> Candidate | None:
        if not item.get("videoId"):
            return None
        channel = ", ".join(a["name"] for a in item.get("artists") or [] if a.get("name"))
        raw = item.get("title") or ""
        title, artist, reupload = ranking.clean_video(raw, channel)
        track = Track(
            source="yt",
            id=item["videoId"],
            title=title or "Без названия",
            artist=artist,
            duration=item.get("duration_seconds") or _seconds(item.get("duration") or item.get("length")),
            cover=_ytm_cover(item.get("thumbnails")),
        )
        return Candidate(track, ranking.views(item.get("views")), is_song=False, reupload=reupload, raw_title=raw)

    @staticmethod
    def _ytm_track(item: dict) -> Track | None:
        if not item.get("videoId"):
            return None
        return Track(
            source="yt",
            id=item["videoId"],
            title=item.get("title") or "Без названия",
            artist=", ".join(a["name"] for a in item.get("artists") or [] if a.get("name")),
            duration=item.get("duration_seconds") or _seconds(item.get("length")),
            cover=_ytm_cover(item.get("thumbnails") or item.get("thumbnail")),
            album=(item.get("album") or {}).get("name"),
        )

    def _search_ydl(self, query: str, limit: int) -> list[Track]:
        info = ydl.extract(f"ytsearch{limit}:{query}", flat=True)
        return [_ydl_track(e) for e in info.get("entries") or [] if e and e.get("id")]

    async def get(self, video_id: str) -> Track | None:
        info = await asyncio.to_thread(ydl.extract, watch_url(video_id), process=False)
        return _ydl_track(info)

    async def playlist(self, playlist_id: str, limit: int = 200) -> tuple[str, list[Track], str | None]:
        info = await asyncio.to_thread(
            ydl.extract, f"https://www.youtube.com/playlist?list={playlist_id}", flat=True, playlistend=limit
        )
        entries = [_ydl_track(e) for e in info.get("entries") or [] if e and e.get("id")]
        return info.get("title") or "Плейлист", entries, entries[0].cover if entries else None

    async def radio(self, video_id: str, limit: int = 40) -> list[Track]:
        """Songs similar to the given one (YT Music's "radio" for a track)."""

        def fetch() -> list[Track]:
            items = self._ytm.get_watch_playlist(videoId=video_id, radio=True, limit=limit)["tracks"]
            return [track for item in items if (track := self._ytm_track(item))]

        return await asyncio.to_thread(fetch)

    async def match(self, track: Track) -> Track | None:
        """Finds the YouTube song that best matches a track from another service."""
        found = await self.matches(track)
        return found[0] if found else None

    async def matches(self, track: Track, count: int = 3) -> list[Track]:
        """The best YouTube versions of a track, best first: a fallback when one won't download."""
        cache_key = (track.artist, track.title, track.duration, track.album or "")
        if cache_key in self._matches:
            return self._matches[cache_key][:count]
        candidates = (await self.search(f"{track.artist} {track.title}", limit=10))[:8]
        title, credits = ranking.recording_parts(track)
        if not title or not credits:
            return []
        exact, unlabelled = [], []
        for c in candidates:
            name, artists = ranking.recording_parts(c)
            if artists != credits or (track.duration and (not c.duration or abs(c.duration-track.duration)>3)):
                continue
            level = ranking.master_match(title, name, track.duration, c.duration)
            if name == title or level == 2:
                exact.append(c)
            elif level == 1:
                album_year = ranking.master_parts((c.album or "").casefold())[1]
                if not album_year or album_year == ranking.master_parts(title)[1]:
                    unlabelled.append(c)
        candidates = exact or unlabelled
        if track.duration:
            # Prefer the closest duration, with a small penalty for lower search rank.
            def score(item: tuple[int, Track]) -> float:
                rank, candidate = item
                diff = abs(candidate.duration - track.duration) if candidate.duration else 30
                return diff + rank * 2

            candidates = [c for _, c in sorted(enumerate(candidates), key=score)]
        if candidates:
            candidates = ranking.prioritize(f"{track.artist} {track.title}", candidates)
            if track.album:
                album = track.album.strip().casefold()
                candidates.sort(key=lambda c: (c.album or "").strip().casefold() != album)
            self._matches[cache_key] = candidates
        return candidates[:count]
