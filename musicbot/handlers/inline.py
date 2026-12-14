"""Inline mode: @bot <query> searches music; an empty query shows the «сейчас слушает» card
and the statistics cards.

Needs inline mode and inline feedback turned on in @BotFather (/setinline, /setinlinefeedback):
tracks that aren't uploaded yet are sent as a placeholder and swapped for the audio once chosen.
"""

import asyncio
import logging
import secrets
from collections import OrderedDict
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import (
    CallbackQuery, ChosenInlineResult, InlineKeyboardButton, InlineKeyboardMarkup, InlineQuery,
    InlineQueryResultArticle, InlineQueryResultCachedAudio, InlineQueryResultCachedPhoto,
    InlineQueryResultsButton, InputMediaAudio, InputRichMessageContent, InputTextMessageContent,
    Message, WebAppInfo,
)

from .. import mediatoken
from ..config import Config
from ..db import Database
from ..models import Track, fmt_duration, source_label
from ..service import Music
from ..sharing import NowPlaying, Sharing, rich_post, safe_upload
from ..statcards import KINDS as STAT_KINDS, NoData
from ..ui import audio_caption

log = logging.getLogger(__name__)
router = Router()

CARD_PREFIX = "card:"  # result ids of «сейчас слушает» posts: card:<track key>
LOAD_TRACK_PREFIX = "il:"  # placeholder button callback_data: il:<track key>
LOAD_CARD_PREFIX = "ilc:"  # card placeholder button callback_data: ilc:<track key>
ATTACH_OFF, ATTACH_AUTO, ATTACH_BUTTON = 0, 1, 2
_RECENT_LIMIT = 500
_CARD_TOKEN_LIMIT = 1000
# Remembers (user_id, quality) for recently offered inline track placeholders.
_recent_inline: OrderedDict[str, tuple[int, int]] = OrderedDict()
# Per-card opaque tokens so two users sharing the same track never overwrite each other's card.
# token -> (owner_user_id, track_key, photo_id, quality)
_card_tokens: OrderedDict[str, tuple[int, str, str, int]] = OrderedDict()


def _remember_inline(track_key: str, user_id: int, quality: int) -> None:
    _recent_inline[track_key] = (user_id, quality)
    _recent_inline.move_to_end(track_key)
    while len(_recent_inline) > _RECENT_LIMIT:
        _recent_inline.popitem(last=False)


def _issue_card_token(owner_id: int, track_key: str, photo_id: str, quality: int) -> str:
    token = secrets.token_urlsafe(6)
    _card_tokens[token] = (owner_id, track_key, photo_id, quality)
    while len(_card_tokens) > _CARD_TOKEN_LIMIT:
        _card_tokens.popitem(last=False)
    return token


def _loading_kb(callback_data: str, *, channel: bool = False, text: str | None = None) -> InlineKeyboardMarkup:
    data = callback_data if len(callback_data.encode()) <= 64 else "noop"
    label = text or ("⏳ Загружаю… (нажми, если завис)" if channel else "⏳ Загружаю трек…")
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=data)]])


def _card_kb(track: Track, *, load_button: bool, link_button: bool,
             link_source: str | None = None, card_token: str | None = None) -> InlineKeyboardMarkup | None:
    rows: list[list[InlineKeyboardButton]] = []
    if load_button:
        cb = f"{LOAD_CARD_PREFIX}{card_token or track.key}"
        rows.append([InlineKeyboardButton(text="⬇️ Подгрузить трек", callback_data=cb if len(cb.encode()) <= 64 else "noop")])
    if link_button and (link := track.link_for(link_source)):
        rows.append([InlineKeyboardButton(text=link[0], url=link[1])])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def _placeholder_data(message: Message) -> tuple[bool, str] | None:
    if not message.reply_markup:
        return None
    for row in message.reply_markup.inline_keyboard:
        for btn in row:
            data = btn.callback_data or ""
            if data.startswith(LOAD_TRACK_PREFIX):
                return False, data.removeprefix(LOAD_TRACK_PREFIX)
            if data.startswith(LOAD_CARD_PREFIX):
                return True, data.removeprefix(LOAD_CARD_PREFIX)
    return None


