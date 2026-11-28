"""Inline mode: @bot <query> searches music; an empty query shows the «сейчас слушает» card
and the statistics cards.

Needs inline mode and inline feedback turned on in @BotFather (/setinline, /setinlinefeedback):
tracks that aren't uploaded yet are sent as a placeholder and swapped for the audio once chosen.
"""

import asyncio
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    ChosenInlineResult, InlineKeyboardButton, InlineKeyboardMarkup, InlineQuery, InlineQueryResultArticle,
    InlineQueryResultCachedAudio, InlineQueryResultsButton, InputMediaAudio,
    InputRichMessageContent, InputTextMessageContent, WebAppInfo,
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

LOADING_KB = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⏳ Загружаю трек…", callback_data="noop")]])
CARD_PREFIX = "card:"  # result ids of «сейчас слушает» posts: card:<track key>
CARD_WAIT = 8  # seconds an inline answer waits for the card's track to finish uploading


def _app_button(webapp_url: str | None) -> InlineQueryResultsButton | None:
    if not webapp_url:
        return None
    return InlineQueryResultsButton(text="🎧 Открыть приложение", web_app=WebAppInfo(url=webapp_url))


def _placeholder(track: Track, result_id: str) -> InlineQueryResultArticle:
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
        reply_markup=LOADING_KB,
    )


async def _track_results(tracks: list[Track], quality: int, db: Database, caption) -> list:
    results = []
    for track in tracks:
        if file_id := await db.get_file(track.key, quality):
            results.append(InlineQueryResultCachedAudio(id=track.key, audio_file_id=file_id, caption=caption(track)))
        else:
            results.append(_placeholder(track, track.key))
    return results


async def _card_result(query: InlineQuery, now: NowPlaying, db_user: dict,
                       sharing: Sharing) -> InlineQueryResultArticle:
    track, playing = now.track, now.playing
    caption = "сейчас слушает" if playing else "недавно слушал(а)"
    photo_id = await sharing.card_file(query.from_user, track, db_user["card_theme"], caption, now.position)
    sharing.card_posts[(query.from_user.id, track.key)] = photo_id
    audio_id = None
    if db_user["card_attach"]:
        audio_id = await sharing.db.get_file(track.key, db_user["quality"])
        if not audio_id:
            # Swapping the audio in after sending needs an inline_message_id, and Telegram often
            # doesn't give one (some clients, channels): the card should leave with the track inside.
            task = sharing.audio_file(track, db_user["quality"], query.from_user.id)
            await asyncio.wait({task}, timeout=CARD_WAIT)
            audio_id = task.result() if task.done() and not task.exception() else None
    return InlineQueryResultArticle(
        id=f"{CARD_PREFIX}{track.key}",
        title=f"🎧 {'Сейчас слушаю' if playing else 'Недавно слушал(а)'}: {track.title}",
        description=track.artist + ("" if audio_id or not db_user["card_attach"]
                                    else " · трек ещё грузится, открой меню через пару секунд"),
        thumbnail_url=track.cover,
        input_message_content=InputRichMessageContent(rich_message=rich_post(photo_id, audio_id)),
        reply_markup=LOADING_KB if db_user["card_attach"] and not audio_id else None,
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
                if db_user["card_attach"]:
                    sharing.audio_file(now.track, quality, query.from_user.id)  # start uploading in the background
                results.append(await _card_result(query, now, db_user, sharing))
            results += await _stat_results(stats)
            history = await db.get_history(query.from_user.id, 20)
            results += await _track_results(history, quality, db, caption)
        else:
            # All sources at once; the one picked in the settings goes first.
            tracks = await music.search_all(music.pick_source(db_user["source"]), text[:200])
            results = await _track_results(tracks[:40], quality, db, caption)
    except Exception:
        log.exception("Inline query %r failed", text)

    # A card whose track is still uploading isn't offered at all: sent now, it would stay without
    # the track for anyone whose client gives no inline_message_id. The button above the results
    # says to reopen, and the answer isn't cached, so the next open has the card with the track.
    loading = bool(results) and isinstance(results[0], InlineQueryResultArticle) \
        and results[0].id.startswith(CARD_PREFIX) and results[0].reply_markup is not None
    if loading:
        results = results[1:]
    log.info("Inline %r from %s: %d results%s", text[:50], query.from_user.id, len(results),
             ", card held back: track uploading" if loading else "")
    button = InlineQueryResultsButton(text="⏳ Трек грузится, открой меню снова через 10 с",
                                      start_parameter="card") if loading else _app_button(webapp_url)
    await query.answer(results, cache_time=0 if loading else 5, is_personal=True, button=button)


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
    if is_card and track and db_user["card_attach"]:
        await db.add_card_track(result.from_user.id, track.key)
    if not track or (await db.get_file(track.key, quality) and not is_card):
        return  # an already uploaded track was sent as is

    audio_id = await safe_upload(sharing.audio_file(track, quality, result.from_user.id))
    log.info("Audio for %s: %s", track.key, "ready" if audio_id else "failed")
    try:
        if not audio_id:
            if is_card:
                await bot.edit_message_reply_markup(inline_message_id=result.inline_message_id, reply_markup=None)
            else:
                await bot.edit_message_text(
                    inline_message_id=result.inline_message_id,
                    text=f"🎧 <b>{escape(track.full_title)}</b>\n❌ Не получилось загрузить трек",
                )
            return
        if is_card:
            card_id = sharing.card_posts.get((result.from_user.id, track.key)) or await sharing.card_file(
                result.from_user, track, db_user["card_theme"], "сейчас слушает")
            await bot.edit_message_text(inline_message_id=result.inline_message_id,
                                        rich_message=rich_post(card_id, audio_id))
        else:
            me = await bot.me()
            await bot.edit_message_media(
                inline_message_id=result.inline_message_id,
                media=InputMediaAudio(media=audio_id, caption=audio_caption(track, quality, me.username)),
            )
        log.info("Swapped the placeholder for %s", track.key)
    except TelegramBadRequest:
        log.exception("Could not swap the inline placeholder for %s", track.key)


@router.chosen_inline_result()
async def on_chosen_unknown(result: ChosenInlineResult, db: Database) -> None:
    """Telegram gives no message id to edit: the placeholder can't be swapped.
    A card that already had its track inside still counts as sent with it."""
    if result.result_id.startswith(STAT_PREFIX):
        return
    if result.result_id.startswith(CARD_PREFIX) and (await db.get_user(result.from_user.id))["card_attach"]:
        await db.add_card_track(result.from_user.id, result.result_id.removeprefix(CARD_PREFIX))
    log.warning("Chosen %s by %s without inline_message_id", result.result_id, result.from_user.id)
