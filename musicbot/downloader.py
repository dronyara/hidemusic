import asyncio
import io
import logging
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

import aiohttp
from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1
from PIL import Image
from yt_dlp.utils import DownloadError as YtDlpError

from .config import Config
from .models import MATCHED_ON_YOUTUBE, Track
from .sources import VKSource, YouTubeSource, ydl
from .sources.soundcloud import track_url as soundcloud_url
from .sources.youtube import watch_url

log = logging.getLogger(__name__)


def is_drm(error: Exception) -> bool:
    return "DRM" in str(error)


class DownloadError(Exception):
    """An error whose message is safe to show to the user."""


@dataclass
class Progress:
    stage: str = "queue"  # queue -> search -> download -> convert -> upload -> done
    percent: float = 0.0
    error: str | None = None


@dataclass
class DownloadResult:
    path: Path
    filename: str
    thumb: bytes | None


def _filename(track: Track) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n]+', " ", track.full_title.replace(" — ", " - ")).strip()
    return f"{name[:120] or 'track'}.mp3"


def _square(image: Image.Image) -> Image.Image:
    w, h = image.size
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    return image.crop((left, top, left + side, top + side))


def _images(raw: bytes) -> tuple[bytes, bytes]:
    """Returns (Telegram thumbnail 320px, ID3 cover up to 600px), both JPEG."""
    image = _square(Image.open(io.BytesIO(raw)).convert("RGB"))
    out = []
    for size in (320, min(600, image.width)):
        buf = io.BytesIO()
        image.resize((size, size), Image.LANCZOS).save(buf, "JPEG", quality=88)
        out.append(buf.getvalue())
    return out[0], out[1]


def _tag(path: Path, track: Track, cover: bytes | None) -> None:
    tags = ID3()
    tags.add(TIT2(encoding=3, text=track.title))
    if track.artist:
        tags.add(TPE1(encoding=3, text=track.artist))
    if track.album:
        tags.add(TALB(encoding=3, text=track.album))
    if cover:
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
    tags.save(path)


