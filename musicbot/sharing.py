"""Files for inline mode and «сейчас слушает» posts.

Inline results can only use files already uploaded to Telegram, so tracks and cards are first
sent to a storage chat (STORAGE_CHAT_ID, the user's own chat with the bot, or an admin's) to get a file_id.
"""

import asyncio
import io
import json
import logging
import time
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass

import aiohttp
from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramServerError,
)
from aiogram.types import (
    BufferedInputFile, FSInputFile, InputMediaAudio, InputMediaPhoto, InputRichBlockAudio,
    InputRichBlockPhoto, InputRichMessage, User,
)

from . import cards, platforms
from .config import Config
from .db import Database
from .downloader import DownloadError, Progress
from .lyrics import Lyrics
from .models import Track, fmt_duration
from .nowplaying import LastFm, ListenBrainz, Listening, StatsFm
from .service import Music
from .statcards import StatCards
from .ui import audio_caption

log = logging.getLogger(__name__)

AVATAR_TTL = 3600
MAX_FETCH_BYTES = 10 * 1024 * 1024  # 10 MB cap on downloaded covers/images
AVATAR_CACHE_LIMIT = 500
CARD_CACHE_LIMIT = 500


def _lru_put(cache: OrderedDict, key, value, limit: int) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > limit:
        cache.popitem(last=False)


@dataclass
class NowPlaying:
    track: Track
    playing: bool            # False: paused or the last finished track
    position: float | None   # seconds into the track, when known (the Mini App player knows it)


