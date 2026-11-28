"""An animated «сейчас слушаю» video note: a spinning vinyl with the cover, a progress ring and the song."""

import asyncio
import math
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .cards import _accent, _open, _placeholder, blur
from .config import Config
from .downloader import DownloadError, Progress
from .models import Track
from .service import Music
from .sharing import Sharing

SIZE = 640
FPS = 15
SECONDS = 15
DISC = 480
RPM = 33  # a real record's speed


def _disc(cover: Image.Image) -> Image.Image:
    """The record: black vinyl with grooves, the cover as its label, the spindle hole."""
    disc = Image.new("RGBA", (DISC, DISC), (0, 0, 0, 0))
    draw = ImageDraw.Draw(disc)
    draw.ellipse((0, 0, DISC - 1, DISC - 1), fill=(14, 14, 16, 255))
    for r in range(DISC // 2 - 8, DISC // 4, -6):
        c = DISC // 2
        draw.ellipse((c - r, c - r, c + r, c + r), outline=(38, 38, 42, 255), width=1)
    label = ImageOps.fit(cover, (DISC // 2 + 40, DISC // 2 + 40), Image.LANCZOS)
    mask = Image.new("L", label.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, *label.size), fill=255)
    offset = (DISC - label.size[0]) // 2
    disc.paste(label, (offset, offset), mask)
    c = DISC // 2
    draw.ellipse((c - 9, c - 9, c + 9, c + 9), fill=(10, 10, 12, 255))
    return disc


def _sheen() -> Image.Image:
    """A soft light reflection that stays still while the record turns: sells the spin."""
    sheen = Image.new("RGBA", (DISC, DISC), (0, 0, 0, 0))
    ImageDraw.Draw(sheen).pieslice((0, 0, DISC, DISC), 200, 245, fill=(255, 255, 255, 40))
    ImageDraw.Draw(sheen).pieslice((0, 0, DISC, DISC), 20, 65, fill=(255, 255, 255, 22))
    mask = Image.new("L", (DISC, DISC), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, DISC, DISC), fill=255)
    sheen.putalpha(Image.composite(sheen.getchannel("A"), mask.point(lambda _: 0), mask))
    return sheen.filter(ImageFilter.GaussianBlur(6))


class Frames:
    def __init__(self, cover_bytes: bytes | None, start: float, length: float, duration: int) -> None:
        cover = _open(cover_bytes) or _placeholder(DISC, (139, 92, 246))
        self.accent = _accent(cover)
        bg = blur(ImageOps.fit(cover, (SIZE, SIZE), Image.LANCZOS), 40)
        self.background = Image.blend(bg, Image.new("RGB", (SIZE, SIZE), (0, 0, 0)), 0.55)
        self.disc = _disc(cover)
        self.sheen = _sheen()
        self.start, self.length, self.duration = start, length, duration

    def frame(self, n: int) -> bytes:
        t = n / FPS
        image = self.background.copy()
        angle = -(t * RPM / 60 * 360) % 360
        disc = self.disc.rotate(angle, resample=Image.BICUBIC)
        corner = (SIZE - DISC) // 2
        image.paste(disc, (corner, corner), disc)
        image.paste(self.sheen, (corner, corner), self.sheen)
        draw = ImageDraw.Draw(image, "RGBA")
        ring = (corner - 22, corner - 22, SIZE - corner + 22, SIZE - corner + 22)
        draw.arc(ring, 0, 360, fill=(255, 255, 255, 50), width=8)
        if self.duration:
            progress = min((self.start + t) / self.duration, 1.0)
            draw.arc(ring, -90, -90 + 360 * progress, fill=(*self.accent, 255), width=8)
            # a dot at the head of the ring
            a = math.radians(-90 + 360 * progress)
            cx, cy, r = SIZE / 2, SIZE / 2, (ring[2] - ring[0]) / 2
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(255, 255, 255, 255))
        return image.tobytes()

    def count(self) -> int:
        return int(self.length * FPS)


async def make_circle(ffmpeg: str, frames: Frames, audio: Path, out: Path) -> None:
    proc = await asyncio.create_subprocess_exec(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIZE}x{SIZE}", "-r", str(FPS), "-i", "pipe:0",
        "-ss", str(frames.start), "-t", str(frames.length), "-i", str(audio),
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        batch = 15
        for first in range(0, frames.count(), batch):
            # Pillow work off the event loop, a second of frames at a time (a frame is 1.2 MB raw).
            chunk = await asyncio.to_thread(
                lambda f=first: b"".join(frames.frame(n) for n in range(f, min(f + batch, frames.count())))
            )
            proc.stdin.write(chunk)
            await proc.stdin.drain()
        proc.stdin.close()
        _, err = await asyncio.wait_for(proc.communicate(), timeout=180)
    except Exception:
        proc.kill()
        raise
    if proc.returncode != 0:
        raise DownloadError(f"Не получилось собрать кружок ({err.decode(errors='ignore')[-120:].strip()})")


async def send_circle(bot: Bot, cfg: Config, music: Music, sharing: Sharing, user_id: int, track: Track,
                      position: float | None, progress: Progress) -> None:
    """Renders the spinning-record video note from `position` (or the chorus-ish 0:30) and sends it."""
    duration = track.duration or 0
    start = position if position is not None else min(30.0, max(0.0, duration / 4))
    if duration:
        start = max(0.0, min(start, duration - 5))
    length = min(SECONDS, duration - start) if duration else SECONDS
    async with music.downloader.download(track, 192, progress) as result:
        progress.stage = "convert"
        cover = await sharing.fetch(track.cover) or result.thumb
        frames = Frames(cover, start, max(length, 3), duration)
        out = result.path.parent / "circle.mp4"
        await make_circle(cfg.ffmpeg, frames, result.path, out)
        progress.stage = "upload"
        await bot.send_video_note(user_id, FSInputFile(out), length=SIZE, duration=int(frames.length), request_timeout=300)
    progress.stage = "done"