def _app_button(webapp_url: str | None) -> InlineQueryResultsButton | None:
    if not webapp_url:
        return None
    return InlineQueryResultsButton(text="🎧 Открыть приложение", web_app=WebAppInfo(url=webapp_url))


def _placeholder(track: Track, result_id: str, *, channel: bool = False) -> InlineQueryResultArticle:
    return InlineQueryResultArticle(
        id=result_id,
        title=track.title,
        description=" · ".join(filter(None, [
            track.artist, fmt_duration(track.duration) if track.duration else "", source_label(track.source),
        ])),
        thumbnail_url=track.cover,
        input_message_content=InputTextMessageContent(
            message_text=f"🎧 <b>{escape(track.full_title)}</b>\n⏳ Загружаю…"
        ),
        reply_markup=_loading_kb(f"{LOAD_TRACK_PREFIX}{track.key}", channel=channel),
    )


async def _track_results(tracks: list[Track], quality: int, db: Database, caption, *,
                         user_id: int, channel: bool = False) -> list:
    results = []
    for track in tracks:
        if file_id := await db.get_file(track.key, quality):
            results.append(InlineQueryResultCachedAudio(id=track.key, audio_file_id=file_id, caption=caption(track)))
        else:
            _remember_inline(track.key, user_id, quality)
            results.append(_placeholder(track, track.key, channel=channel))
    return results


async def _card_result(query: InlineQuery, now: NowPlaying, db_user: dict,
                       sharing: Sharing) -> InlineQueryResultArticle | InlineQueryResultCachedPhoto:
    track, playing = now.track, now.playing
    caption = "сейчас слушает" if playing else "недавно слушал(а)"
    photo_id = await sharing.card_file(query.from_user, track, db_user["card_theme"], caption, now.position)
    sharing.card_posts[(query.from_user.id, track.key)] = photo_id
    attach = int(db_user["card_attach"])
    link_btn = bool(db_user.get("card_link"))
    link_src = db_user.get("card_link_source")
    if attach == ATTACH_OFF:
        # Send as a plain photo so Telegram doesn't stretch it in a rich-message bubble.
        return InlineQueryResultCachedPhoto(
            id=f"{CARD_PREFIX}{track.key}",
            photo_file_id=photo_id,
            title=f"🎧 {'Сейчас слушаю' if playing else 'Недавно слушал(а)'}: {track.title}",
            description=track.artist,
            reply_markup=_card_kb(track, load_button=False, link_button=link_btn, link_source=link_src),
        )
    audio_id = None
    if attach == ATTACH_AUTO:
        audio_id = await sharing.db.get_file(track.key, db_user["quality"])
        if not audio_id:
            # Start uploading in the background without blocking the inline menu; the card leaves
            # immediately with a button and attaches the audio automatically or on button press.
            sharing.audio_file(track, db_user["quality"], query.from_user.id)
    needs_button = (attach == ATTACH_AUTO and not audio_id) or attach == ATTACH_BUTTON
    card_token = None
    if needs_button:
        _remember_inline(track.key, query.from_user.id, db_user["quality"])
        card_token = _issue_card_token(query.from_user.id, track.key, photo_id, db_user["quality"])
    suffix = (
        " · с кнопкой загрузки трека" if attach == ATTACH_BUTTON
        else " · трек подгрузится после отправки" if needs_button
        else ""
    )
    return InlineQueryResultArticle(
        id=f"{CARD_PREFIX}{track.key}",
        title=f"🎧 {'Сейчас слушаю' if playing else 'Недавно слушал(а)'}: {track.title}",
        description=track.artist + suffix,
        thumbnail_url=track.cover,
        input_message_content=InputRichMessageContent(rich_message=rich_post(photo_id, audio_id)),
        reply_markup=_card_kb(track, load_button=needs_button, link_button=link_btn,
                              link_source=link_src, card_token=card_token),
    )