class Downloader:
    def __init__(self, cfg: Config, youtube: YouTubeSource, vk: VKSource | None) -> None:
        self._cfg = cfg
        self._youtube = youtube
        self._vk = vk
        self._slots = asyncio.Semaphore(cfg.max_parallel)
        self._tmp = cfg.data_dir / "tmp"
        shutil.rmtree(self._tmp, ignore_errors=True)
        self._tmp.mkdir(parents=True, exist_ok=True)
        self._http: aiohttp.ClientSession | None = None

    async def close(self) -> None:
        if self._http:
            await self._http.close()

    @asynccontextmanager
    async def download(self, track: Track, quality: int, progress: Progress) -> AsyncIterator[DownloadResult]:
        """Yields a tagged MP3; the temporary files are removed on exit."""
        limit_mb = self._cfg.max_file_mb
        if track.source == "pod" or (track.source == "yt" and track.duration > self._cfg.max_duration
                                     and any(tag in track.title.casefold() for tag in ("подкаст", "podcast"))):
            if not 0 < track.duration <= 14400:
                raise DownloadError("Подкаст должен быть не длиннее четырёх часов")
            quality = next((q for q in (128,112,96,80,64,56,48,40,32,24)
                            if q <= quality and track.duration*q*125 <= (limit_mb-1)*1000000),24)
        elif track.duration > self._cfg.max_duration:
            raise DownloadError(f"Трек длиннее {self._cfg.max_duration // 60} минут, такое не качаю")
        if track.duration * quality * 125 > limit_mb * 1024 * 1024:
            raise DownloadError(f"В {quality} kbps файл выйдет больше {limit_mb} МБ. Понизь качество в ⚙️ Настройках")

        workdir = self._tmp / uuid.uuid4().hex
        workdir.mkdir()
        try:
            async with self._slots:
                source = await self._fetch(track, workdir, progress)
                progress.stage = "convert"
                out = workdir / "track.mp3"
                await self._convert(source, out, quality)
            if out.stat().st_size > limit_mb * 1024 * 1024:
                raise DownloadError(f"Файл больше {limit_mb} МБ — Telegram его не пропустит")
            thumb = await self._decorate(track, out)
            yield DownloadResult(out, _filename(track), thumb)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    async def _fetch(self, track: Track, workdir: Path, progress: Progress) -> str | Path:
        """Returns a local file or a stream URL that ffmpeg can read."""
        if track.source == "vk":
            progress.stage = "download"
            if not self._vk:
                raise DownloadError("VK не подключён к боту")
            url = track.stream_url
            if not url:
                fresh = await self._vk.get(track.id)
                url = fresh.stream_url if fresh else None
            if not url:
                raise DownloadError("VK не отдаёт этот трек (скорее всего, ограничен правообладателем)")
            return url

        if track.source in MATCHED_ON_YOUTUBE:
            progress.stage = "search"
            urls = await self.youtube_urls(track)
        else:
            urls = [await self.source_url(track)]

        def on_progress(fraction: float) -> None:
            progress.percent = fraction

        searched = track.source in MATCHED_ON_YOUTUBE
        error: YtDlpError | None = None
        i = 0
        while i < len(urls):
            progress.stage = "download"
            try:
                return await asyncio.to_thread(ydl.download, urls[i], workdir, on_progress)
            except YtDlpError as e:
                error = e
                log.warning("yt-dlp failed for %s on %s: %s", track.key, urls[i], str(e)[:200])
                # DRM on SoundCloud, an age limit or a 403 on YouTube: another upload of the same song.
                if track.source != "pod" and not searched and (is_drm(e) or track.source == "yt"):
                    searched = True
                    progress.stage = "search"
                    try:
                        urls += [url for url in await self.youtube_urls(track) if url not in urls]
                    except DownloadError:
                        pass
            i += 1
        if error and "age" in str(error):
            raise DownloadError("YouTube отдаёт этот трек только после входа (18+), а других версий нет") from error
        raise DownloadError("Источник не отдал этот трек. Попробуй позже или другую версию") from error

    async def youtube_urls(self, track: Track) -> list[str]:
        """The best YouTube versions of the track, best first."""
        found = await self._youtube.matches(track)
        if not found:
            raise DownloadError("Не нашёл этот трек на YouTube 😔")
        track.cover = track.cover or found[0].cover
        return [watch_url(match.id) for match in found]

    async def youtube_url(self, track: Track) -> str:
        return (await self.youtube_urls(track))[0]

    async def source_url(self, track: Track) -> str:
        """The page yt-dlp takes the audio from; catalogs without audio are matched on YouTube."""
        if track.source in MATCHED_ON_YOUTUBE:
            return await self.youtube_url(track)
        if track.source in ("yt","pod"):
            return watch_url(track.id)
        if track.source == "sc":
            return soundcloud_url(track.id)
        if track.source == "bc" and track.url:
            return track.url
        raise DownloadError("Не знаю, откуда скачать этот трек")

    async def _convert(self, source: str | Path, out: Path, quality: int) -> None:
        args = [self._cfg.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        if isinstance(source, str):
            args += ["-protocol_whitelist", "file,http,https,tcp,tls,crypto"]
        args += ["-i", str(source), "-vn", "-map_metadata", "-1", "-c:a", "libmp3lame", "-b:a", f"{quality}k", str(out)]
        try:
            proc = await asyncio.create_subprocess_exec(
                *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
            )
        except FileNotFoundError:
            raise DownloadError("На сервере не найден ffmpeg") from None
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=600)
        except TimeoutError:
            proc.kill()
            raise DownloadError("Конвертация заняла слишком много времени") from None
        if proc.returncode != 0:
            log.error("ffmpeg failed: %s", stderr.decode(errors="ignore")[-1500:])
            raise DownloadError("Не удалось сконвертировать аудио")

    async def _decorate(self, track: Track, path: Path) -> bytes | None:
        """Writes ID3 tags with cover art and returns the Telegram thumbnail."""
        thumb = cover = None
        raw = await self._get_bytes(track.cover) if track.cover else None
        if raw:
            try:
                thumb, cover = await asyncio.to_thread(_images, raw)
            except Exception:
                log.warning("Could not process cover %s", track.cover, exc_info=True)
        await asyncio.to_thread(_tag, path, track, cover)
        return thumb

    async def _get_bytes(self, url: str) -> bytes | None:
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        try:
            async with self._http.get(url) as resp:
                resp.raise_for_status()
                return await resp.read()
        except Exception:
            log.warning("Could not download cover %s", url, exc_info=True)
            return None
