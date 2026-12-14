"""A piece of a track as a voice message, a ringtone or a video note («кружок»)."""

import asyncio
import math
import re
from html import escape
from pathlib import Path

from aiogram import Bot
from aiogram.types import BufferedInputFile, FSInputFile

from .config import Config
from .downloader import DownloadError, Progress
from .models import Track
from .service import Music
from .sharing import Sharing

# format -> (longest piece in seconds, what the user sees)
FORMATS = {
    "voice": (300, "Голосовое"),
    "iphone": (40, "Рингтон iPhone"),  # iOS refuses ringtones longer than 40 s
    "mp3": (300, "Рингтон MP3"),
    "circle": (60, "Кружок"),          # Telegram's limit for video notes
}
MIN_SECONDS = 3
CIRCLE = 640


def clamp(start: float, end: float, fmt: str, duration: int) -> tuple[float, float]:
    longest = FORMATS[fmt][0]
    if not (math.isfinite(start) and math.isfinite(end)):
        start, end = 0.0, float(MIN_SECONDS)
    start = max(0.0, min(start, max(duration - MIN_SECONDS, 0) if duration else start))
    end = max(start + MIN_SECONDS, min(end, start + longest, duration or end))
    return round(start, 2), round(end - start, 2)


async def _ffmpeg(ffmpeg: str, *args: str) -> None:
    proc = await asyncio.create_subprocess_exec(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout=300)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise DownloadError("Обработка заняла слишком много времени") from None
    if proc.returncode != 0:
        raise DownloadError(f"Не получилось вырезать кусок ({err.decode(errors='ignore')[-120:].strip()})")


def _name(track: Track) -> str:
    return re.sub(r'[\\/:*?"<>|]+', " ", track.full_title).strip()[:80] or "track"


async def cut_and_send(
    bot: Bot, cfg: Config, music: Music, sharing: Sharing, user_id: int, track: Track,
    start: float, end: float, fmt: str, progress: Progress,
) -> None:
    start, length = clamp(start, end, fmt, track.duration)
    span = ["-ss", str(start), "-t", str(length)]
    async with music.downloader.download(track, 192, progress) as result:
        progress.stage = "convert"
        folder: Path = result.path.parent
        if fmt == "voice":
            out = folder / "piece.ogg"
            await _ffmpeg(cfg.ffmpeg, *span, "-i", str(result.path), "-vn", "-ac", "1", "-c:a", "libopus", "-b:a", "64k", str(out))
            progress.stage = "upload"
            await bot.send_voice(user_id, FSInputFile(out), caption=f"✂️ {escape(track.full_title)}", request_timeout=300)
        elif fmt == "iphone":
            out = folder / "piece.m4r"
            await _ffmpeg(cfg.ffmpeg, *span, "-i", str(result.path), "-vn", "-c:a", "aac", "-b:a", "192k", "-f", "ipod", str(out))
            progress.stage = "upload"
            await bot.send_document(
                user_id, FSInputFile(out, filename=f"{_name(track)}.m4r"),
                caption="📱 Рингтон для iPhone: сохрани файл, открой его в GarageBand и экспортируй как рингтон",
                request_timeout=300,
            )
        elif fmt == "mp3":
            out = folder / "piece.mp3"
            await _ffmpeg(cfg.ffmpeg, *span, "-i", str(result.path), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(out))
            progress.stage = "upload"
            await bot.send_audio(
                user_id, FSInputFile(out, filename=f"{_name(track)} (рингтон).mp3"),
                title=f"{track.title} (рингтон)", performer=track.artist or None, duration=int(length),
                thumbnail=BufferedInputFile(result.thumb, "cover.jpg") if result.thumb else None,
                request_timeout=300,
            )
        else:  # circle: the cover as a still video with the piece as sound
            cover = folder / "cover.jpg"
            cover.write_bytes(await sharing.fetch(track.cover) or result.thumb or b"")
            out = folder / "piece.mp4"
            image = ["-loop", "1", "-framerate", "15", "-i", str(cover)] if cover.stat().st_size else [
                "-f", "lavfi", "-i", f"color=c=0x8b5cf6:s={CIRCLE}x{CIRCLE}:r=15",
            ]
            await _ffmpeg(
                cfg.ffmpeg, *image, *span, "-i", str(result.path), "-map", "0:v", "-map", "1:a",
                "-vf", f"scale={CIRCLE}:{CIRCLE}:force_original_aspect_ratio=increase,crop={CIRCLE}:{CIRCLE},format=yuv420p",
                "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-c:a", "aac", "-b:a", "128k",
                "-shortest", "-t", str(length), "-movflags", "+faststart", str(out),
            )
            progress.stage = "upload"
            await bot.send_video_note(
                user_id, FSInputFile(out), length=CIRCLE, duration=int(length), request_timeout=300,
            )
    progress.stage = "done"
