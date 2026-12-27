from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from ..db import Database
from ..delivery import deliver, safe_edit
from ..models import plural
from ..service import Music
from ..ui import BATCH_LIMIT, TRACKS, audio_kb, batch_text
from .search import new_search

router = Router()


@router.callback_query(F.data.startswith("pick:"))
@router.callback_query(F.data.startswith("dl:"))
async def on_pick(call: CallbackQuery, bot: Bot, db: Database, music: Music) -> None:
    if call.data.startswith("pick:"):
        _, session = music.resolve_list(call)
        number = call.data.split(":")[1]
        if not session or not number.isascii() or not number.isdecimal() or not 1 <= int(number) <= len(session.tracks):
            return await call.answer("Список устарел, повтори поиск", show_alert=True)
        track = session.tracks[int(number)-1]
    else:
        key = call.data[3:]
        session = music.recall(call.message)
        track = (session.find(key) if session else None) or await music.track(key)
    if not track:
        await call.answer("Этот трек больше недоступен 😔", show_alert=True)
        return
    user_id = call.from_user.id
    if (busy := music.busy[user_id]) >= music.cfg.max_per_user:
        await call.answer(f"⏳ Уже качаю {busy} {plural(busy, TRACKS)}, подожди немного", show_alert=True)
        return
    await call.answer("🎧 Секунду…")
    user = await db.get_user(user_id)
    async with music.busy_slot(user_id):
        await deliver(bot, call.message.chat.id if call.message else user_id, user_id, track, music=music, db=db, quality=user["quality"])


@router.callback_query(F.data.startswith("all:"))
@router.callback_query(F.data == "all")
async def on_download_all(call: CallbackQuery, bot: Bot, db: Database, music: Music) -> None:
    message, session = music.resolve_list(call)
    if not session or session.kind != "collection":
        await call.answer("Список устарел, открой ссылку заново", show_alert=True)
        return
    user_id = call.from_user.id
    if music.busy[user_id]:
        await call.answer("⏳ Дождись, пока закончатся текущие загрузки", show_alert=True)
        return
    await call.answer("📥 Поехали!")

    tracks = session.tracks[:BATCH_LIMIT]
    title = session.title.removeprefix("💿 ")
    user = await db.get_user(user_id)
    status = await message.answer(batch_text(title, 0, len(tracks), 0))
    ok = 0
    # Takes every slot of the user, so single downloads wait for the batch.
    async with music.busy_slot(user_id, weight=music.cfg.max_per_user):
        for done, track in enumerate(tracks, 1):
            ok += await deliver(
                bot, message.chat.id, user_id, track,
                music=music, db=db, quality=user["quality"], show_progress=False,
            )
            await safe_edit(status, batch_text(title, done, len(tracks), ok))


@router.callback_query(F.data.startswith("fav:"))
async def on_favorite(call: CallbackQuery, db: Database) -> None:
    key = call.data[4:]
    added = await db.toggle_favorite(call.from_user.id, key)
    with suppress(TelegramBadRequest):
        if call.message:
            await call.message.edit_reply_markup(reply_markup=audio_kb(key, added))
        elif call.inline_message_id:
            await call.bot.edit_message_reply_markup(inline_message_id=call.inline_message_id,
                                                     reply_markup=audio_kb(key, added))
    await call.answer("❤️ Добавлено в избранное" if added else "💔 Убрано из избранного")


@router.callback_query(F.data.startswith("art:"))
async def on_artist(call: CallbackQuery, db: Database, music: Music) -> None:
    track = await music.track(call.data[4:])
    if not track or not track.artist:
        await call.answer("Не знаю, кто исполнитель 🤷", show_alert=True)
        return
    await call.answer()
    user = await db.get_user(call.from_user.id)
    source = track.source if music.source(track.source) else music.pick_source(user["source"])
    query = track.artist.split(",")[0].strip()
    if not call.message:
        from .search import run_search, searching_text
        status = await call.bot.send_message(call.from_user.id, searching_text(query, source))
        return await run_search(status, music, source, query)
    await new_search(call.message, music, source, query)
