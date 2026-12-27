"""Sending a track to a chat: from the file cache, or download -> convert -> upload."""

import asyncio
import logging
from contextlib import suppress

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter, TelegramServerError,
)
from aiogram.types import BufferedInputFile, FSInputFile, InlineKeyboardMarkup, Message

from .db import Database
from .catalog_links import alternatives
from .downloader import DownloadError, Progress
from .models import Track
from .service import Music
from .ui import audio_caption, audio_kb, error_text, progress_text

log = logging.getLogger(__name__)


async def safe_edit(message: Message, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    """Edits a message, ignoring "not modified" and waiting out flood limits."""
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramRetryAfter as e:
        await asyncio.sleep(e.retry_after)
    except TelegramBadRequest:
        pass


async def _animate(message: Message, track: Track, progress: Progress) -> None:
    last = message.html_text
    while True:
        await asyncio.sleep(1.2)
        text = progress_text(track, progress)
        if text != last:
            last = text
            await safe_edit(message, text)


async def deliver(
    bot: Bot,
    chat_id: int,
    user_id: int,
    track: Track,
    *,
    music: Music,
    db: Database,
    quality: int,
    show_progress: bool = True,
    progress: Progress | None = None,
) -> bool:
    """Sends the track; `progress` lets a caller (the Mini App) watch the stages."""
    progress = progress or Progress()
    me = await bot.me()
    favorite = await db.is_favorite(user_id, track.key)
    extra = {"caption": audio_caption(track, quality, me.username), "reply_markup": audio_kb(track.key, favorite)}

    if file_id := await db.get_file(track.key, quality):
        try:
            await bot.send_audio(chat_id, file_id, **extra)
            await db.add_history(user_id, track.key)
            await db.add_listen(user_id, track.key)
            progress.stage = "done"
            return True
        except TelegramBadRequest as e:
            log.warning("Cached file_id for %s is no longer valid: %s", track.key, e.message)

    status = await bot.send_message(chat_id, progress_text(track, progress)) if show_progress else None
    animator = asyncio.create_task(_animate(status, track, progress)) if status else None
    error = None
    try:
        async with music.downloader.download(track, quality, progress) as result:
            progress.stage = "upload"
            for attempt in range(3):
                try:
                    sent = await bot.send_audio(
                        chat_id,
                        FSInputFile(result.path, filename=result.filename),
                        title=track.title,
                        performer=track.artist or None,
                        duration=track.duration or None,
                        thumbnail=BufferedInputFile(result.thumb, "cover.jpg") if result.thumb else None,
                        request_timeout=600,
                        **extra,
                    )
                    break
                except (TelegramServerError, TelegramNetworkError) as e:
                    # Telegram's "Internal Server Error" on uploads passes on a retry.
                    if attempt == 2:
                        raise
                    log.warning("Upload of %s failed (try %d): %s", track.key, attempt + 1, e)
                    await asyncio.sleep(2 * (attempt + 1))
    except DownloadError as e:
        error = str(e)
        log.warning("Download of %s for %s failed at %s: %s", track.key, user_id, progress.stage, error)
    except Exception:
        log.exception("Failed to deliver %s", track.key)
        error = "Не получилось скачать трек. Попробуй ещё раз или выбери другой источник"
    finally:
        if animator:
            animator.cancel()

    if error:
        progress.error = error
        if status:
            if track.source == "sc":
                links = await alternatives(music, track.full_title, track)
                await safe_edit(status, error_text(track, "Запись SoundCloud недоступна. Другие каталоги ↓"), links)
            else:
                await safe_edit(status, error_text(track, error))
        return False

    await db.set_file(track.key, quality, sent.audio.file_id)
    await db.add_history(user_id, track.key)
    await db.add_listen(user_id, track.key)
    await db.count_download(user_id)
    progress.stage = "done"
    if status:
        with suppress(TelegramBadRequest):
            await status.delete()
    return True
