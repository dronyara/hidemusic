from contextlib import suppress
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from ..db import Database
from ..delivery import safe_edit
from ..models import plural
from ..service import Music, Session
from ..ui import HELP_TEXT, TRACKS, back_kb, menu_kb, session_kb, session_text, settings_kb, settings_text, welcome_text

router = Router()


async def show_library(message: Message, user_id: int, kind: str, *, db: Database, music: Music, edit: bool) -> None:
    if kind == "history":
        session = Session("history", "🕘 История загрузок", None, await db.get_history(user_id))
    else:
        session = Session("favorites", "❤️ Избранное", None, await db.get_favorites(user_id))
    text, kb = session_text(session), session_kb(session, music.enabled_sources())
    if edit:
        await safe_edit(message, text, kb)
    else:
        message = await message.answer(text, reply_markup=kb)
    music.remember(message, session)


@router.message(CommandStart(deep_link=True, magic=F.args.startswith("pl_")))
async def cmd_start_playlist(message: Message, command: CommandObject, db: Database, webapp_url: str | None) -> None:
    """A shared playlist link: t.me/<bot>?start=pl_<code>."""
    code = command.args.removeprefix("pl_")
    playlist = await db.get_playlist(share_code=code)
    if not playlist:
        await message.answer("😔 Этот плейлист удалён или ссылка неверная")
        return
    count = len(playlist["tracks"])
    text = f"💿 <b>{escape(playlist['title'])}</b>\n{count} {plural(count, TRACKS)}"
    if not webapp_url:
        await message.answer(text + "\n\nПриложение сейчас выключено, попробуй позже")
        return
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🎧 Открыть плейлист", web_app=WebAppInfo(url=f"{webapp_url}/?pl={code}"))
    ]]))


@router.message(CommandStart())
async def cmd_start(message: Message, db: Database, music: Music, webapp_url: str | None) -> None:
    user = await db.get_user(message.from_user.id)
    await message.answer(welcome_text(message.from_user.first_name, user, music.enabled_sources()), reply_markup=menu_kb(webapp_url))


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=back_kb())


@router.message(Command("history"))
async def cmd_history(message: Message, db: Database, music: Music) -> None:
    await show_library(message, message.from_user.id, "history", db=db, music=music, edit=False)


@router.message(Command("favorites"))
async def cmd_favorites(message: Message, db: Database, music: Music) -> None:
    await show_library(message, message.from_user.id, "favorites", db=db, music=music, edit=False)


@router.message(Command("settings"))
async def cmd_settings(message: Message, db: Database, music: Music) -> None:
    user = await db.get_user(message.from_user.id)
    await message.answer(settings_text(user), reply_markup=settings_kb(user, music.enabled_sources()))


@router.callback_query(F.data.startswith("menu:"))
async def on_menu(call: CallbackQuery, db: Database, music: Music, webapp_url: str | None) -> None:
    section = call.data.split(":", 1)[1]
    user = await db.get_user(call.from_user.id)
    if section == "home":
        music.forget(call.message)
        await safe_edit(call.message, welcome_text(call.from_user.first_name, user, music.enabled_sources()), menu_kb(webapp_url))
    elif section in ("history", "favorites"):
        await show_library(call.message, call.from_user.id, section, db=db, music=music, edit=True)
    elif section == "settings":
        await safe_edit(call.message, settings_text(user), settings_kb(user, music.enabled_sources()))
    elif section == "help":
        await safe_edit(call.message, HELP_TEXT, back_kb())
    await call.answer()


@router.callback_query(F.data == "noop")
async def on_noop(call: CallbackQuery) -> None:
    await call.answer()


@router.callback_query(F.data == "close")
async def on_close(call: CallbackQuery, music: Music) -> None:
    music.forget(call.message)
    with suppress(TelegramBadRequest):
        await call.message.delete()
    await call.answer()