STAT_PREFIX = "stat:"  # result ids of statistics cards: stat:<kind>:<range>
STAT_CARDS = [("month", "month"), ("artists", "month"), ("tracks", "month"), ("recent", "month")]
STAT_WAIT = 6  # the rest keep rendering in the background and show up on the next open


STAT_DESCRIPTIONS = {
    "month": "Минуты, прослушивания, топ артистов и треков за 30 дней",
    "artists": "5 артистов, которых ты слушал больше всего за месяц",
    "tracks": "5 треков, которые ты слушал больше всего за месяц",
    "recent": "5 последних треков",
}


def _start_stat_cards(db_user: dict, name: str, sharing: Sharing, cfg: Config,
                      webapp_url: str | None) -> list[asyncio.Task]:
    if not (db_user.get("statsfm") or db_user.get("listenbrainz")):
        return []
    token = mediatoken.make(cfg.bot_token, db_user["id"])

    async def one(kind: str, range_: str) -> InlineQueryResultArticle | None:
        try:
            photo_id, _ = await sharing.stats.photo(db_user, name, kind, range_)
        except NoData:
            return None
        except Exception:
            log.warning("Stats card %s failed for %s", kind, db_user["id"], exc_info=True)
            return None
        # An article, not a photo result: clients show photo results in the list without any title.
        thumbnail = f"{webapp_url}/media/stat.jpg?t={token}&kind={kind}&range={range_}" if webapp_url else None
        return InlineQueryResultArticle(
            id=f"{STAT_PREFIX}{kind}:{range_}", title=STAT_KINDS[kind], description=STAT_DESCRIPTIONS[kind],
            thumbnail_url=thumbnail, input_message_content=InputRichMessageContent(rich_message=rich_post(photo_id)),
        )

    return [asyncio.create_task(one(kind, range_)) for kind, range_ in STAT_CARDS]


async def _stat_results(tasks: list[asyncio.Task]) -> list:
    if not tasks:
        return []
    await asyncio.wait(tasks, timeout=STAT_WAIT)
    return [t.result() for t in tasks if t.done() and t.result()]


@router.inline_query()
async def on_inline(query: InlineQuery, bot: Bot, cfg: Config, db: Database, music: Music, sharing: Sharing,
                    webapp_url: str | None) -> None:
    text = query.query.strip()
    db_user = await db.get_user(query.from_user.id)
    quality = db_user["quality"]
    me = await bot.me()

    def caption(track: Track) -> str:
        return audio_caption(track, quality, me.username)

    results = []
    try:
        if text.startswith(CARD_PREFIX):
            # A card for a specific track, shared from the Mini App.
            if track := await music.track(text.removeprefix(CARD_PREFIX)):
                results.append(await _card_result(query, NowPlaying(track, True, None), db_user, sharing))
        elif not text:
            stats = _start_stat_cards(db_user, query.from_user.first_name or "Я", sharing, cfg, webapp_url)
            if now := await sharing.listening(db_user):
                if int(db_user["card_attach"]) == ATTACH_AUTO:
                    sharing.audio_file(now.track, quality, query.from_user.id)  # start uploading in the background
                results.append(await _card_result(query, now, db_user, sharing))
            results += await _stat_results(stats)
            history = await db.get_history(query.from_user.id, 20)
            results += await _track_results(history, quality, db, caption,
                                            user_id=query.from_user.id, channel=query.chat_type == "channel")
        else:
            # All sources at once; the one picked in the settings goes first.
            tracks = await music.search_all(music.pick_source(db_user["source"]), text[:200])
            results = await _track_results(tracks[:40], quality, db, caption,
                                           user_id=query.from_user.id, channel=query.chat_type == "channel")
    except Exception:
        log.exception("Inline query %r failed", text)

    log.info("Inline %r from %s: %d results", text[:50], query.from_user.id, len(results))
    await query.answer(results, cache_time=5, is_personal=True, button=_app_button(webapp_url))


