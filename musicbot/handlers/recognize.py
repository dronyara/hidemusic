"""Shazam in the chat: a voice message, video note, video or audio file → the song and a download button."""

import logging
import shutil
import tempfile
from contextlib import suppress
from html import escape
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..db import Database
from ..recognize import Recognizer
from ..service import Music
from .search import new_search

log = logging.getLogger(__name__)
router = Router()

# The public Bot API lets bots download files up to 20 MB.
MAX_DOWNLOAD = 20 * 1024 * 1024

MEDIA = F.voice | F.video_note | F.audio | F.video | (F.document.mime_type.startswith("audio/")) | (
    F.document.mime_type.startswith("video/")
)


@router.message(MEDIA)
async def on_media(message: Message, bot: Bot, db: Database, music: Music, recognizer: Recognizer) -> None:
    media = message.voice or message.video_note or message.audio or message.video or message.document
    if (media.file_size or 0) > MAX_DOWNLOAD:
        await message.reply("📦 Файл больше 20 МБ, Telegram не даёт боту его скачать. Пришли кусок покороче")
        return

    status = await message.reply("🎧 Слушаю…")
    workdir = Path(tempfile.mkdtemp(prefix="tg-"))
    try:
        path = workdir / "media"
        await bot.download(media, destination=path)
        found = await recognizer.recognize_file(path, getattr(media, "duration", 0) or 0)
    except Exception:
        log.exception("Recognition failed")
        found = None
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    if not found:
        await status.edit_text(
            "😔 Не узнал эту песню.\nПопробуй записать 10–15 секунд погромче, без разговоров рядом"
        )
        return

    lines = [f"🎤 <b>{escape(found.title)}</b>", f"👤 {escape(found.artist)}"]
    if found.album:
        lines.append(f"💿 {escape(found.album)}" + (f" · {escape(found.year)}" if found.year else ""))
    buttons = []
    if found.track:
        buttons.append([InlineKeyboardButton(text="⬇️ Скачать", callback_data=f"dl:{found.track.key}")])
        buttons.append([InlineKeyboardButton(text="🔎 Другие версии", callback_data=f"rc:{found.track.key}")])
    else:
        lines.append("\nНа YouTube этот трек не нашёлся 😔")
    markup = InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None

    with suppress(TelegramBadRequest):
        await status.delete()
    if found.cover:
        try:
            await message.reply_photo(found.cover, caption="\n".join(lines), reply_markup=markup)
            return
        except TelegramBadRequest:
            pass
    await message.reply("\n".join(lines), reply_markup=markup)


@router.callback_query(F.data.startswith("rc:"))
async def on_other_versions(call: CallbackQuery, db: Database, music: Music) -> None:
    track = await music.track(call.data[3:])
    if not track:
        await call.answer("Не помню этот трек, пришли запись ещё раз", show_alert=True)
        return
    await call.answer()
    user = await db.get_user(call.from_user.id)
    await new_search(call.message, music, music.pick_source(user["source"]), f"{track.artist.split(',')[0]} {track.title}")
