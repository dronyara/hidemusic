"""Inline mode: @bot <query> searches music; an empty query shows the «сейчас слушает» card
and the statistics cards.

Needs inline mode and inline feedback turned on in @BotFather (/setinline, /setinlinefeedback):
tracks that aren't uploaded yet are sent as a placeholder and swapped for the audio once chosen.
"""

import asyncio
from dataclasses import replace
from ..links import parse_link
import logging
from types import SimpleNamespace
import secrets
import re
from collections import OrderedDict
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import (
    CallbackQuery, ChosenInlineResult, InlineKeyboardButton, InlineKeyboardMarkup, InlineQuery,
    InlineQueryResultArticle, InlineQueryResultCachedAudio, InlineQueryResultCachedPhoto,
    InlineQueryResultsButton, InputMediaAudio, InputMediaPhoto, InputRichMessageContent, InputTextMessageContent,
    Message,
)

from .. import mediatoken
from ..friends import SERVICES
from ..config import Config
from ..catalog_links import alternatives
from ..db import Database, card_user
from ..models import Track, fmt_duration, source_label
from ..service import Music
from ..sharing import NowPlaying, Sharing, rich_post, safe_upload
from ..statcards import KINDS as STAT_KINDS, NoData
from ..ui import audio_caption

log = logging.getLogger(__name__)
router = Router()

SECOND_PREFIX = "card2:"
CARD_PREFIX = "card:"  # result ids of «сейчас слушает» posts: card:<track key>
LOAD_TRACK_PREFIX = "il:"  # placeholder button callback_data: il:<track key>
LOAD_CARD_PREFIX = "ilc:"  # card placeholder button callback_data: ilc:<track key>
ATTACH_OFF, ATTACH_AUTO, ATTACH_BUTTON = 0, 1, 2
_RECENT_LIMIT = 500
_CARD_TOKEN_LIMIT = 1000
# Remembers (user_id, quality) for recently offered inline track placeholders.
_recent_inline: OrderedDict[str, tuple[int, int]] = OrderedDict()
# Per-card opaque tokens so two users sharing the same track never overwrite each other's card.
# token -> (owner_user_id, track_key, photo_id, quality, second)
_card_tokens: OrderedDict[str, tuple[int, str, str, int, bool]] = OrderedDict()


def _remember_inline(track_key: str, user_id: int, quality: int) -> None:
    _recent_inline[track_key] = (user_id, quality)
    _recent_inline.move_to_end(track_key)
    while len(_recent_inline) > _RECENT_LIMIT:
        _recent_inline.popitem(last=False)


