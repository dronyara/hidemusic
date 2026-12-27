import asyncio
import unicodedata
from dataclasses import replace

from ..models import Track
from . import ranking, ydl


_VERSIONS = ("remix", "sped", "slowed", "nightcore", "cover", "reverb", "8d", "instrumental", "karaoke", "live", "edit")


def track_url(track_id: str) -> str:
    return f"https://api.soundcloud.com/tracks/{track_id}"


def _cover(info: dict) -> str | None:
    thumbs = [t for t in info.get("thumbnails") or [] if t.get("url")]
    if not thumbs:
        return info.get("thumbnail")
    # "t500x500" is the largest square SoundCloud serves for artwork.
    return next((t["url"] for t in thumbs if t.get("id") == "t500x500"), thumbs[-1]["url"])


def _is_snippet(info: dict) -> bool:
    """SoundCloud Go+ tracks only give a 30-second preview without a subscription."""
    return info.get("duration") == 30.0 or info.get("policy") == "SNIP"


def _track(info: dict) -> Track:
    return Track(
        source="sc",
        # Flat search results carry ids like "soundcloud:tracks:123".
        id=str(info["id"]).rsplit(":", 1)[-1],
        title=info.get("track") or info.get("title") or "Без названия",
        artist=info.get("uploader") or "",
        duration=int(info.get("duration") or 0),
        cover=_cover(info),
        url=info.get("webpage_url"),
    )


class SoundCloudSource:
    code = "sc"

    async def search(self, query: str, limit: int = 30, *, expected_artist: str = '') -> list[Track]:
        info = await asyncio.to_thread(ydl.extract, f"scsearch{limit}:{query}", flat=True)
        def norm(value):
            return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

        tracks = []
        for entry in info.get("entries") or []:
            if not entry or not entry.get("id") or _is_snippet(entry):
                continue
            track = _track(entry)
            # SoundCloud's uploader may differ from the actual recording credits.
            if expected_artist:
                credits = entry.get("artists") or []
                joined = ", ".join(credits) if isinstance(credits, (list, tuple)) else credits
                if any(norm(expected_artist) == norm(value) for value in (joined, entry.get("artist")) if value):
                    track.artist = expected_artist
            tracks.append(track)
        return tracks

    async def match(self, track: Track) -> Track | None:
        """The same song on SoundCloud, one that really downloads (not a Go+ preview, not DRM-locked).
        Keeps the original's names: SoundCloud titles are often «Artist - Song [FREE DL]»."""
        title = ranking.squash(track.title)
        artist = ranking.squash(track.artist.split(",")[0])
        if not title:
            return None
        for found in (await self.search(f"{track.artist.split(',')[0]} {track.title}", limit=10))[:6]:
            name = ranking.squash(found.title)
            # a remix, sped up or cover is another song: only when the original is one too
            if any(w in name and w not in title for w in _VERSIONS):
                continue
            if title not in name or (artist and artist not in ranking.squash(found.artist) + name):
                continue
            if track.duration and found.duration and abs(found.duration - track.duration) > 15:
                continue
            try:
                info = await asyncio.to_thread(ydl.extract, track_url(found.id), ignore_no_formats_error=True)
            except Exception:
                continue
            if info.get("formats") and not _is_snippet(info):
                return replace(found, title=track.title, artist=track.artist, cover=found.cover or track.cover,
                               album=track.album)
        return None

    async def get(self, track_id: str) -> Track | None:
        # Metadata only: DRM-locked tracks have no formats but still have names.
        return _track(await asyncio.to_thread(ydl.extract, track_url(track_id), ignore_no_formats_error=True))

    async def open(self, url: str, limit: int = 200) -> tuple[str | None, list[Track], str | None]:
        """A track or a set (playlist/album) by its page URL."""
        is_set = "/sets/" in url
        info = await asyncio.to_thread(ydl.extract, url, flat=is_set, playlistend=limit, ignore_no_formats_error=True)
        if info.get("_type") != "playlist":
            track = _track(info)
            return None, [track], track.cover
        entries = info.get("entries") or []
        # Flat set entries often lack titles; fetch the details of those.
        tracks = await asyncio.gather(*[
            self.get(str(e["id"]).rsplit(":", 1)[-1]) if not e.get("title") else asyncio.sleep(0, _track(e))
            for e in entries if e and e.get("id")
        ], return_exceptions=True)
        tracks = [t for t in tracks if isinstance(t, Track)]
        return info.get("title") or "Плейлист", tracks, _cover(info) or (tracks[0].cover if tracks else None)