async def _swap_placeholder(
    bot: Bot,
    db: Database,
    sharing: Sharing,
    track: Track,
    user_id: int,
    quality: int,
    *,
    is_card: bool,
    user=None,
    card_id: str | None = None,
    inline_message_id: str | None = None,
    chat_id: int | None = None,
    message_id: int | None = None,
) -> bool:
    """Uploads `track` if needed and replaces the inline placeholder message with the real media."""
    target = (
        {"inline_message_id": inline_message_id}
        if inline_message_id
        else {"chat_id": chat_id, "message_id": message_id}
    )
    audio_id = await safe_upload(sharing.audio_file(track, quality, user_id))
    log.info("Audio for %s: %s", track.key, "ready" if audio_id else "failed")
    keep_kb = None
    if is_card and user_id:
        owner = await db.get_user(user_id)
        keep_kb = _card_kb(
            track, load_button=False, link_button=bool(owner.get("card_link")),
            link_source=owner.get("card_link_source"),
        )
    try:
        if not audio_id:
            if is_card:
                await bot.edit_message_reply_markup(**target, reply_markup=keep_kb)
            else:
                await bot.edit_message_text(
                    **target,
                    text=f"🎧 <b>{escape(track.full_title)}</b>\n❌ Не получилось загрузить трек",
                )
            return False
        if is_card:
            photo_id = card_id or sharing.card_posts.get((user_id, track.key))
            if not photo_id and user and getattr(user, "id", None) == user_id:
                db_user = await db.get_user(user_id)
                photo_id = await sharing.card_file(user, track, db_user["card_theme"], "сейчас слушает")
            if not photo_id:
                return False
            await bot.edit_message_text(**target, rich_message=rich_post(photo_id, audio_id), reply_markup=keep_kb)
        else:
            me = await bot.me()
            await bot.edit_message_media(
                **target,
                media=InputMediaAudio(media=audio_id, caption=audio_caption(track, quality, me.username)),
            )
        log.info("Swapped the placeholder for %s", track.key)
        return True
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return True
        log.warning("Could not swap the inline placeholder for %s: %s", track.key, e)
        return False
    except TelegramForbiddenError as e:
        log.warning("No permission to swap inline placeholder for %s: %s", track.key, e)
        return False


@router.chosen_inline_result(F.inline_message_id)
async def on_chosen(result: ChosenInlineResult, bot: Bot, db: Database, music: Music, sharing: Sharing) -> None:
    """Replaces the placeholder with the real audio once it's uploaded."""
    if result.result_id.startswith(STAT_PREFIX):
        return  # a finished picture, nothing to swap
    db_user = await db.get_user(result.from_user.id)
    quality = db_user["quality"]
    is_card = result.result_id.startswith(CARD_PREFIX)
    track = await music.track(result.result_id.removeprefix(CARD_PREFIX))
    log.info("Chosen %s by %s", result.result_id, result.from_user.id)
    if is_card and track and int(db_user["card_attach"]) == ATTACH_AUTO:
        await db.add_card_track(result.from_user.id, track.key)
    if is_card and int(db_user["card_attach"]) != ATTACH_AUTO:
        return  # button-only or off: wait for an explicit button tap
    if not track or (await db.get_file(track.key, quality) and not is_card):
        return  # an already uploaded track was sent as is

    await _swap_placeholder(
        bot, db, sharing, track, result.from_user.id, quality,
        is_card=is_card, user=result.from_user, inline_message_id=result.inline_message_id,
    )


@router.chosen_inline_result()
async def on_chosen_unknown(result: ChosenInlineResult, db: Database, music: Music, sharing: Sharing) -> None:
    """Telegram omits inline_message_id (e.g. posting in a channel on behalf of the channel):
    still upload & cache the track immediately so channel_post, the refresh button, or a retry gets it."""
    if result.result_id.startswith(STAT_PREFIX):
        return
    db_user = await db.get_user(result.from_user.id)
    quality = db_user["quality"]
    is_card = result.result_id.startswith(CARD_PREFIX)
    track_key = result.result_id.removeprefix(CARD_PREFIX)
    _remember_inline(track_key, result.from_user.id, quality)
    if is_card and int(db_user["card_attach"]) == ATTACH_AUTO:
        await db.add_card_track(result.from_user.id, track_key)
    if is_card and int(db_user["card_attach"]) != ATTACH_AUTO:
        return  # button-only or off: do not pre-download until clicked
    track = await music.track(track_key)
    if track and not await db.get_file(track.key, quality):
        sharing.audio_file(track, quality, result.from_user.id)
    log.warning("Chosen %s by %s without inline_message_id (caching in background)",
                result.result_id, result.from_user.id)


