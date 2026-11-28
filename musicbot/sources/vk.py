from vkpymusic import KateMobileClient, Service
from vkpymusic.models import Song

from ..models import Track


class VKSource:
    code = "vk"

    def __init__(self, token: str) -> None:
        self._service = Service(KateMobileClient.user_agent, token)

    @staticmethod
    def _track(song: Song) -> Track:
        return Track(
            source="vk",
            id=f"{song.owner_id}_{song.track_id}",
            title=song.title,
            artist=song.artist,
            duration=int(song.duration or 0),
            stream_url=song.url or None,
        )

    async def search(self, query: str, limit: int = 30) -> list[Track]:
        songs = await self._service.search_songs_by_text_async(query, count=limit)
        return [self._track(s) for s in songs]

    async def get(self, audio_id: str) -> Track | None:
        songs = await self._service.get_songs_by_id_async([audio_id])
        return self._track(songs[0]) if songs else None
