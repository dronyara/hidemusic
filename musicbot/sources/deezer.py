import aiohttp

from ..models import Track

# Deezer's public API needs no keys. It serves metadata only; audio is matched on YouTube.
API = "https://api.deezer.com"


class DeezerSource:
    code = "dz"

    def __init__(self) -> None:
        self._http: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    async def _get(self, path: str, **params) -> dict:
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        async with self._http.get(path if path.startswith("http") else API + path, params=params) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(f"Deezer: {data['error']}")
        return data

    @staticmethod
    def _track(item: dict, album: dict | None = None) -> Track:
        album = item.get("album") or album or {}
        return Track(
            source="dz",
            id=str(item["id"]),
            title=item.get("title") or "Без названия",
            artist=(item.get("artist") or {}).get("name", ""),
            duration=int(item.get("duration") or 0),
            cover=album.get("cover_xl") or album.get("cover_big"),
            album=album.get("title"),
        )

    async def search(self, query: str, limit: int = 30) -> list[Track]:
        data = await self._get("/search", q=query, limit=limit)
        return [self._track(t) for t in data.get("data") or [] if t.get("type", "track") == "track"]

    async def get(self, track_id: str) -> Track | None:
        return self._track(await self._get(f"/track/{track_id}"))

    async def _all_tracks(self, page: dict, album: dict | None, limit: int) -> list[Track]:
        tracks = [self._track(t, album) for t in page.get("data") or []]
        while page.get("next") and len(tracks) < limit:
            page = await self._get(page["next"])
            tracks += [self._track(t, album) for t in page.get("data") or []]
        return tracks[:limit]

    async def album(self, album_id: str, limit: int = 500) -> tuple[str, list[Track], str | None]:
        album = await self._get(f"/album/{album_id}")
        tracks = await self._all_tracks(album.get("tracks") or {}, album, limit)
        artist = (album.get("artist") or {}).get("name")
        title = f"{artist} — {album['title']}" if artist else album["title"]
        return title, tracks, album.get("cover_xl")

    async def playlist(self, playlist_id: str, limit: int = 500) -> tuple[str, list[Track], str | None]:
        playlist = await self._get(f"/playlist/{playlist_id}")
        tracks = await self._all_tracks(playlist.get("tracks") or {}, None, limit)
        return playlist.get("title") or "Плейлист", tracks, playlist.get("picture_xl")