@router.channel_post(F.via_bot, F.reply_markup)
async def on_channel_placeholder(post: Message, bot: Bot, db: Database, music: Music, sharing: Sharing) -> None:
    """Auto-swaps inline placeholders posted on behalf of a channel when the bot is an admin there."""
    me = await bot.me()
    if not post.via_bot or post.via_bot.id != me.id:
        return
    parsed = _placeholder_data(post)
    if not parsed:
        return
    is_card, payload = parsed
    card_id = None
    if is_card and (tok := _card_tokens.get(payload)):
        user_id, track_key, card_id, quality = tok
    else:
        track_key = payload
        if recent := _recent_inline.get(track_key):
            user_id, quality = recent
        elif post.from_user:
            user_id = post.from_user.id
            quality = (await db.get_user(user_id))["quality"]
        else:
            user_id = next(iter(sorted(sharing.cfg.admin_ids)), 0)
            if not user_id and not sharing.cfg.storage_chat_id:
                return
            quality = 320
    track = await music.track(track_key)
    if not track:
        return
    if is_card and user_id and int((await db.get_user(user_id))["card_attach"]) != ATTACH_AUTO:
        return  # button-only card: wait for an explicit tap
    await _swap_placeholder(
        bot, db, sharing, track, user_id, quality,
        is_card=is_card, user=post.from_user, card_id=card_id, chat_id=post.chat.id, message_id=post.message_id,
    )


@router.callback_query(F.data.startswith((LOAD_TRACK_PREFIX, LOAD_CARD_PREFIX)))
async def on_load_placeholder(call: CallbackQuery, bot: Bot, db: Database, music: Music, sharing: Sharing) -> None:
    """Manual fallback when Telegram omitted inline_message_id and the bot isn't an admin in the channel."""
    data = call.data or ""
    is_card = data.startswith(LOAD_CARD_PREFIX)
    payload = data.removeprefix(LOAD_CARD_PREFIX if is_card else LOAD_TRACK_PREFIX)
    card_id = None
    if is_card and (tok := _card_tokens.get(payload)):
        user_id, track_key, card_id, quality = tok
    else:
        track_key = payload
        user_id = call.from_user.id
        quality = (await db.get_user(user_id))["quality"]
        if is_card:
            card_id = sharing.card_posts.get((user_id, track_key))
            if not card_id:
                await call.answer("Карточка устарела после перезапуска бота — отправь её заново", show_alert=True)
                return
    track = await music.track(track_key)
    if not track:
        await call.answer("Трек устарел, отправь его ещё раз через @бот", show_alert=True)
        return
    already_cached = bool(await db.get_file(track.key, quality))
    if not already_cached:
        await call.answer("⏳ Загружаю трек…")

    ok = False
    if call.inline_message_id or call.message:
        ok = await _swap_placeholder(
            bot, db, sharing, track, user_id, quality,
            is_card=is_card, user=call.from_user, card_id=card_id,
            inline_message_id=call.inline_message_id,
            chat_id=call.message.chat.id if call.message else None,
            message_id=call.message.message_id if call.message else None,
        )
    else:
        await safe_upload(sharing.audio_file(track, quality, user_id))

    if ok and is_card:
        await db.add_card_track(user_id, track.key)

    if already_cached:
        if ok:
            await call.answer()
        elif await db.get_file(track.key, quality):
            await call.answer("✅ Трек уже в кэше — отправь его ещё раз через @бот, загрузится сразу", show_alert=True)
        else:
            await call.answer("❌ Не получилось загрузить трек", show_alert=True)
