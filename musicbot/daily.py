"""«Подборка дня»: every morning, at the hour the user picked, 5 new tracks in the spirit of their wave."""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Callable

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from .db import Database
from .models import Track
from .service import Music

log = logging.getLogger(__name__)

MSK = timezone(timedelta(hours=3))  # Telegram doesn't tell bots the user's time zone
SIZE = 5
TITLE = "☀️ Подборка дня"


async def send_mix(bot: Bot, db: Database, music: Music, user_id: int, webapp_url: str | None) -> bool:
    """Builds today's mix, saves it as a playlist and sends it. False if there's too little to go on."""
    heard = {t.key for t in await db.listens_since(user_id, int(time.time()) - 14 * 86400)}
    heard |= {t.key for t in await db.get_history(user_id, 200)}
    tracks = [t for t in await music.wave(user_id, exclude=heard) if t.key not in heard]
    # One song per artist: a mix, not an album.
    seen, picked = set(), []
    for track in tracks:
        artist = track.artist.split(",")[0].strip().lower()
        if artist not in seen:
            seen.add(artist)
            picked.append(track)
        if len(picked) == SIZE:
            break
    if len(picked) < 3:
        return False

    user = await db.get_user(user_id)
    if user.get("daily_source") == "sc":
        # The user's choice: the same songs from SoundCloud, where there's a full one; YouTube otherwise.
        found = await asyncio.gather(*(music.soundcloud.match(t) for t in picked), return_exceptions=True)
        swapped = [f for f in found if isinstance(f, Track)]
        picked = [f if isinstance(f, Track) else t for f, t in zip(found, picked)]
        await db.save_tracks(swapped)
        log.info("Daily mix for %s: %d of %d from SoundCloud", user_id, len(swapped), len(picked))
    playlist = await db.get_playlist(user["daily_playlist"]) if user.get("daily_playlist") else None
    if playlist and playlist["user_id"] == user_id:
        await db.clear_playlist(playlist["id"])
        await db.add_to_playlist(playlist["id"], [t.key for t in picked])
    else:
        playlist = await db.get_playlist(await db.create_playlist(user_id, TITLE, [t.key for t in picked]))
        await db.set_user(user_id, daily_playlist=playlist["id"])

    lines = ["☀️ <b>Доброе утро! Подборка на сегодня</b>", ""]
    lines += [f"{i}. {escape(t.full_title)}" for i, t in enumerate(picked, 1)]
    buttons = [[InlineKeyboardButton(text=f"⬇️ {t.title[:40]}", callback_data=f"dl:{t.key}")] for t in picked]
    if webapp_url:
        buttons.insert(0, [InlineKeyboardButton(
            text="🎧 Слушать всё", web_app=WebAppInfo(url=f"{webapp_url}/?pl={playlist['share_code']}"))])
    await bot.send_message(user_id, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    return True


async def run(bot: Bot, db: Database, music: Music, webapp_url: Callable[[], str | None]) -> None:
    """Checks every minute who is due for today's mix."""
    while True:
        await asyncio.sleep(60)
        now = datetime.now(MSK)
        today = now.date().isoformat()
        try:
            due = await db.daily_due(now.hour, today)
        except Exception:
            log.exception("Daily mix lookup failed")
            continue
        for user in due:
            # Marked first: a failure must not turn into a mix every minute.
            await db.set_user(user["id"], daily_sent=today)
            try:
                if not await send_mix(bot, db, music, user["id"], webapp_url()):
                    log.info("Daily mix skipped for %s: not enough history", user["id"])
            except Exception:
                log.exception("Daily mix failed for %s", user["id"])
            await asyncio.sleep(1)