def _issue_card_token(owner_id: int, track_key: str, photo_id: str, quality: int, second: bool = False) -> str:
    token = secrets.token_urlsafe(12)
    _card_tokens[token] = (owner_id, track_key, photo_id, quality, second)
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
    return InlineQueryResultsButton(text="🎧 Открыть приложение", start_parameter="open_app")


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
                       sharing: Sharing, *, second: bool = False,
                       friend: str = "") -> InlineQueryResultArticle | InlineQueryResultCachedPhoto:
    db_user = card_user(db_user, second)
    prefix = SECOND_PREFIX if second else CARD_PREFIX
    label = "② " if second else ""
    track, playing = now.track, now.playing
    caption = "сейчас слушает" if playing else "недавно слушал(а)"
    if not playing and now.platform == "HideMusic" and track.source == "lf":
        caption = "последний скроббл HideMusic"
    if friend:
        photo_id = await sharing.card_file(query.from_user, track, db_user["card_theme"], caption,
                                           now.position, second=second, friend=friend)
        label += friend + " · "
    else:
        photo_id = await sharing.card_file(query.from_user, track, db_user["card_theme"], caption, now.position, second=second)
        sharing.card_posts[(query.from_user.id, SECOND_PREFIX + track.key if second else track.key)] = photo_id
    result_id = f"{prefix}{track.key}" if not friend else "friend:" + secrets.token_urlsafe(8)
    status = ("Сейчас слушает" if playing else "Недавно слушал(а)") if friend else (
        "Сейчас слушаю" if playing else "Недавно слушал(а)")
    attach = int(db_user["card_attach"])
    if track.source == "lf" and attach != ATTACH_OFF:
        # A player can supply metadata before the catalog has responded.
        # Keep the key resolvable for the chosen result and button callbacks.
        await sharing.db.save_tracks([replace(track, cover=None) if "/player-art/" in (track.cover or "") else track])
    link_btn = bool(db_user.get("card_link"))
    link_src = db_user.get("card_link_source")
    if attach == ATTACH_OFF:
        # Send as a plain photo so Telegram doesn't stretch it in a rich-message bubble.
        return InlineQueryResultCachedPhoto(
            id=result_id,
            photo_file_id=photo_id,
            title=f"{label}🎧 {status}: {track.title}",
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
        card_token = _issue_card_token(query.from_user.id, track.key, photo_id, db_user["quality"], second)
        await sharing.db.remember_card_button(card_token, *_card_tokens[card_token])
    if friend and attach == ATTACH_AUTO and card_token:
        result_id = "friend:" + card_token
    suffix = (
        " · с кнопкой загрузки трека" if attach == ATTACH_BUTTON
        else " · трек подгрузится после отправки" if needs_button
        else ""
    )
    return InlineQueryResultArticle(
        id=result_id,
        title=f"{label}🎧 {status}: {track.title}",
        description=track.artist + suffix,
        thumbnail_url=track.cover,
        input_message_content=InputRichMessageContent(rich_message=rich_post(photo_id, audio_id)),
        reply_markup=_card_kb(track, load_button=needs_button, link_button=link_btn,
                              link_source=link_src, card_token=card_token),
    )


STAT_PREFIX = "stat:"  # result ids of statistics cards: stat:<kind>:<range>
STAT_CARDS = [("month", "month"), ("artists", "month"), ("tracks", "month"), ("recent", "month")]



STAT_DESCRIPTIONS = {
    "month": "Минуты, прослушивания, топ артистов и треков за 30 дней",
    "artists": "5 артистов, которых ты слушал больше всего за месяц",
    "tracks": "5 треков, которые ты слушал больше всего за месяц",
    "recent": "5 последних треков",
}


def _start_stat_cards(db_user: dict, name: str, sharing: Sharing, cfg: Config,
                      webapp_url: str | None) -> list[asyncio.Task]:
    if not (db_user.get("statsfm") or db_user.get("listenbrainz") or db_user.get("lastfm")):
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


# Inline answers are immutable. Slow cards keep a selectable article and finish on choice.
MENU_BUDGET = 1.15
PENDING = "build:"
_jobs = OrderedDict()
_editing = set()


def _pending_article(uid, kind, task, title, thumbnail=None):
    token = PENDING + secrets.token_urlsafe(12)
    _jobs[token] = (uid, kind, task, asyncio.get_running_loop().time())
    asyncio.get_running_loop().call_later(600, _jobs.pop, token, None)
    while len(_jobs) > 1024:
        _jobs.popitem(last=False)
    return InlineQueryResultArticle(
        id=token, title=title, description="Карточка готовится · можно отправить",
        thumbnail_url=thumbnail,
        input_message_content=InputTextMessageContent(message_text=f"🎧 {title} · готовлю карточку…"),
        reply_markup=_refresh_button(token))


def _refresh_button(token):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Загрузить карточку", callback_data=token)]])


async def _finish_card(token, uid, bot, sharing, target):
    record = _jobs.get(token)
    if not record:
        await bot.edit_message_text(**target, text="Срок карточки истёк. Выбери её заново в @hidemusicbot.")
        return
    if record[0] != uid:
        return
    _, kind, task, created = record
    lock = (token, tuple(target.items()))
    if lock in _editing:
        return
    _editing.add(lock)
    try:
        try:
            if asyncio.get_running_loop().time() - created > 600:
                await bot.edit_message_text(**target, text="Срок карточки истёк. Выбери её заново в @hidemusicbot.")
                return
            item = await asyncio.wait_for(asyncio.shield(task), 40)
            if item is None and kind == "friends":
                item = await _friends_article(sharing, uid, None)
            if item is None and kind in STAT_KINDS:
                user = await sharing.db.get_user(uid)
                photo, _ = await sharing.stats.photo(user, user.get("name") or "Я", kind, "month")
                await bot.edit_message_text(**target, rich_message=rich_post(photo))
                return
            if item is None and kind in ("now","second"):
                user = await sharing.db.get_user(uid)
                if now := await sharing.listening(user):
                    actor = SimpleNamespace(id=uid, first_name=user.get("name") or "Я", username=user.get("username"))
                    item = await _card_result(SimpleNamespace(from_user=actor), now, user,
                                              sharing, second=kind=="second")
            if item is None:
                raise NoData("Нет данных")
            if isinstance(item, InlineQueryResultCachedPhoto):
                await bot.edit_message_media(**target, media=InputMediaPhoto(media=item.photo_file_id),
                                             reply_markup=item.reply_markup)
            else:
                await bot.edit_message_text(**target, rich_message=item.input_message_content.rich_message,
                                            reply_markup=item.reply_markup)
        except Exception as exc:
            if "message is not modified" in str(exc).lower():
                return
            log.warning("Deferred %s failed: %s", kind, type(exc).__name__)
            await bot.edit_message_text(**target,
                text="Данных пока нет. Попробуй ещё раз." if isinstance(exc, NoData) else "Не удалось загрузить карточку.",
                reply_markup=_refresh_button(token))
            return
        if kind in ("now", "second") and isinstance(item, InlineQueryResultArticle):
            second = kind == "second"
            user = card_user(await sharing.db.get_user(uid), second)
            if int(user["card_attach"]) == ATTACH_AUTO:
                key = item.id.removeprefix(SECOND_PREFIX if second else CARD_PREFIX)
                await sharing.db.add_card_track(uid, key)
                blocks = item.input_message_content.rich_message.blocks
                if len(blocks) == 1 and (track := await sharing.music.track(key)):
                    await _swap_placeholder(bot, sharing.db, sharing, track, uid, user["quality"],
                                            is_card=True, second=second, card_id=blocks[0].photo.media, **target)
    finally:
        _editing.discard(lock)


@router.callback_query(F.data.startswith(PENDING))
async def refresh_card(call: CallbackQuery, bot: Bot, sharing: Sharing):
    record = _jobs.get(call.data)
    if not record or not call.inline_message_id:
        await call.answer("Выбери карточку заново в @hidemusicbot", show_alert=True)
        return
    if record[0] != call.from_user.id:
        await call.answer("Обновить карточку может её автор")
        return
    await call.answer("Загружаю…")
    await _finish_card(call.data, call.from_user.id, bot, sharing, {"inline_message_id": call.inline_message_id})


async def _menu_cards(query, user, sharing, cfg, url):
    loop = asyncio.get_running_loop()
    started = loop.time()
    uid = user["id"]
    stats = _start_stat_cards(user, query.from_user.first_name or "Я", sharing, cfg, url)
    listening = asyncio.create_task(sharing.listening(user))
    board = asyncio.create_task(_friends_article(sharing, uid, url, quick=True, listening=listening))

    async def current(second):
        try:
            now = await listening
            if now:
                return await _card_result(query, now, user, sharing, second=second)
        except Exception:
            log.exception("Current card failed")
        return None

    songs = [asyncio.create_task(current(False))]
    if user.get("second_enabled"):
        songs.append(asyncio.create_task(current(True)))
    await asyncio.wait([*songs, board, *stats], timeout=MENU_BUDGET)
    items = []
    waiting = []
    def add(task, kind, title, thumbnail=None, keep=False):
        if task.done() and not task.cancelled() and task.result() is not None:
            items.append(task.result())
        elif not task.done() or keep:
            waiting.append(kind)
            items.append(_pending_article(uid, kind, task, title, thumbnail))

    now = listening.result() if listening.done() and not listening.cancelled() and not listening.exception() else None
    for i, task in enumerate(songs):
        title = ("② " if i else "") + ("🎧 " + now.track.title if now else "🎧 Мой трек")
        add(task, "second" if i else "now", title, now.track.cover if now else None, keep=bool(now))
    if (board.done() and board.result()) or await sharing.friends.profiles(uid):
        add(board, "friends", "Что слушают друзья", keep=True)
    for (kind, _), task in zip(STAT_CARDS, stats):
        add(task, kind, STAT_KINDS[kind], keep=True)
    log.info("Inline menu %.0fms cards=%d pending=%s", (loop.time()-started)*1000, len(items), ",".join(waiting))
    return items


async def _friends_article(sharing, uid, webapp_url, *, quick=False, listening=None):
    try:
        article = await sharing.friends.board.article(uid, quick=quick, listening=listening)
        if article and webapp_url:
            token = mediatoken.make(sharing.cfg.bot_token, uid, ttl=300)
            url = f"{webapp_url.rstrip('/')}/media/friends.jpg?t={token}&small=1&page=1"
            return article.model_copy(update={"thumbnail_url": url, "thumbnail_width": 360, "thumbnail_height": 360 if article.input_message_content.rich_message.blocks[0].type == "slideshow" else 450})
        return article
    except Exception:
        log.warning("Friends article unavailable", exc_info=True)
        return None


async def _friend_results(query, text, db_user, sharing, caption):
    uid = query.from_user.id
    friends = sharing.friends

    async def current(profile):
        try:
            songs = await friends.songs(uid, profile)
            return await friends.resolve(uid, songs[0]["token"]) if songs else None
        except Exception:
            log.debug("Friend listening unavailable", exc_info=True)
            return None

    if text.startswith("friend:"):
        selected = [await friends.resolve(uid, text[7:])]
    else:
        name = text.partition(" ")[2].strip().lstrip("@").casefold()
        def names(p):
            return (p["name"].casefold(), (p.get("display") or p["name"]).lstrip("@").casefold())

        profiles = [p for p in await friends.profiles(uid) if any(name in n for n in names(p))]
        profiles.sort(key=lambda p: name not in names(p))
        selected = await asyncio.gather(*(current(p) for p in profiles[:4]))

    async def results_for(pair):
        if not pair:
            return []
        profile, song = pair
        nickname = profile.get("display") if profile["service"] == "statsfm" else None
        label = f"{nickname or profile['name']} · {SERVICES[profile['service']]}"
        track = None
        if song.spotify_id:
            track = Track("sp", song.spotify_id, song.title, song.artist, song.duration, song.cover, song.album)
            await sharing.db.save_tracks([track])
        else:
            try:
                track = await asyncio.wait_for(sharing.matched(song), timeout=4)
            except Exception:
                log.debug("Friend song match unavailable", exc_info=True)
        if not track:
            track = Sharing.metadata_track(dict(title=song.title, artist=song.artist,
                                               duration=song.duration, cover=song.cover, album=song.album))
        now = NowPlaying(track, song.playing, song.position)
        variants = [False, True] if len(selected) == 1 and db_user.get("second_enabled") else [False]
        cards = await asyncio.gather(*(
            _card_result(query, now, db_user, sharing, second=second, friend=label) for second in variants
        ), return_exceptions=True)
        results = []
        for card in cards:
            if isinstance(card, Exception):
                log.warning("Friend card unavailable", exc_info=card)
            else:
                results.append(card)
        if len(selected) == 1 and track.source != "lf":
            results += await _track_results([track], db_user["quality"], sharing.db, caption,
                                            user_id=uid, channel=query.chat_type == "channel")
        return results

    groups = await asyncio.gather(*(results_for(pair) for pair in selected), return_exceptions=True)
    results, ids = [], set()
    for group in groups:
        if isinstance(group, Exception):
            log.warning("Friend card failed", exc_info=group)
            continue
        for item in group:
            if item.id not in ids:
                results.append(item)
                ids.add(item.id)
    return results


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

    async def add_cards(now: NowPlaying) -> None:
        variants = [False, True] if db_user.get("second_enabled") else [False]
        cards = await asyncio.gather(*(
            _card_result(query, now, db_user, sharing, second=second) for second in variants
        ), return_exceptions=True)
        for card in cards:
            if isinstance(card, Exception):
                log.error("Inline card failed", exc_info=card)
            else:
                results.append(card)

    try:
        if text.casefold() == "что слушают друзья":
            if article := await _friends_article(sharing, query.from_user.id, webapp_url):
                results.append(article)
        elif text.casefold() == "друзья":
            article, individual = await asyncio.gather(
                _friends_article(sharing, query.from_user.id, webapp_url),
                _friend_results(query, text, db_user, sharing, caption))
            results = ([article] if article else []) + individual
        elif text.startswith("friend:") or text.casefold().partition(" ")[0] == "друзья":
            results = await _friend_results(query, text, db_user, sharing, caption)
        elif podcast := re.fullmatch(r"\(\s*(?:подкаст(?:ы)?|podcasts?)\s*\)\s*(.*)",text,re.I):
            phrase = podcast.group(1).strip()[:180]
            link = parse_link(phrase)
            if link and link[0] == "yt_track":
                video = await music.track("yt:" + link[1])
                tracks = [replace(video, source="pod")] if video and 0 < video.duration <= 14400 else []
            else:
                tracks = await music.youtube.episodes(phrase) if phrase else []
            if tracks:
                await db.save_tracks(tracks)
                results = await _track_results(tracks,quality,db,caption,user_id=query.from_user.id,
                                               channel=query.chat_type=="channel")
        elif text.startswith(CARD_PREFIX):
            # A card for a specific track, shared from the Mini App.
            if track := await music.track(text.removeprefix(CARD_PREFIX)):
                await add_cards(NowPlaying(track, True, None))
        elif not text:
            results += await _menu_cards(query, db_user, sharing, cfg, webapp_url)
            history = await db.get_history(query.from_user.id, 20)
            results += await _track_results(history, quality, db, caption,
                                            user_id=query.from_user.id, channel=query.chat_type == "channel")
        else:
            sc_only = False
            # All sources at once; the one picked in the settings goes first.
            try:
                code, phrase, explicit = music.search_input(db_user["source"], text[:200])
            except ValueError:
                tracks = []
            else:
                sc_only = explicit and code == "sc"
                if sc_only:
                    try:
                        tracks = await music.search(code, phrase)
                    except Exception as exc:
                        log.info("SoundCloud search unavailable: %s", type(exc).__name__)
                        tracks = []
                else:
                    tracks = await music.search(code, phrase) if explicit else await music.search_all(code, phrase)
            if sc_only and not tracks:
                links = await alternatives(music, phrase)
                results.append(InlineQueryResultArticle(
                    id="catalog:"+secrets.token_urlsafe(8), title=phrase,
                    description="Нет результатов SoundCloud · Deezer, YouTube и Bandcamp",
                    input_message_content=InputTextMessageContent(message_text=f"🎧 <b>{escape(phrase)}</b>\nОткрыть в другом каталоге ↓"),
                    reply_markup=links))
            else:
                results = await _track_results(tracks[:40], quality, db, caption,
                                           user_id=query.from_user.id, channel=query.chat_type == "channel")
    except Exception:
        log.exception("Inline query %r failed", text)

    logged = "friend" if text.startswith("friend:") or text.casefold().partition(" ")[0] == "друзья" else text[:50]
    log.info("Inline %r from %s: %d results", logged, query.from_user.id, len(results))
    await query.answer(results, cache_time=0 if not text else 5, is_personal=True, button=_app_button(webapp_url))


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
    second: bool = False,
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
        owner = card_user(await db.get_user(user_id), second)
        keep_kb = _card_kb(
            track, load_button=False, link_button=bool(owner.get("card_link")),
            link_source=owner.get("card_link_source"),
        )
    try:
        if not audio_id:
            if is_card:
                # Never strip the original load button on failure. A channel
                # post and chosen_inline_result may race for the same card.
                log.warning("Card audio unavailable for %s, retaining load button", track.key)
            elif track.source == "sc":
                links = await alternatives(sharing.music, track.full_title, track)
                await bot.edit_message_text(
                    **target, reply_markup=links,
                    text=f"🎧 <b>{escape(track.full_title)}</b>\nЗапись SoundCloud недоступна. Другие каталоги ↓")
            else:
                await bot.edit_message_text(
                    **target,
                    text=f"🎧 <b>{escape(track.full_title)}</b>\n❌ Не получилось загрузить трек",
                )
            return False
        if is_card:
            photo_id = card_id or sharing.card_posts.get((user_id, SECOND_PREFIX + track.key if second else track.key))
            if not photo_id and user and getattr(user, "id", None) == user_id:
                db_user = card_user(await db.get_user(user_id), second)
                photo_id = await sharing.card_file(user, track, db_user["card_theme"], "сейчас слушает", second=second)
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
    if result.result_id.startswith("catalog:"):
        return
    if result.result_id.startswith(PENDING):
        await _finish_card(result.result_id, result.from_user.id, bot, sharing,
                           {"inline_message_id": result.inline_message_id})
        return
    if result.result_id.startswith("friend:"):
        token = _card_tokens.get(result.result_id[7:]) or await db.card_button(result.result_id[7:])
        if token and token[0] == result.from_user.id:
            uid, key, photo, quality, second = token
            if track := await music.track(key):
                await _swap_placeholder(bot, db, sharing, track, uid, quality, is_card=True, second=second,
                                        user=result.from_user, inline_message_id=result.inline_message_id, card_id=photo)
        return
    if result.result_id.startswith(STAT_PREFIX):
        return  # a finished picture, nothing to swap
    second = result.result_id.startswith(SECOND_PREFIX)
    db_user = card_user(await db.get_user(result.from_user.id), second)
    quality = db_user["quality"]
    is_card = second or result.result_id.startswith(CARD_PREFIX)
    track = await music.track(result.result_id.removeprefix(SECOND_PREFIX if second else CARD_PREFIX))
    log.info("Chosen %s by %s", result.result_id, result.from_user.id)
    if is_card and track and int(db_user["card_attach"]) == ATTACH_AUTO:
        await db.add_card_track(result.from_user.id, track.key)
    if is_card and int(db_user["card_attach"]) != ATTACH_AUTO:
        return  # button-only or off: wait for an explicit button tap
    if not track or (await db.get_file(track.key, quality) and not is_card):
        return  # an already uploaded track was sent as is

    await _swap_placeholder(
        bot, db, sharing, track, result.from_user.id, quality,
        is_card=is_card, second=second, user=result.from_user, inline_message_id=result.inline_message_id,
    )


@router.chosen_inline_result()
async def on_chosen_unknown(result: ChosenInlineResult, db: Database, music: Music, sharing: Sharing) -> None:
    """Telegram omits inline_message_id (e.g. posting in a channel on behalf of the channel):
    still upload & cache the track immediately so channel_post, the refresh button, or a retry gets it."""
    if result.result_id.startswith((STAT_PREFIX, "friend:", PENDING)):
        return
    second = result.result_id.startswith(SECOND_PREFIX)
    db_user = card_user(await db.get_user(result.from_user.id), second)
    quality = db_user["quality"]
    is_card = second or result.result_id.startswith(CARD_PREFIX)
    track_key = result.result_id.removeprefix(SECOND_PREFIX if second else CARD_PREFIX)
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
    for row in post.reply_markup.inline_keyboard:
        for button in row:
            token = button.callback_data or ""
            if token.startswith(PENDING) and token in _jobs:
                await _finish_card(token, _jobs[token][0], bot, sharing,
                                   {"chat_id": post.chat.id, "message_id": post.message_id})
                return
    parsed = _placeholder_data(post)
    if not parsed:
        return
    is_card, payload = parsed
    second = False
    card_id = None
    if is_card and (tok := _card_tokens.get(payload) or await db.card_button(payload)):
        user_id, track_key, card_id, quality, second = tok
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
    if is_card and user_id and int(card_user(await db.get_user(user_id), second)["card_attach"]) != ATTACH_AUTO:
        return  # button-only card: wait for an explicit tap
    await _swap_placeholder(
        bot, db, sharing, track, user_id, quality,
        is_card=is_card, second=second, user=post.from_user, card_id=card_id, chat_id=post.chat.id, message_id=post.message_id,
    )


@router.callback_query(F.data.startswith((LOAD_TRACK_PREFIX, LOAD_CARD_PREFIX)))
async def on_load_placeholder(call: CallbackQuery, bot: Bot, db: Database, music: Music, sharing: Sharing) -> None:
    """Manual fallback when Telegram omitted inline_message_id and the bot isn't an admin in the channel."""
    data = call.data or ""
    is_card = data.startswith(LOAD_CARD_PREFIX)
    payload = data.removeprefix(LOAD_CARD_PREFIX if is_card else LOAD_TRACK_PREFIX)
    second = False
    card_id = None
    if is_card and (tok := _card_tokens.get(payload) or await db.card_button(payload)):
        user_id, track_key, card_id, quality, second = tok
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
            is_card=is_card, second=second, user=call.from_user, card_id=card_id,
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
