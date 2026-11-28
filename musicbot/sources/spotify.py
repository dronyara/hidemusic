import asyncio
import json
import logging
import re

import aiohttp
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials

from ..models import Track

log = logging.getLogger(__name__)

# Spotify serves metadata only; the audio itself is matched on YouTube.
# Links are read from the public embed pages, which need no API keys.
# Search needs the Web API, which only works if the app owner has Premium.
EMBED = "https://open.spotify.com/embed/{kind}/{id}"
_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.+?)</script>', re.S)
PAGE = 10  # the largest page size the Web API accepts for search in development mode


def _cover(entity: dict) -> str | None:
    images = (entity.get("visualIdentity") or {}).get("image") or (entity.get("coverArt") or {}).get("sources") or []
    if not images:
        return None
    return max(images, key=lambda i: i.get("maxWidth") or i.get("width") or 0)["url"]


class SpotifySource:
    code = "sp"

    def __init__(self, client_id: str = "", client_secret: str = "") -> None:
        self._api = spotipy.Spotify(
            auth_manager=SpotifyClientCredentials(client_id=client_id, client_secret=client_secret),
            requests_timeout=10,
            retries=1,
        ) if client_id and client_secret else None
        self.can_search = False
        self._http: aiohttp.ClientSession | None = None

    async def probe(self) -> None:
        """Turns search on only if the Web API actually answers."""
        if not self._api:
            return
        try:
            await asyncio.to_thread(self._api.search, q="test", type="track", limit=1)
            self.can_search = True
        except spotipy.SpotifyException as e:
            log.warning("Spotify search is off: %s", e.msg.strip())
        except Exception:
            log.warning("Spotify search is off", exc_info=True)

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    # search (Web API)
    @staticmethod
    def _api_track(item: dict) -> Track:
        album = item.get("album") or {}
        images = album.get("images") or []
        return Track(
            source="sp",
            id=item["id"],
            title=item["name"],
            artist=", ".join(a["name"] for a in item.get("artists") or []),
            duration=(item.get("duration_ms") or 0) // 1000,
            cover=images[0]["url"] if images else None,
            album=album.get("name"),
        )

    async def search(self, query: str, limit: int = 30) -> list[Track]:
        if not self.can_search:
            raise RuntimeError("Spotify search is not available")

        def fetch() -> list[Track]:
            tracks: list[Track] = []
            for offset in range(0, limit, PAGE):
                items = self._api.search(q=query, type="track", limit=PAGE, offset=offset)["tracks"]["items"]
                tracks += [self._api_track(t) for t in items if t and t.get("id")]
                if len(items) < PAGE:
                    break
            return tracks

        return await asyncio.to_thread(fetch)

    # links (embed pages)
    async def _entity(self, kind: str, ident: str) -> dict:
        if not self._http:
            self._http = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=15),
                headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"},
            )
        async with self._http.get(EMBED.format(kind=kind, id=ident)) as resp:
            resp.raise_for_status()
            html = await resp.text()
        if not (match := _NEXT_DATA.search(html)):
            raise ValueError(f"Spotify embed page for {kind}/{ident} has no data")
        return json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]

    async def get(self, track_id: str) -> Track | None:
        entity = await self._entity("track", track_id)
        return Track(
            source="sp",
            id=track_id,
            title=entity.get("name") or entity.get("title") or "Без названия",
            artist=", ".join(a["name"] for a in entity.get("artists") or []),
            duration=(entity.get("duration") or 0) // 1000,
            cover=_cover(entity),
        )

    async def album(self, album_id: str) -> tuple[str, list[Track], str | None]:
        return await self._collection("album", album_id)

    async def playlist(self, playlist_id: str) -> tuple[str, list[Track], str | None]:
        return await self._collection("playlist", playlist_id)

    async def _collection(self, kind: str, ident: str) -> tuple[str, list[Track], str | None]:
        entity = await self._entity(kind, ident)
        name = entity.get("name") or entity.get("title") or ""
        cover = _cover(entity)
        is_album = kind == "album"
        tracks = [
            Track(
                source="sp",
                id=item["uri"].rsplit(":", 1)[-1],
                title=item.get("title") or "Без названия",
                artist=(item.get("subtitle") or "").replace("\xa0", " "),
                duration=(item.get("duration") or 0) // 1000,
                # Playlist entries carry no covers; the downloader takes the YouTube one.
                cover=cover if is_album else None,
                album=name if is_album else None,
            )
            for item in entity.get("trackList") or []
            if (item.get("uri") or "").startswith("spotify:track:")
        ]
        subtitle = entity.get("subtitle")
        title = f"{subtitle} — {name}" if is_album and subtitle else name
        return title, tracks, cover
