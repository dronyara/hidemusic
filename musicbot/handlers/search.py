import logging
import re
from dataclasses import replace
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from html import escape

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from ..db import Database
from ..catalog_links import alternatives
from ..delivery import deliver, safe_edit
from ..links import APPLE_ANY, apple_song
from ..models import source_label
from ..nowplaying import Listening
from ..service import Music, Session
from ..sharing import Sharing
from ..ui import searching_text, session_kb, session_text

log = logging.getLogger(__name__)
router = Router()

async def run_search(status: Message, music: Music, source: str, query: str) -> None:
    """Searches and renders the results into an existing `status` message."""
    try:
        session = Session("search", query, source, await music.search(source, query))
    except Exception:
        log.exception("Search in %s failed for %r", source, query)
        session = Session("search", query, source, [], failed=True)
    text, kb = session_text(session), session_kb(session, music.enabled_sources())
    if source == "sc" and not session.tracks:
        reason = "SoundCloud не отвечает" if session.failed else "В SoundCloud ничего не нашлось"
        text = f"🔎 <b>{escape(query)}</b>\n{reason}. Открой другой каталог ↓"
        links = await alternatives(music, query)
        kb.inline_keyboard[:0] = links.inline_keyboard
    await safe_edit(status, text, kb)
    music.remember(status, session)


async def new_search(message: Message, music: Music, source: str, query: str) -> None:
    status = await message.answer(searching_text(query, source))
    await run_search(status, music, source, query)


async def open_link(message: Message, kind: str, ident: str, *, bot: Bot, db: Database, music: Music) -> None:
    source = kind[:2]  # "yt_track" -> "yt"
    if not music.source(source):
        await message.answer(f"{source_label(source)} не подключён к боту, ссылку открыть не могу 😔")
        return

    status = await message.answer("🔗 Открываю ссылку…")
    try:
        title, tracks, _ = await music.open_link(kind, ident)
    except Exception:
        log.exception("Could not open link %s %s", kind, ident)
        await safe_edit(status, "❌ Не получилось открыть ссылку. Проверь, что она публичная")
        return

    if title is None:
        if not tracks:
            await safe_edit(status, "❌ Трек по ссылке не найден")
            return
        track = tracks[0]
        if track.source == "yt" and track.duration > music.cfg.max_duration:
            if track.duration > 14400:
                await safe_edit(status, "Для подкастов лимит — 4 часа.")
                return
            episode = replace(track, source="pod")
            await db.save_tracks([episode])
            button = InlineKeyboardButton(text="Скачать как подкаст", callback_data=f"dl:{episode.key}")
            await safe_edit(status, f"<b>{escape(track.title)}</b>\nКачество подберу под размер файла.",
                            InlineKeyboardMarkup(inline_keyboard=[[button]]))
            return
        await status.delete()
        user = await db.get_user(message.from_user.id)
        async with music.busy_slot(message.from_user.id):
            await deliver(bot, message.chat.id, message.from_user.id, tracks[0], music=music, db=db, quality=user["quality"])
        return

    session = Session("collection", f"💿 {title}", source, tracks)
    await safe_edit(status, session_text(session), session_kb(session, music.enabled_sources()))
    music.remember(status, session)


async def apple_link(message: Message, country: str, song_id: str, *, bot: Bot, db: Database, music: Music,
                     sharing: Sharing) -> None:
    """A song shared from Apple Music: it becomes «now playing» for the cards, and comes as a track."""
    status = await message.answer("🔗 Открываю песню из Apple Music…")
    song = await sharing.apple_song(country, song_id)
    if not song or not song["title"]:
        await safe_edit(status, "❌ Не нашёл эту песню в Apple Music")
        return
    await sharing.push_now(message.from_user.id, song)
    me = await bot.me()
    await safe_edit(status, f"🎧 Теперь ты слушаешь <b>{escape(song['artist'])} — {escape(song['title'])}</b>\n"
                            f"Напиши <code>@{me.username}</code> в любом чате: там карточка с этой песней")
    track = await sharing.matched(Listening(song["title"], song["artist"], song["album"], song["cover"], True,
                                            duration=song["duration"]))
    if not track:
        return
    user = await db.get_user(message.from_user.id)
    async with music.busy_slot(message.from_user.id):
        await deliver(bot, message.chat.id, message.from_user.id, track, music=music, db=db, quality=user["quality"])


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(message: Message, bot: Bot, db: Database, music: Music, sharing: Sharing) -> None:
    text = message.text.strip()
    if podcast := re.fullmatch(r"\(\s*(?:подкаст(?:ы)?|podcasts?)\s*\)\s*(.*)", text, re.I):
        phrase = podcast.group(1).strip()
        if not phrase:
            await message.answer("Напиши (подкаст) и название выпуска или ссылку YouTube.")
            return
        link = await music.parse(phrase)
        if link and link[0] == "yt_track":
            await open_link(message, *link, bot=bot, db=db, music=music)
            return
        status = await message.answer("Ищу подкасты в YouTube…")
        try:
            episodes = await music.youtube.episodes(phrase[:180])
        except Exception:
            await safe_edit(status, "YouTube не отвечает. Попробуй позже.")
            return
        if not episodes:
            await safe_edit(status, "Не нашёл выпусков до 4 часов. Попробуй прямую ссылку YouTube.")
            return
        await db.save_tracks(episodes)
        session = Session("search", phrase[:180], "pod", episodes)
        await safe_edit(status, session_text(session), session_kb(session, []))
        music.remember(status, session)
        return
    if song := apple_song(text):
        await apple_link(message, *song, bot=bot, db=db, music=music, sharing=sharing)
        return
    if APPLE_ANY.search(text):
        await message.answer("💿 Это ссылка на альбом или плейлист. Пришли ссылку на песню: в Apple Music нажми «⋯» у песни → «Поделиться»")
        return
    if link := await music.parse(text):
        await open_link(message, *link, bot=bot, db=db, music=music)
        return
    user = await db.get_user(message.from_user.id)
    try:
        code, query, _ = music.search_input(user["source"], text[:200])
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await new_search(message, music, code, query)


@router.message(~F.text)
async def on_other(message: Message) -> None:
    await message.answer("✏️ Пришли название трека, ссылку на него или голосовое, кружок, видео с песней, и я её узнаю")


@router.callback_query(F.data.startswith("src:"))
async def on_source(call: CallbackQuery, music: Music) -> None:
    message, session = music.resolve_list(call)
    if not session:
        await call.answer("Поиск устарел, отправь запрос ещё раз", show_alert=True)
        return
    code = call.data.split(":")[1]
    if code == session.source:
        await call.answer()
        return
    if not music.source(code):
        await call.answer(f"{source_label(code)} не подключён к боту", show_alert=True)
        return
    await call.answer()
    await safe_edit(message, searching_text(session.title, code))
    await run_search(message, music, code, session.title)


@router.callback_query(F.data.startswith("pg:"))
async def on_page(call: CallbackQuery, music: Music) -> None:
    message, session = music.resolve_list(call)
    if not session:
        await call.answer("Список устарел, открой его заново", show_alert=True)
        return
    target = call.data.split(":")[1]
    if not target.isascii() or not target.isdecimal():
        return await call.answer("Нет такой страницы")
    await call.answer()
    session.page = int(target) % session.pages
    await safe_edit(message, session_text(session), session_kb(session, music.enabled_sources()))