class Sharing:
    def __init__(self, bot: Bot, cfg: Config, db: Database, music: Music) -> None:
        self.bot, self.cfg, self.db, self.music = bot, cfg, db, music
        self.lastfm = LastFm(cfg.lastfm_api_key)
        self.statsfm = StatsFm()
        self.listenbrainz = ListenBrainz()
        self.lyrics = Lyrics()
        self.stats = StatCards(self)
        self._avatars: OrderedDict[int, tuple[float, bytes | None]] = OrderedDict()
        self._cards: OrderedDict[tuple, str] = OrderedDict()
        self._icon_version: OrderedDict[int, float] = OrderedDict()
        # The card photo an inline result was offered with, reused when the audio gets attached.
        self.card_posts: OrderedDict[tuple[int, str], str] = OrderedDict()
        self._uploads: dict[tuple[str, int], asyncio.Task] = {}
        self._http: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        await self.lastfm.close()
        await self.statsfm.close()
        await self.listenbrainz.close()
        await self.lyrics.close()
        if self._http:
            await self._http.close()

    def _storages(self, user_id: int) -> list[int]:
        """Where a file can be parked: the storage chat, else the user, else an admin.
        Someone who never pressed Start can't be written to, but can still share a card."""
        chats = [self.cfg.storage_chat_id] if self.cfg.storage_chat_id else []
        return list(dict.fromkeys(chats + [user_id, *sorted(self.cfg.admin_ids)]))

    async def _stash(self, user_id: int, send) -> object:
        """Sends a file to a storage chat and removes the message: only the file_id is needed."""
        error: Exception | None = None
        for chat_id in self._storages(user_id):
            for attempt in range(3):
                try:
                    message = await send(chat_id)
                except TelegramForbiddenError as e:
                    error = e
                    break  # this chat is closed to the bot, try the next one
                except (TelegramServerError, TelegramNetworkError) as e:
                    error = e
                    log.warning("Telegram failed to take a file (try %d): %s", attempt + 1, e)
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                if chat_id != self.cfg.storage_chat_id:
                    with suppress(TelegramBadRequest):
                        await message.delete()
                return message
        raise error or RuntimeError("no chat to store the file in")

    # audio
    def audio_file(self, track: Track, quality: int, user_id: int) -> asyncio.Task:
        """A task resolving to the track's file_id; concurrent requests for one track share it."""
        key = (track.key, quality)
        if not (task := self._uploads.get(key)):
            task = asyncio.create_task(self._upload_audio(track, quality, user_id))
            self._uploads[key] = task
            # Once done, the file_id is in the database; the task isn't needed anymore.
            task.add_done_callback(lambda _: self._uploads.pop(key, None))
            task.add_done_callback(_log_failure)
        return task

    async def _upload_audio(self, track: Track, quality: int, user_id: int) -> str:
        if file_id := await self.db.get_file(track.key, quality):
            return file_id
        me = await self.bot.me()
        async with self.music.downloader.download(track, quality, Progress()) as result:
            message = await self._stash(user_id, lambda chat_id: self.bot.send_audio(
                chat_id,
                FSInputFile(result.path, filename=result.filename),
                title=track.title,
                performer=track.artist or None,
                duration=track.duration or None,
                thumbnail=BufferedInputFile(result.thumb, "cover.jpg") if result.thumb else None,
                caption=audio_caption(track, quality, me.username),
                disable_notification=True,
                request_timeout=600,
            ))
        await self.db.set_file(track.key, quality, message.audio.file_id)
        return message.audio.file_id

    # cards
    async def fetch(self, url: str | None) -> bytes | None:
        if not url:
            return None
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        try:
            async with self._http.get(url) as resp:
                resp.raise_for_status()
                chunks = []
                total = 0
                async for chunk in resp.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > MAX_FETCH_BYTES:
                        return None
                    chunks.append(chunk)
                return b"".join(chunks)
        except Exception:
            return None

    async def avatar(self, user_id: int) -> bytes | None:
        cached = self._avatars.get(user_id)
        if cached and time.monotonic() - cached[0] < AVATAR_TTL:
            return cached[1]
        data = None
        try:
            photos = await self.bot.get_user_profile_photos(user_id, limit=1)
            if photos.total_count:
                buf = io.BytesIO()
                await self.bot.download(photos.photos[0][-1].file_id, destination=buf)
                data = buf.getvalue()
        except Exception:
            log.warning("No avatar for %s", user_id, exc_info=True)
        _lru_put(self._avatars, user_id, (time.monotonic(), data), AVATAR_CACHE_LIMIT)
        return data

    def background_path(self, user_id: int):
        return self.cfg.data_dir / "backgrounds" / f"{user_id}.jpg"

    async def save_background(self, user_id: int, data: bytes) -> None:
        """The user's own picture for the «Своя» card: any common format, iPhone HEIC included."""
        jpeg = await asyncio.to_thread(_prepare_background, data)
        path = self.background_path(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(jpeg)

    async def background(self, user_id: int) -> bytes | None:
        path = self.background_path(user_id)
        return path.read_bytes() if path.exists() else None

    def saved_style(self, db_user: dict, column: str) -> dict | None:
        """A stats or profile card style as stored (poster.normalize fills the rest)."""
        try:
            return json.loads(db_user.get(column) or "null")
        except ValueError:
            return None

    # where the user listens
    def platform_icon_path(self, user_id: int):
        return self.cfg.data_dir / "platforms" / f"{user_id}.png"

    async def save_platform_icon(self, user_id: int, data: bytes) -> None:
        png = await asyncio.to_thread(_prepare_icon, data)
        path = self.platform_icon_path(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)
        self._icon_version[user_id] = time.time()  # cards made with the old icon are stale

    def icon_version(self, user_id: int) -> float:
        return self._icon_version.get(user_id, 0)

    async def badge(self, db_user: dict):
        icon = None
        if db_user.get("platform") == platforms.CUSTOM and (path := self.platform_icon_path(db_user["id"])).exists():
            icon = path.read_bytes()
        return platforms.badge(db_user, icon)

    async def card_style(self, user_id: int) -> dict:
        raw = (await self.db.get_user(user_id)).get("card_style")
        try:
            return cards.normalize_style(json.loads(raw) if raw else None)
        except ValueError:
            return cards.normalize_style(None)

    async def render_card(self, user: User, track: Track, theme: str, caption: str,
                          position: float | None = None, style: dict | None = None) -> bytes:
        """`style` overrides the saved one for the «Своя» theme (the editor's live preview)."""
        db_user = await self.db.get_user(user.id)
        card_style = style or await self.card_style(user.id)
        async def _no_lyrics():
            return None
        lyrics_coro = (
            self.lyrics.for_track(
                track.artist, track.title, track.album, track.duration, position,
                count=card_style.get("lyricsLines", 4),
            )
            if db_user.get("card_lyrics") else _no_lyrics()
        )
        cover, avatar, badge, lyric_info = await asyncio.gather(
            self.fetch(track.cover), self.avatar(user.id), self.badge(db_user), lyrics_coro
        )
        known = position is not None and track.duration > 0
        data = cards.CardData(
            name=user.first_name or user.username or "кто-то",
            title=track.title,
            artist=track.artist,
            album=track.album,
            cover=cover,
            avatar=avatar,
            caption=caption,
            progress=min(position / track.duration, 1.0) if known else None,
            elapsed=fmt_duration(int(position) or 1) if known else None,
            total=fmt_duration(track.duration) if track.duration else None,
            badge=badge,
            lyrics=lyric_info[0] if lyric_info else None,
            lyric_active=lyric_info[1] if lyric_info else -1,
        )
        background = None
        if theme == "custom":
            path = self.background_path(user.id)
            if card_style.get("bg") == "image" and path.exists():
                background = path.read_bytes()
        return await asyncio.to_thread(cards.render, data, theme, card_style, background)

    async def stash_photo(self, user_id: int, jpeg: bytes) -> str:
        """Uploads a picture to get its file_id (for inline and prepared messages)."""
        message = await self._stash(user_id, lambda chat_id: self.bot.send_photo(
            chat_id, BufferedInputFile(jpeg, "image.jpg"), disable_notification=True,
        ))
        return message.photo[-1].file_id

    async def card_file(self, user: User, track: Track, theme: str, caption: str,
                        position: float | None = None) -> str:
        # Cards with a timeline are one-offs; plain ones are reused (a «Своя» card per style version).
        db_user = await self.db.get_user(user.id)
        use_lyrics = bool(db_user.get("card_lyrics"))
        cs = await self.card_style(user.id) if (theme == "custom" or use_lyrics) else {}
        style_tag = json.dumps(cs, sort_keys=True) if theme == "custom" else ""
        lyrics_tag = (cs.get("lyricsSide"), cs.get("lyricsLines"), cs.get("lyricsSize")) if use_lyrics else None
        bg_path = self.background_path(user.id)
        bg_mtime = bg_path.stat().st_mtime if (theme == "custom" and bg_path.exists()) else 0
        platform = (db_user.get("platform"), db_user.get("platform_name"), self._icon_version.get(user.id))
        key = (user.id, track.key, theme, caption, style_tag, bg_mtime, platform, lyrics_tag) if position is None else None
        if key and key in self._cards:
            self._cards.move_to_end(key)
            return self._cards[key]
        jpeg = await self.render_card(user, track, theme, caption, position)
        message = await self._stash(user.id, lambda chat_id: self.bot.send_photo(
            chat_id, BufferedInputFile(jpeg, "card.jpg"), disable_notification=True,
        ))
        if key:
            _lru_put(self._cards, key, message.photo[-1].file_id, CARD_CACHE_LIMIT)
        return message.photo[-1].file_id

    # what's playing
    async def matched(self, now: Listening) -> Track | None:
        """A track a player reported, matched to a playable YouTube song: the audio comes from
        YouTube, the names and cover from what the player said."""
        match = await self.music.youtube.match(Track("lf", "", now.title, now.artist, now.duration, album=now.album))
        if not match:
            return None
        track = Track(
            source=match.source, id=match.id, title=now.title, artist=now.artist,
            duration=now.duration or match.duration, cover=now.cover or match.cover, album=now.album or match.album,
        )
        await self.db.save_tracks([track])
        return track

    async def apple_cover(self, title: str, artist: str) -> str | None:
        """The song's cover from the iTunes catalog (public, no key): the iPhone sends no picture."""
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        try:
            async with self._http.get("https://itunes.apple.com/search", params={
                    "term": f"{artist} {title}", "entity": "song", "limit": 1}) as resp:
                found = (await resp.json(content_type=None)).get("results") or []
            art = found[0].get("artworkUrl100") if found else None
            return art.replace("100x100bb", "600x600bb") if art else None
        except Exception:
            log.debug("iTunes cover lookup failed", exc_info=True)
            return None

    async def apple_song(self, country: str, song_id: str) -> dict | None:
        """A song from the iTunes catalog by its Apple Music id: title, artist, album, length and cover."""
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
        try:
            async with self._http.get("https://itunes.apple.com/lookup",
                                      params={"id": song_id, "country": country, "entity": "song"}) as resp:
                found = [r for r in (await resp.json(content_type=None)).get("results") or []
                         if r.get("wrapperType") == "track"]
        except Exception:
            log.warning("iTunes lookup failed for %s", song_id, exc_info=True)
            return None
        if not found:
            return None
        song = found[0]
        art = song.get("artworkUrl100")
        return {"title": song.get("trackName") or "", "artist": song.get("artistName") or "",
                "album": song.get("collectionName"), "duration": (song.get("trackTimeMillis") or 0) // 1000,
                "cover": art.replace("100x100bb", "600x600bb") if art else None}

    async def push_now(self, user_id: int, song: dict, position: int | None = None) -> None:
        """Remembers the song as what the user plays now (from an iPhone Shortcut or a shared link)."""
        await self.db.set_user(user_id, pushed=json.dumps(
            {**song, "position": position, "ts": int(time.time())}, ensure_ascii=False))

    async def stop_now(self, user_id: int) -> None:
        """The player paused or stopped: what it pushed is no longer «now playing»."""
        await self.db.set_user(user_id, pushed=None)

    async def scrobble(self, user_id: int, song: dict, at: int) -> None:
        """A song the user listened to (from a scrobbler): it counts in the month and the profile."""
        track = await self.matched(Listening(song["title"], song.get("artist", ""), song.get("album"), None, False,
                                             duration=song.get("duration") or 0))
        if track:
            await self.db.add_listen(user_id, track.key, at)

    async def _pushed_listening(self, db_user: dict) -> NowPlaying | None:
        """The song an iPhone Shortcut sent (Apple Music, or whatever plays there). Shown for a while after:
        until the song should have ended, or ten minutes when its length is unknown."""
        try:
            pushed = json.loads(db_user.get("pushed") or "null")
        except ValueError:
            return None
        if not pushed or not pushed.get("title"):
            return None
        age = time.time() - pushed["ts"]
        if age > 6 * 3600:
            return None
        duration, position = pushed.get("duration") or 0, pushed.get("position")
        left = duration - (position or 0) if duration else 600
        cover = pushed.get("cover") or await self.apple_cover(pushed["title"], pushed.get("artist", ""))
        now = Listening(pushed["title"], pushed.get("artist", ""), pushed.get("album"), cover, age < left + 30,
                        duration=duration)
        if not (track := await self.matched(now)):
            return None
        if position is not None:
            position = min(position + age, track.duration) if track.duration else position + age
        return NowPlaying(track, now.playing, position)

    async def _lastfm_listening(self, db_user: dict) -> NowPlaying | None:
        """The current (or last) track from Last.fm. It doesn't know the position."""
        if not (self.lastfm.enabled and db_user.get("lastfm")):
            return None
        now: Listening | None = await self.lastfm.listening(db_user["lastfm"])
        if not now or not now.title or not (track := await self.matched(now)):
            return None
        return NowPlaying(track, now.playing, None)

    async def _listenbrainz_listening(self, db_user: dict) -> NowPlaying | None:
        """Lane, SoundCloud and any other player, through a scrobbler app. The position is an estimate."""
        if not db_user.get("listenbrainz"):
            return None
        now: Listening | None = await self.listenbrainz.listening(db_user["listenbrainz"])
        if not now or not now.title or not (track := await self.matched(now)):
            return None
        position = now.position
        if position is not None and track.duration:
            position = min(position, track.duration)
        return NowPlaying(track, now.playing, position)

    async def _statsfm_listening(self, db_user: dict) -> NowPlaying | None:
        """The current (or last) Spotify / Apple Music track from stats.fm, with its position."""
        if not db_user.get("statsfm"):
            return None
        now: Listening | None = await self.statsfm.listening(db_user["statsfm"])
        if not now or not now.title:
            return None
        if now.spotify_id:
            # A Spotify track: the bot plays such tracks by matching them on YouTube by itself.
            track = Track(source="sp", id=now.spotify_id, title=now.title, artist=now.artist,
                          duration=now.duration, cover=now.cover, album=now.album)
        else:
            match = await self.music.youtube.match(Track("sf", "", now.title, now.artist, now.duration))
            if not match:
                return None
            track = Track(source=match.source, id=match.id, title=now.title, artist=now.artist,
                          duration=now.duration or match.duration, cover=now.cover or match.cover,
                          album=now.album or match.album)
        await self.db.save_tracks([track])
        position = min(now.position, track.duration) if now.position is not None and track.duration else now.position
        return NowPlaying(track, now.playing, position)

    async def watch_listenbrainz(self) -> None:
        """Looks at ListenBrainz «playing now» of linked users every 20 s, so a track's start is known."""
        while True:
            try:
                for user in await self.db.listenbrainz_users():
                    try:
                        await self.listenbrainz.watch(user)
                    except Exception:
                        log.debug("ListenBrainz watch failed for %s", user, exc_info=True)
                    await asyncio.sleep(1)
            except Exception:
                log.warning("ListenBrainz watcher failed", exc_info=True)
            await asyncio.sleep(20)

    async def listening(self, db_user: dict) -> NowPlaying | None:
        """What the user listens to. Something playing right now wins over a finished track:
        stats.fm first (it knows the position), then ListenBrainz and Last.fm."""
        fallback = None
        for provider in (self._pushed_listening, self._statsfm_listening, self._listenbrainz_listening,
                         self._lastfm_listening):
            try:
                now = await provider(db_user)
            except Exception:
                log.warning("%s failed", provider.__name__, exc_info=True)
                continue
            if now and now.playing:
                return now
            fallback = fallback or now
        return fallback


def _prepare_background(data: bytes) -> bytes:
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    image.thumbnail((1600, 1600))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return out.getvalue()


def _prepare_icon(data: bytes) -> bytes:
    """An app icon: a 256 px square PNG, transparency kept."""
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGBA")
    image = ImageOps.fit(image, (256, 256), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def rich_post(card_file_id: str, audio_file_id: str | None = None) -> InputRichMessage:
    """One post: the card and, below it, the track playable right in the chat."""
    blocks = [InputRichBlockPhoto(photo=InputMediaPhoto(media=card_file_id))]
    if audio_file_id:
        blocks.append(InputRichBlockAudio(audio=InputMediaAudio(media=audio_file_id)))
    return InputRichMessage(blocks=blocks)


def _log_failure(task: asyncio.Task) -> None:
    """Background uploads nobody awaits: their errors go to the log, not to "never retrieved"."""
    if task.cancelled() or not (error := task.exception()):
        return
    if isinstance(error, DownloadError):
        log.info("Background upload failed: %s", error)
    else:
        log.error("Background upload failed", exc_info=error)


async def safe_upload(task: asyncio.Task) -> str | None:
    try:
        return await task
    except DownloadError as e:
        log.info("Upload failed: %s", e)
    except Exception:
        log.exception("Upload failed")
    return None
