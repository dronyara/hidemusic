import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from ..db import Database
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
    await safe_edit(status, session_text(session), session_kb(session, music.enabled_sources()))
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
    await new_search(message, music, music.pick_source(user["source"]), text[:200])


@router.message(~F.text)
async def on_other(message: Message) -> None:
    await message.answer("✏️ Пришли название трека, ссылку на него или голосовое, кружок, видео с песней, и я её узнаю")


@router.callback_query(F.data.startswith("src:"))
async def on_source(call: CallbackQuery, music: Music) -> None:
    session = music.recall(call.message)
    if not session:
        await call.answer("Поиск устарел, отправь запрос ещё раз", show_alert=True)
        return
    code = call.data[4:]
    if code == session.source:
        await call.answer()
        return
    if not music.source(code):
        await call.answer(f"{source_label(code)} не подключён к боту", show_alert=True)
        return
    await call.answer()
    await safe_edit(call.message, searching_text(session.title, code))
    await run_search(call.message, music, code, session.title)


@router.callback_query(F.data.startswith("pg:"))
async def on_page(call: CallbackQuery, music: Music) -> None:
    session = music.recall(call.message)
    if not session:
        await call.answer("Список устарел, открой его заново", show_alert=True)
        return
    session.page = int(call.data[3:]) % session.pages
    await safe_edit(call.message, session_text(session), session_kb(session, music.enabled_sources()))
    await call.answer()
