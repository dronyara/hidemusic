from datetime import datetime, timezone, timedelta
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


@router.message(CommandStart(deep_link=True, magic=F.args == "open_app"), F.chat.type == "private")
async def cmd_start_app(message: Message, webapp_url: str | None) -> None:
    if not webapp_url:
        await message.answer("Приложение временно недоступно")
        return
    button = InlineKeyboardButton(text="🎧 Открыть HideMusic", web_app=WebAppInfo(url=webapp_url))
    await message.answer("Музыка, друзья и карточки", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))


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
    if not call.message:
        return await call.answer("Открой меню через /start", show_alert=True)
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


@router.callback_query(F.data.startswith("close:"))
@router.callback_query(F.data == "close")
async def on_close(call: CallbackQuery, music: Music) -> None:
    message, _ = music.resolve_list(call)
    if not message:
        return await call.answer("Список уже недоступен")
    await call.answer()
    music.forget(message)
    with suppress(TelegramBadRequest):
        await message.delete()


def scb_button(text, action):
    return InlineKeyboardButton(text=text, callback_data="scb:"+action)


def scb_time(ts):
    return datetime.fromtimestamp(ts, timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M:%S")


async def scb_page(message, uid, db, page, edit=True):
    items, more = await db.scrobbles(uid, page, 6)
    if not items and page:
        page -= 1
        items, more = await db.scrobbles(uid, page, 6)
    text = "<b>Мои скробблы</b>"
    buttons = []
    if items:
        text += "\nВремя по Москве. Выбери запись для удаления."
        for item in items:
            title = " ".join(f"{item['artist']} — {item['title']}".split())
            buttons.append([scb_button(f"{scb_time(item['ts'])[0:5]} {scb_time(item['ts'])[11:16]} · {title[:45]}",
                                       f"ask:{page}:{item['id']}")])
    else:
        text += "\nЗдесь появятся треки, которые скробблер отправит в HideMusic."
    nav = []
    if page:
        nav.append(scb_button("‹ Назад", f"p:{page-1}"))
    if more:
        nav.append(scb_button("Дальше ›", f"p:{page+1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(text="В меню", callback_data="menu:home")])
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    if edit:
        await safe_edit(message, text, kb)
    else:
        await message.answer(text, reply_markup=kb)


@router.message(Command("scrobbles"), F.chat.type == "private")
async def cmd_scrobbles(message: Message, db: Database):
    await scb_page(message, message.from_user.id, db, 0, False)


@router.callback_query(F.data.startswith("scb:"))
async def scb_action(call: CallbackQuery, db: Database):
    uid = call.from_user.id
    if not call.message or call.message.chat.id != uid:
        return await call.answer("Открой /scrobbles в личке с ботом", show_alert=True)
    _, action, number, *tail = call.data.split(":")
    if not number.isdigit() or len(number)>7:
        return await call.answer("Обнови список")
    page = int(number)
    if action=="ask" and tail:
        items,_ = await db.scrobbles(uid,page,6)
        row = next((r for r in items if r["id"]==tail[0]),None)
        if row:
            await call.answer()
            name = escape(f"{row['artist']} — {row['title']}")
            return await safe_edit(call.message,
                f"<b>Удалить это прослушивание?</b>\n{name}\n{scb_time(row['ts'])} МСК\n\nТолько из статистики и истории HideMusic.",
                InlineKeyboardMarkup(inline_keyboard=[[scb_button("Отмена",f"p:{page}"),
                    scb_button("Удалить",f"del:{page}:{row['id']}")]]))
        await call.answer("Список изменился")
    elif action=="del" and tail:
        try:
            removed = await db.delete_scrobbles(uid,[tail[0]])
        except ValueError:
            return await call.answer("Обнови список")
        await call.answer("Скроббл удалён" if removed else "Запись уже удалена")
    else:
        await call.answer()
    await scb_page(call.message, uid, db, page)
