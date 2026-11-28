import asyncio
import hashlib
import logging

import aiohttp

from ..models import Track
from . import ydl

log = logging.getLogger(__name__)

# Bandcamp has no public API; this is the endpoint its own search box uses.
SEARCH = "https://bandcamp.com/api/bcsearch_public_api/1/autocomplete_elastic"


def _cover(item: dict) -> str | None:
    # Album art lives at "a<art_id>_<size>.jpg"; size 10 is 1200px.
    if item.get("art_id"):
        return f"https://f4.bcbits.com/img/a{item['art_id']}_10.jpg"
    return item.get("img")


def _track_id(info: dict) -> str:
    """A numeric id when Bandcamp gives one, otherwise a short stable hash of the URL."""
    ident = info.get("track_id") or info.get("id")
    if ident and str(ident).isdigit():
        return str(ident)
    return hashlib.sha1((info.get("webpage_url") or info.get("url") or "").encode()).hexdigest()[:16]


def _ydl_track(info: dict) -> Track:
    return Track(
        source="bc",
        id=_track_id(info),
        title=info.get("track") or info.get("title") or "Без названия",
        artist=info.get("artist") or info.get("uploader") or "",
        duration=int(info.get("duration") or 0),
        cover=info.get("thumbnail"),
        album=info.get("album"),
        url=info.get("webpage_url") or info.get("url"),
    )


class BandcampSource:
    code = "bc"

    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None
        self.can_search = True

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def probe(self) -> None:
        """Bandcamp answers datacenter IPs with a JS "Client Challenge" page instead of results."""
        try:
            await self.search("test", 1)
        except Exception as e:
            self.can_search = False
            log.warning("Bandcamp search is off: %s", e)

    async def search(self, query: str, limit: int = 30) -> list[Track]:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=15), headers={"User-Agent": "Mozilla/5.0"}
            )
        body = {"search_text": query, "search_filter": "t", "full_page": False, "fan_id": None}
        async with self._http.post(SEARCH, json=body) as resp:
            resp.raise_for_status()
            if "json" not in resp.content_type:
                raise RuntimeError("Bandcamp не пускает этот сервер (проверка на бота)")
            results = (await resp.json())["auto"]["results"]
        return [
            Track(
                source="bc",
                id=str(item["id"]),
                title=item.get("name") or "Без названия",
                artist=item.get("band_name") or "",
                cover=_cover(item),
                album=item.get("album_name"),
                url=item.get("item_url_path"),
            )
            for item in results if item.get("type") == "t" and item.get("item_url_path")
        ][:limit]

    async def get(self, track_id: str) -> Track | None:
        return None  # Bandcamp ids can't be looked up; tracks are always known from search or a link

    async def open(self, url: str) -> tuple[str | None, list[Track], str | None]:
        """A track or an album by its page URL."""
        info = await asyncio.to_thread(ydl.extract, url, flat="/album/" in url)
        if info.get("_type") != "playlist":
            track = _ydl_track(info)
            return None, [track], track.cover
        entries = [e for e in info.get("entries") or [] if e and e.get("url")]
        # Album entries are bare links; their details (title, duration) need one request each.
        details = await asyncio.gather(*[asyncio.to_thread(ydl.extract, e["url"]) for e in entries],
                                       return_exceptions=True)
        tracks = [_ydl_track(d) for d in details if isinstance(d, dict)]
        cover = info.get("thumbnail") or (tracks[0].cover if tracks else None)
        for track in tracks:
            track.cover = track.cover or cover
        artist = info.get("uploader") or info.get("artist")
        title = info.get("title") or "Альбом"
        return f"{artist} — {title}" if artist else title, tracks, cover
