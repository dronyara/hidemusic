"""Song recognition (Shazam) for voice messages, video notes, videos and recordings from the Mini App."""

import asyncio
import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from shazamio import Shazam

from .models import Track
from .service import Music

log = logging.getLogger(__name__)

SAMPLE_SECONDS = 15


@dataclass
class Recognized:
    title: str
    artist: str
    cover: str | None
    album: str | None
    year: str | None
    track: Track | None  # the playable match found on YouTube


class Recognizer:
    def __init__(self, ffmpeg: str, music: Music) -> None:
        self.ffmpeg = ffmpeg
        self.music = music
        self._shazam = Shazam()

    async def close(self) -> None:
        await self._shazam.close()

    async def _sample(self, source: Path, out: Path, duration: int) -> None:
        """A mono 15-second piece: from the start of short clips, from a third into long ones."""
        start = 0 if duration <= SAMPLE_SECONDS + 5 else min(60, duration // 3)
        proc = await asyncio.create_subprocess_exec(
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(start), "-t", str(SAMPLE_SECONDS),
            "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "48k", str(out),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout=60)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError("ffmpeg timeout") from None
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg: {err.decode(errors='ignore')[-300:]}")

    async def recognize_file(self, source: Path, duration: int = 0) -> Recognized | None:
        workdir = Path(tempfile.mkdtemp(prefix="shazam-"))
        try:
            sample = workdir / "sample.ogg"
            await self._sample(source, sample, duration)
            result = await self._shazam.recognize(str(sample))
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        found = result.get("track")
        if not found:
            return None
        metadata = {
            item.get("title"): item.get("text")
            for section in found.get("sections") or [] for item in section.get("metadata") or []
        }
        images = found.get("images") or {}
        recognized = Recognized(
            title=found.get("title") or "",
            artist=found.get("subtitle") or "",
            cover=images.get("coverarthq") or images.get("coverart"),
            album=metadata.get("Album"),
            year=metadata.get("Released"),
            track=None,
        )
        recognized.track = await self._playable(recognized)
        return recognized

    async def recognize_bytes(self, data: bytes, suffix: str = ".webm") -> Recognized | None:
        workdir = Path(tempfile.mkdtemp(prefix="rec-"))
        try:
            path = workdir / f"recording{suffix}"
            path.write_bytes(data)
            return await self.recognize_file(path)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    async def _playable(self, recognized: Recognized) -> Track | None:
        """The same song on YouTube, with Shazam's cleaner names and cover."""
        wanted = Track(source="shazam", id="", title=recognized.title, artist=recognized.artist, album=recognized.album)
        try:
            match = await self.music.youtube.match(wanted)
        except Exception:
            log.warning("No YouTube match for %s", recognized, exc_info=True)
            return None
        if not match:
            return None
        track = Track(
            source=match.source, id=match.id, title=recognized.title, artist=recognized.artist,
            duration=match.duration, cover=recognized.cover or match.cover, album=recognized.album or match.album,
        )
        await self.music.db.save_tracks([track])
        return track
