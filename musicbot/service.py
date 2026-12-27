import asyncio
import logging
import random
import time
from collections import Counter, OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from secrets import token_urlsafe
from math import ceil
from typing import AsyncIterator

import aiohttp
from aiogram.types import Message, Chat, CallbackQuery

from .config import Config
from .db import Database
from .downloader import Downloader
from .links import SHORT_LINK, parse_link
from .models import SOURCES, Track
from .sources import BandcampSource, DeezerSource, SoundCloudSource, SpotifySource, VKSource, YouTubeSource, ranking

log = logging.getLogger(__name__)

PAGE_SIZE = 8


@dataclass
class Session:
    """A list of tracks shown in one bot message, with paging."""

    kind: str  # search | collection | history | favorites
    title: str  # the query for searches, a header otherwise
    source: str | None
    tracks: list[Track]
    page: int = 0
    failed: bool = False
    token: str = field(default_factory=lambda: token_urlsafe(8), compare=False)

    @property
    def pages(self) -> int:
        return max(1, ceil(len(self.tracks) / PAGE_SIZE))

    @property
    def page_tracks(self) -> list[Track]:
        return self.tracks[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]

    def find(self, key: str) -> Track | None:
        return next((t for t in self.tracks if t.key == key), None)


class Music:
    MAX_SESSIONS = 5000

    def __init__(self, cfg: Config, db: Database) -> None:
        self.cfg = cfg
        self.db = db
        self.youtube = YouTubeSource()
        self.deezer = DeezerSource()
        self.soundcloud = SoundCloudSource()
        self.bandcamp = BandcampSource()
        # Always on: links work without keys, search only with a working Web API.
        self.spotify = SpotifySource(cfg.spotify_client_id, cfg.spotify_client_secret)
        self.vk = VKSource(cfg.vk_token) if cfg.vk_enabled else None
        self.downloader = Downloader(cfg, self.youtube, self.vk)
        self.busy: Counter[int] = Counter()
        self._sessions: OrderedDict[tuple[int, int], Session] = OrderedDict()
        self._http: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        await asyncio.gather(self.spotify.probe(), self.bandcamp.probe())

    async def close(self) -> None:
        await self.downloader.close()
        for closable in (self.spotify, self.deezer, self.bandcamp):
            await closable.close()
        if self._http:
            await self._http.close()

    # sources
    def source(self, code: str | None):
        return {
            "yt": self.youtube, "dz": self.deezer, "sc": self.soundcloud,
            "bc": self.bandcamp, "sp": self.spotify, "vk": self.vk,
        }.get(code or "")

    def enabled_sources(self) -> list[str]:
        """Sources you can search in."""
        return [code for code in SOURCES if self.source(code) and getattr(self.source(code), "can_search", True)]

    def pick_source(self, code: str) -> str:
        return code if code in self.enabled_sources() else "yt"

    def search_input(self, default, text):
        explicit, query = ranking.source_query(text)
        if explicit and explicit not in self.enabled_sources():
            raise ValueError(f"{SOURCES[explicit][0]} сейчас недоступен")
        if not query:
            raise ValueError("Укажи название трека после источника")
        return explicit or self.pick_source(default), query, bool(explicit)

    async def search(self, code: str, query: str) -> list[Track]:
        request = self.source(code).search(query)
        hits = await asyncio.wait_for(request, 4) if code == "sc" else await request
        tracks = ranking.prioritize(query, hits)
        await self.db.save_tracks(tracks)
        return tracks

    async def search_all(self, priority: str, query: str, timeout: float = 7) -> list[Track]:
        """Every source at once; the priority one's results first, then the songs only others found."""
        codes = sorted(self.enabled_sources(), key=lambda c: c != priority)

        async def one(code: str) -> list[Track]:
            try:
                return await asyncio.wait_for(self.source(code).search(query), timeout)
            except Exception as e:
                log.warning("Search in %s failed for %r: %s", code, query, e)
                return []

        found = await asyncio.gather(*(one(code) for code in codes))
        seen, tracks = set(), []
        for results in found:
            for track in ranking.prioritize(query, results):
                # The same song from another catalog is a duplicate: Deezer and Spotify play via YouTube anyway.
                name = (ranking.squash(track.artist.split(",")[0]), ranking.squash(track.title))
                if name in seen:
                    continue
                seen.add(name)
                tracks.append(track)
        await self.db.save_tracks(tracks)
        return ranking.prioritize(query, tracks)

    # links
    async def parse(self, text: str) -> tuple[str, str] | None:
        """Like parse_link, but also follows short links (link.deezer.com, on.soundcloud.com…)."""
        if short := SHORT_LINK.search(text):
            if not self._http:
                self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
            try:
                async with self._http.get(short.group(), allow_redirects=True) as resp:
                    text = str(resp.url)
            except Exception:
                log.warning("Could not follow %s", short.group(), exc_info=True)
        return parse_link(text)

    async def open_link(self, kind: str, ident: str) -> tuple[str | None, list[Track], str | None]:
        """Returns (collection title, tracks, cover); the title is None for a single track."""
        code = kind[:2]  # "yt_track" -> "yt"
        if kind.endswith("_track"):
            track = await self.track(f"{code}:{ident}")
            return None, [track] if track else [], track.cover if track else None
        opener = {
            "sp_album": self.spotify.album, "sp_playlist": self.spotify.playlist,
            "dz_album": self.deezer.album, "dz_playlist": self.deezer.playlist,
            "yt_playlist": self.youtube.playlist,
            "sc_page": self.soundcloud.open, "bc_page": self.bandcamp.open,
        }[kind]
        title, tracks, cover = await opener(ident)
        await self.db.save_tracks(tracks)
        return title, tracks, cover

    async def track(self, key: str) -> Track | None:
        if track := await self.db.get_track(key):
            return track
        code, _, ident = key.partition(":")
        source = self.source(code)
        try:
            track = await source.get(ident) if source else None
        except Exception:
            log.exception("Could not fetch track %s", key)
            return None
        if track:
            await self.db.save_tracks([track])
        return track

    # «Моя волна»
    async def wave(self, user_id: int, seed_key: str | None = None, exclude: set[str] = frozenset()) -> list[Track]:
        """Endless radio: songs similar to the seed, or to a random liked or recently played track."""
        seed = await self.track(seed_key) if seed_key else None
        if not seed:
            # Likes, downloads and what was played in the app lately: the more played, the likelier.
            recent = await self.db.listens_since(user_id, int(time.time()) - 30 * 86400)
            pool = (await self.db.get_favorites(user_id, 30)) + (await self.db.get_history(user_id, 30)) + recent[-60:]
            seed = random.choice(pool) if pool else None
        if seed and seed.source != "yt":
            seed = await self.youtube.match(seed)
        if not seed:
            # A new user with no history: start from what's popular.
            seed = next(iter(await self.youtube.search("top hits", limit=5)), None)
        if not seed:
            return []
        tracks = [t for t in await self.youtube.radio(seed.id) if t.key not in exclude]
        await self.db.save_tracks(tracks)
        return tracks

    # sessions, keyed by the message that shows them
    def remember(self, message: Message, session: Session) -> None:
        key = (message.chat.id, message.message_id)
        self._sessions[key] = session
        self._sessions.move_to_end(key)
        while len(self._sessions) > self.MAX_SESSIONS:
            self._sessions.popitem(last=False)

    def resolve_list(self, call: CallbackQuery) -> tuple[Message | None, Session | None]:
        """A missing Telegram message can only be recovered in its owner's private chat."""
        op, _, arg = call.data.partition(":")
        token = arg if op in ("all", "close") else arg.partition(":")[2]
        msg = call.message
        if isinstance(msg, Message):
            session = self.recall(msg)
            if token and (not session or session.token != token):
                return None, None
            return msg, session
        if token:
            for (chat, mid), session in reversed(self._sessions.items()):
                if chat == call.from_user.id and session.token == token:
                    msg = Message(message_id=mid, date=int(time.time()),
                                  chat=Chat(id=chat, type="private")).as_(call.bot)
                    return msg, session
        return None, None

    def recall(self, message: Message | None) -> Session | None:
        if message is None:
            return None
        return self._sessions.get((message.chat.id, message.message_id))

    def forget(self, message: Message) -> None:
        self._sessions.pop((message.chat.id, message.message_id), None)

    # per-user download limit
    @asynccontextmanager
    async def busy_slot(self, user_id: int, weight: int = 1) -> AsyncIterator[None]:
        self.busy[user_id] += weight
        try:
            yield
        finally:
            self.busy[user_id] -= weight
            if self.busy[user_id] <= 0:
                del self.busy[user_id]

