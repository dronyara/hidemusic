"""HTTP API and static files for the Telegram Mini App."""

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import io
import json
import logging
import math
import time
import uuid
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from aiogram import Bot
from aiogram.types import (
    BufferedInputFile, InlineQueryResultArticle, InlineQueryResultCachedPhoto, InputRichMessageContent, User,
)
from aiogram.utils.web_app import safe_parse_webapp_init_data
import aiohttp
from aiohttp import web

from .. import amp, VERSION, animated, cards, cutter, daily, friendboard, layout, mediatoken, platforms, poster, profile, statcards, wrapped
from ..config import Config
from ..db import CARD_FIELDS, Database, card_user
from ..delivery import deliver
from ..downloader import DownloadError, Progress
from .. import ynison
from ..nowplaying import listenbrainz_id, statsfm_id
from ..models import LINK_SOURCE_CODES, LINK_SOURCES, SOURCES, Track, fmt_duration, plural
from ..recognize import Recognizer
from ..service import Music
from ..sharing import NowPlaying, Sharing, rich_post, safe_upload
from ..statcards import NoData
from ..ui import QUALITIES

log = logging.getLogger(__name__)

STATIC = Path(__file__).with_name("static")
INIT_DATA_TTL = 24 * 3600
JOB_TTL = 15 * 60
RENDER_TTL = 300  # seconds a rendered card picture is reused
MAX_RENDERS = 300
MAX_QUEUED = 60
MAX_PLAYLIST = 1000
NO_CACHE = {"Cache-Control": "no-cache"}
APP_THEMES = ("auto", "dark", "amoled", "light", "ocean", "sunset", "forest")
MAX_BACKGROUND = 10 * 1024 * 1024


def track_json(track: Track, favorites: set[str]) -> dict:
    return {
        "key": track.key,
        "source": track.source,
        "title": track.title,
        "artist": track.artist,
        "duration": track.duration,
        "cover": track.cover,
        "album": track.album,
        "favorite": track.key in favorites,
    }


def error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"error": message}, status=status)


@dataclass
class Job:
    id: str
    user_id: int
    track: Track
    kind: str = "send"  # send: the track to the chat; cut: a piece of it (params: start, end, fmt)
    params: dict = field(default_factory=dict)
    progress: Progress = field(default_factory=Progress)
    state: str = "queued"  # queued -> running -> done | error
    finished: float | None = None

    def json(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "key": self.track.key,
            "title": self.track.title,
            "state": self.state,
            "stage": self.progress.stage,
            "percent": round(self.progress.percent, 3),
            "error": self.progress.error,
        }


class WebApp:
    def __init__(self, bot: Bot, cfg: Config, db: Database, music: Music, sharing: Sharing,
                 recognizer: Recognizer, users=None) -> None:
        self.bot, self.cfg, self.db, self.music, self.sharing = bot, cfg, db, music, sharing
        self.recognizer = recognizer
        self.users = users
        self.started_at = time.time()
        self._jobs: dict[str, Job] = {}
        self._tasks: set[asyncio.Task] = set()
        self._user_slots: OrderedDict[int, asyncio.Semaphore] = OrderedDict()
        self._renders: OrderedDict[tuple, tuple[float, bytes]] = OrderedDict()

    def _active_jobs(self, user_id: int) -> int:
        return sum(1 for j in self._jobs.values() if j.user_id == user_id and j.state in ("queued", "working"))

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        def _done(t: asyncio.Task) -> None:
            self._tasks.discard(t)
            if not t.cancelled() and (err := t.exception()):
                log.warning("Background task failed", exc_info=err)
        task.add_done_callback(_done)
        return task

    def build(self) -> web.Application:
        app = web.Application(middlewares=[self._auth])
        r = app.router
        r.add_get("/", self.index)
        r.add_get("/player-art/{owner}/{file}", self.player_art)
        r.add_static("/static", STATIC, append_version=False)
        r.add_get("/api/me", self.me)
        r.add_post("/api/friends", self.friends)
        r.add_post("/api/settings", self.settings)
        r.add_post("/api/ynison", self.ynison_settings)
        r.add_get("/api/gifts", self.gifts)
        r.add_post("/api/gifts", self.gifts)
        r.add_get("/api/search", self.search)
        r.add_get("/api/library", self.library)
        r.add_get("/api/scrobbles", self.scrobbles)
        r.add_post("/api/scrobbles/delete", self.remove_scrobbles)
        r.add_post("/api/favorite", self.favorite)
        r.add_post("/api/download", self.download)
        r.add_get("/api/jobs", self.jobs)
        r.add_post("/api/cut", self.cut)
        r.add_post("/api/recognize", self.recognize)
        r.add_post("/api/share-card", self.share_card)
        r.add_post("/api/card-sent", self.card_sent)
        r.add_post("/api/card/background", self.card_background)
        r.add_post("/api/platform/icon", self.platform_icon)
        r.add_get("/media/platform.png", self.platform_icon_picture)
        r.add_get("/api/profile", self.profile)
        r.add_get("/api/card-data", self.card_data)
        r.add_post("/api/share-profile", self.share_profile)
        r.add_post("/api/animated", self.animated_card)
        r.add_post("/api/daily-now", self.daily_now)
        r.add_get("/media/profile.jpg", self.profile_picture)
        r.add_post("/api/stats/{action:send|share}", self.stat_share)
        r.add_get("/media/avatar/{id:\\d+}", self.avatar)
        # <img> tags can't send headers: media URLs carry a signed token instead.
        r.add_get("/media/friends.jpg", self.friends_picture)
        r.add_get("/media/stat.jpg", self.stat_picture)
        r.add_get("/api/playlists", self.playlists)
        r.add_post("/api/playlists", self.create_playlist)
        r.add_post("/api/playlists/import", self.import_playlist)
        r.add_get("/api/playlists/{id:\\d+}", self.playlist)
        r.add_post("/api/playlists/{id:\\d+}/{action}", self.playlist_action)
        r.add_get("/api/shared/{code}", self.shared_playlist)
        r.add_post("/api/shared/{code}/save", self.save_shared)
        r.add_get("/media/card.jpg", self.card_preview)
        r.add_route("*", "/np/{token}", self.push_now)
        r.add_get("/np/{token}/now", self.now_json)
        # ListenBrainz-compatible: an app is pointed at «https://host/lb/» and given the personal key as its token
        r.add_route("*", "/lb/{tail:.*}", self.listenbrainz_api)
        r.add_get("/download/{name}", self.download_file)
        # admin-only API
        r.add_get("/api/admin/stats", self.admin_stats)
        r.add_get("/api/admin/users", self.admin_users)
        r.add_post("/api/admin/ban", self.admin_ban)
        r.add_post("/api/admin/clear-cache", self.admin_clear_cache)
        r.add_post("/api/admin/broadcast", self.admin_broadcast)
        return app

    # auth
    @web.middleware
    async def _auth(self, request: web.Request, handler):
        if request.path.startswith("/api/"):
            init_data = request.headers.get("Authorization", "").removeprefix("tma ")
            try:
                data = safe_parse_webapp_init_data(self.cfg.bot_token, init_data)
            except ValueError:
                log.warning("Bad init data on %s (%d bytes)", request.path, len(init_data))
                raise web.HTTPUnauthorized(text="bad init data") from None
            if not data.user or time.time() - data.auth_date.timestamp() > INIT_DATA_TTL:
                log.warning("Expired init data on %s from %s", request.path, data.user and data.user.id)
                raise web.HTTPUnauthorized(text="init data expired")
            request["user"] = data.user
            request["user_id"] = data.user.id
            if (await self.db.get_user(data.user.id)).get("banned"):
                raise web.HTTPForbidden(text="banned")
        elif request.path.startswith("/media/"):
            if not (user_id := self._check_token(request.query.get("t", ""))):
                raise web.HTTPForbidden()
            request["user_id"] = user_id
            if request.query.get("theme","").startswith("amp") or request.query.get("style"):
                request["amp"] = await amp.allowed(self.db, user_id, self.cfg.admin_ids)
        return await handler(request)

    def _token(self, user_id: int) -> str:
        return mediatoken.make(self.cfg.bot_token, user_id)

    def _check_token(self, token: str) -> int | None:
        return mediatoken.check(self.cfg.bot_token, token)

    async def _json(self, request: web.Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="bad json") from None
        return body if isinstance(body, dict) else {}

    async def _tracks_json(self, user_id: int, tracks: list[Track]) -> list[dict]:
        favorites = await self.db.favorite_keys(user_id)
        return [track_json(t, favorites) for t in tracks]

    # pages
    async def index(self, _: web.Request) -> web.Response:
        # Versioned links: Telegram's web view caches scripts hard, a new version must load at once.
        version = int(max((STATIC / name).stat().st_mtime for name in ("app.js", "app.css", "index.html")))
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        html = html.replace("/static/app.js", f"/static/app.js?v={version}").replace("/static/app.css", f"/static/app.css?v={version}")
        return web.Response(text=html, content_type="text/html", headers=NO_CACHE)

    async def me(self, request: web.Request) -> web.Response:
        skin = await amp.allowed(self.db, request["user_id"], self.cfg.admin_ids)
        tg_user = request["user"]
        await self.db.touch_user(tg_user.id, tg_user.first_name, tg_user.username)
        user = await self.db.get_user(request["user_id"])
        me = await self.bot.me()
        return web.json_response({
            "settings": {
                "source": self.music.pick_source(user["source"]),
                "quality": user["quality"],
                "secondEnabled": bool(user["second_enabled"]),
                "secondCard": {
                    "cardTheme": user["second_card_theme"],
                    "cardAttach": int(user["second_card_attach"]),
                    "cardLink": bool(user["second_card_link"]),
                    "cardLinkSource": user["second_card_link_source"],
                    "cardLyrics": bool(user["second_card_lyrics"]),
                    "cardStyle": await self.sharing.card_style(request["user_id"], True),
                },
                "cardTheme": user["card_theme"],
                "cardAttach": int(user["card_attach"]),
                "cardLink": bool(user.get("card_link")),
                "cardLinkSource": user.get("card_link_source") or "auto",
                "cardLyrics": bool(user.get("card_lyrics")),
                "lastfm": user["lastfm"],
                "statSource": statcards.provider(user),
                "lastfmKeySaved": bool(user.get("lastfm_key")),
                "statsfm": user["statsfm"],
                "listenbrainz": user.get("listenbrainz"),
                "cardStyle": await self.sharing.card_style(request["user_id"]),
                "appTheme": user.get("app_theme") or "auto",
                "dailyMix": bool(user.get("daily_mix")),
                "dailySource": user.get("daily_source") or "yt",
                "dailyHour": user.get("daily_hour") or 9,
                "friendsStyle": poster.normalize(self.sharing.saved_style(user, "friends_style")),
                "statStyle": poster.normalize(self.sharing.saved_style(user, "stat_style")),
                "profileStyle": poster.normalize({"align": "center", **(self.sharing.saved_style(user, "profile_style") or {})}),
                "platform": user.get("platform"),
                "platformName": user.get("platform_name") or "",
                "pushUrl": f"/np/{user['push_token']}" if user.get("push_token") else None,
                "pushToken": user.get("push_token"),
                "scrobblerExe": (self.cfg.data_dir / "downloads" / "HideMusicScrobbler.exe").is_file(),
            },
            "platforms": [{"code": code, "name": name, "color": "#%02x%02x%02x" % color,
                           "icon": f"/static/platforms/{code}.png" if platforms.has_icon(code) else None}
                          for code, (name, color) in platforms.PLATFORMS.items()],
            "platformIcon": self.sharing.platform_icon_path(request["user_id"]).exists(),
            "friendCount": len(await self.sharing.friends.profiles(request["user_id"])),
            "posterThemes": [{"code": code, "name": name, "values": values} for code, (name, values) in poster.THEMES.items()
                             if (code != "xp" or request["user_id"] in self.cfg.admin_ids) and (code not in amp.THEMES or code == skin)],
            "downloads": user["downloads"],
            "cards": dict(zip(("sent", "tracks"), await self.db.card_counts(request["user_id"]))),
            "name": user.get("name") or tg_user.first_name or "Я",
            "avatar": self._avatar_url(request["user_id"], request["user_id"]),
            "sources": [{"code": c, "name": SOURCES[c][0]} for c in self.music.enabled_sources()],
            "sourceList": [{"code": c, "name": label[0], "available": c in self.music.enabled_sources()}
                           for c, label in SOURCES.items()],
            "qualities": QUALITIES,
            "themes": ([{"code":skin, "name":amp.THEMES[skin][0]}] if skin else [])
                      + [{"code": code, "name": name} for code, name in cards.THEMES.items()]
                      + ([{"code": "xp", "name": "Windows XP"}] if request["user_id"] in self.cfg.admin_ids else []),
            "linkSources": [{"code": code, "name": name} for code, name in LINK_SOURCES],
            "lastfmEnabled": self.sharing.lastfm.enabled,
            "inline": bool(me.supports_inline_queries),
            "bot": me.username,
            "isAdmin": request["user_id"] in self.cfg.admin_ids,
            "token": self._token(request["user_id"]),
            "version": VERSION, "seenVersion": user.get("seen_version"),
        })

    async def friends(self, request: web.Request) -> web.Response:
        body = await self._json(request)
        try:
            uid = request["user_id"]
            if body.get("action") == "board":
                result = await self.sharing.friends.board.article(uid)
                if not result:
                    return error("Сначала добавь друзей")
                prepared = await self.bot.save_prepared_inline_message(
                    user_id=uid, result=result, allow_user_chats=True, allow_bot_chats=True,
                    allow_group_chats=True, allow_channel_chats=True)
                return web.json_response({"id": prepared.id})
            result = await self.sharing.friends.request(uid, body, bot=self.bot)
            for section in ("profiles", "pending"):
                for p in result.get(section, []):
                    if p.get("service") == "telegram" and p.get("id", 0) < 0:
                        p["avatar"] = self._avatar_url(uid, uid) + "&friend=" + str(-p["id"])
        except ValueError as exc:
            return error(str(exc))
        except (TimeoutError, LookupError, OSError):
            return error("Не удалось получить профиль. Проверь ник или попробуй позже.", 503)
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    async def gifts(self, request: web.Request) -> web.Response:
        from .gifts import event

        body = await self._json(request) if request.method == "POST" else {}
        if body.get("action") in ("draw", "goal"):
            self._require_admin(request)
        uid = request["user_id"]
        try:
            from .winter import reader, notify
            if body.get("action") in ("read", "finish", "share"):
                preview_uid = None
                if "preview" in body:
                    self._require_admin(request)
                    preview_uid = int(str(body["preview"]))
                result = await reader(self.bot, self.db.path, uid, body["action"],preview_uid=preview_uid)
            else:
                result = await event(self.db.path, uid, uid in self.cfg.admin_ids, body)
                if body.get("action") == "draw":
                    result["noticeFailures"] = await notify(self.bot, self.db.path)
        except ValueError as exc:
            return error(str(exc))
        return web.json_response(result, headers=NO_CACHE)

    async def ynison_settings(self, request):
        body = await request.json()
        action = body.get("action") if isinstance(body, dict) else None
        if action not in ("status", "connect", "off"):
            raise web.HTTPBadRequest()
        data = await ynison.change(getattr(self.sharing, "ynison", None), request["user_id"], action)
        return web.json_response(data, headers={"Cache-Control":"no-store"})

    async def settings(self, request: web.Request) -> web.Response:
        body = await self._json(request)
        fields = {}
        if body.get("seenVersion") == VERSION:
            fields["seen_version"] = VERSION
        if body.get("source") in self.music.enabled_sources():
            fields["source"] = body["source"]
        if body.get("quality") in QUALITIES:
            fields["quality"] = body["quality"]
        requested = [body.get("cardTheme")]
        requested.extend(body[k].get("theme") for k in ("friendsStyle","statStyle","profileStyle")
                         if isinstance(body.get(k),dict))
        if any(isinstance(v,str) and v.startswith("amp") for v in requested):
            skin = await amp.allowed(self.db, request["user_id"], self.cfg.admin_ids)
            if any(isinstance(v,str) and v.startswith("amp") and v != skin for v in requested):
                return error("Недоступная тема", 403)
        if body.get("cardTheme") in amp.THEMES or body.get("cardTheme") in cards.THEMES or (body.get("cardTheme") == "xp" and request["user_id"] in self.cfg.admin_ids):
            fields["card_theme"] = body["cardTheme"]
        if isinstance(body.get("cardAttach"), bool):
            fields["card_attach"] = int(body["cardAttach"])
        elif isinstance(body.get("cardAttach"), int) and body["cardAttach"] in (0, 1, 2):
            fields["card_attach"] = body["cardAttach"]
        if isinstance(body.get("cardLink"), bool):
            fields["card_link"] = int(body["cardLink"])
        if body.get("cardLinkSource") in LINK_SOURCE_CODES:
            fields["card_link_source"] = body["cardLinkSource"]
        if isinstance(body.get("cardLyrics"), bool):
            fields["card_lyrics"] = int(body["cardLyrics"])
        if isinstance(body.get("cardStyle"), dict):
            fields["card_style"] = json.dumps(cards.normalize_style(body["cardStyle"]))
        if body.get("variant") == 2:
            for name in CARD_FIELDS:
                if name in fields:
                    fields["second_" + name] = fields.pop(name)
        if isinstance(body.get("secondEnabled"), bool):
            fields["second_enabled"] = int(body["secondEnabled"])
        if body.get("appTheme") in APP_THEMES or (body.get("appTheme") == "xp" and request["user_id"] in self.cfg.admin_ids):
            fields["app_theme"] = body["appTheme"]
        if body.get("dailySource") in ("yt", "sc"):
            fields["daily_source"] = body["dailySource"]
        if isinstance(body.get("dailyMix"), bool):
            fields["daily_mix"] = int(body["dailyMix"])
        if isinstance(body.get("dailyHour"), int) and 5 <= body["dailyHour"] <= 23:
            fields["daily_hour"] = body["dailyHour"]
            fields["daily_sent"] = None  # a new hour today still counts
        if "statsfm" in body:
            name = statsfm_id(str(body["statsfm"] or ""))
            if body["statsfm"] and not name:
                return error("Не понял ник: вставь ссылку на профиль stats.fm или ник")
            if name and (problem := await self.sharing.statsfm.check(name)):
                return error(problem)
            fields["statsfm"] = name
        for key, column in (("friendsStyle", "friends_style"), ("statStyle", "stat_style"), ("profileStyle", "profile_style")):
            if isinstance(body.get(key), dict):
                if body[key].get("theme") == "xp" and request["user_id"] not in self.cfg.admin_ids:
                    return error("Недоступная тема")
                fields[column] = json.dumps(poster.normalize(body[key]))
        if "platform" in body:
            code = body["platform"]
            if code not in (*platforms.PLATFORMS, platforms.CUSTOM, None, ""):
                return error("Нет такой платформы")
            fields["platform"] = code or None
        if isinstance(body.get("platformName"), str):
            fields["platform_name"] = body["platformName"].strip()[:platforms.MAX_NAME] or None
        if body.get("pushLink") in ("new", "off"):
            fields["push_token"] = secrets.token_urlsafe(12) if body["pushLink"] == "new" else None
            fields["pushed"] = fields["last_device_song"] = None
        if "listenbrainz" in body:
            name = listenbrainz_id(str(body["listenbrainz"] or ""))
            if body["listenbrainz"] and not name:
                return error("Не понял ник: вставь ссылку на профиль ListenBrainz или ник")
            if name and (problem := await self.sharing.listenbrainz.check(name)):
                return error(problem)
            fields["listenbrainz"] = name
        if "statSource" in body:
            source = body["statSource"]
            current = await self.db.get_user(request["user_id"])
            if not isinstance(source, str) or source not in statcards.PROVIDERS or not current.get(source):
                return error("Сначала подключи сервис")
            fields["stat_source"] = source
        if "lastfm" in body:
            name = str(body["lastfm"] or "").strip().lstrip("@")[:64]
            current = await self.db.get_user(request["user_id"])
            key = str(body.get("lastfmKey") or "").strip() or current.get("lastfm_key") or ""
            if name:
                if not (re.fullmatch(r"[a-fA-F0-9]{32}", key) or (not key and self.sharing.lastfm.enabled)):
                    return error("Нужен API key Last.fm из 32 символов")
                try:
                    valid = await self.sharing.lastfm.user_exists(name, key)
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    return error("Last.fm временно недоступен")
                if not valid:
                    return error("Проверь ник и API key Last.fm")
            fields.update(lastfm=name or None, lastfm_key=(key or None) if name else None)
        if fields:
            await self.db.set_user(request["user_id"], **fields)
        return await self.me(request)

    async def search(self, request: web.Request) -> web.Response:
        user_id = request["user_id"]
        query = request.query.get("q", "").strip()[:300]
        if not query:
            return web.json_response({"kind": "search", "tracks": []})

        if link := await self.music.parse(query):
            kind, ident = link
            if not self.music.source(kind[:2]):
                return error(f"{SOURCES[kind[:2]][0]} не подключён к боту")
            try:
                title, tracks, cover = await self.music.open_link(kind, ident)
            except Exception:
                log.exception("Could not open link %s %s", kind, ident)
                return error("Не получилось открыть ссылку. Проверь, что она публичная", 502)
            return web.json_response({
                "kind": "collection" if title else "link",
                "title": title,
                "cover": cover,
                "link": query,
                "tracks": await self._tracks_json(user_id, tracks),
            })

        try:
            source, query, _ = self.music.search_input(request.query.get("source", "yt"), query)
        except ValueError as exc:
            return error(str(exc))
        try:
            tracks = await self.music.search(source, query)
        except Exception:
            log.exception("Search in %s failed for %r", source, query)
            return error(f"{SOURCES[source][0]} сейчас не отвечает, попробуй другой источник", 502)
        return web.json_response({
            "kind": "search", "source": source, "tracks": await self._tracks_json(user_id, tracks),
        })

    async def scrobbles(self, request):
        try:
            page = int(request.query.get("page","0"))
            if not 0 <= page <= 1000000:
                raise ValueError
        except ValueError:
            return error("Неверная страница")
        items, more = await self.db.scrobbles(request["user_id"], page)
        return web.json_response({"items":items, "more":more}, headers=NO_CACHE)

    async def remove_scrobbles(self, request):
        body = await self._json(request)
        try:
            count = await self.db.delete_scrobbles(request["user_id"], body.get("ids"))
        except ValueError as exc:
            return error(str(exc))
        return web.json_response({"removed":count})

    async def library(self, request: web.Request) -> web.Response:
        user_id = request["user_id"]
        if request.query.get("kind") == "favorites":
            tracks = await self.db.get_favorites(user_id)
        elif request.query.get("kind") == "cards":
            tracks = await self.db.get_card_tracks(user_id)
        else:
            tracks = await self.db.get_history(user_id)
        return web.json_response({"tracks": await self._tracks_json(user_id, tracks)})

    async def favorite(self, request: web.Request) -> web.Response:
        key = (await self._json(request)).get("key", "")
        if not await self.music.track(key):
            return error("Трек не найден", 404)
        return web.json_response({"favorite": await self.db.toggle_favorite(request["user_id"], key)})

    # playlists
    async def _own_playlist(self, request: web.Request) -> dict:
        playlist = await self.db.get_playlist(int(request.match_info["id"]))
        if not playlist or playlist["user_id"] != request["user_id"]:
            raise web.HTTPNotFound(text="playlist not found")
        return playlist

    async def _playlist_json(self, user_id: int, playlist: dict) -> dict:
        me = await self.bot.me()
        return {
            "id": playlist["id"],
            "title": playlist["title"],
            "covers": playlist["covers"],
            "own": playlist["user_id"] == user_id,
            "shareLink": f"https://t.me/{me.username}?start=pl_{playlist['share_code']}",
            "tracks": await self._tracks_json(user_id, playlist["tracks"]),
        }

    async def playlists(self, request: web.Request) -> web.Response:
        return web.json_response({"playlists": await self.db.list_playlists(request["user_id"])})

    async def create_playlist(self, request: web.Request) -> web.Response:
        body = await self._json(request)
        title = str(body.get("title") or "").strip() or "Новый плейлист"
        keys = [k for k in body.get("keys") or [] if isinstance(k, str)][:MAX_PLAYLIST]
        playlist_id = await self.db.create_playlist(request["user_id"], title, keys)
        return web.json_response(await self._playlist_json(request["user_id"], await self.db.get_playlist(playlist_id)))

    async def import_playlist(self, request: web.Request) -> web.Response:
        """A playlist or album from Spotify, YouTube, Deezer, SoundCloud or Bandcamp by its link."""
        url = str((await self._json(request)).get("url") or "")
        link = await self.music.parse(url)
        if not link or link[0].endswith("_track"):
            return error("Нужна ссылка на плейлист или альбом")
        try:
            title, tracks, _ = await self.music.open_link(*link)
        except Exception:
            log.exception("Import failed for %s", url)
            return error("Не получилось открыть ссылку. Проверь, что плейлист публичный", 502)
        if not tracks:
            return error("В плейлисте нет треков")
        playlist_id = await self.db.create_playlist(request["user_id"], title or "Плейлист",
                                                    [t.key for t in tracks[:MAX_PLAYLIST]])
        return web.json_response(await self._playlist_json(request["user_id"], await self.db.get_playlist(playlist_id)))

    async def playlist(self, request: web.Request) -> web.Response:
        return web.json_response(await self._playlist_json(request["user_id"], await self._own_playlist(request)))

    async def playlist_action(self, request: web.Request) -> web.Response:
        playlist = await self._own_playlist(request)
        body = await self._json(request)
        action = request.match_info["action"]
        if action == "add":
            keys = [k for k in body.get("keys") or [] if isinstance(k, str) and await self.db.get_track(k)]
            if len(playlist["tracks"]) + len(keys) > MAX_PLAYLIST:
                return error(f"В плейлисте может быть до {MAX_PLAYLIST} треков")
            added = await self.db.add_to_playlist(playlist["id"], keys)
            return web.json_response({"added": added})
        if action == "remove":
            await self.db.remove_from_playlist(playlist["id"], str(body.get("key")))
        elif action == "reorder":
            await self.db.reorder_playlist(playlist["id"], [k for k in body.get("keys") or [] if isinstance(k, str)])
        elif action == "rename":
            await self.db.rename_playlist(playlist["id"], str(body.get("title") or "").strip() or playlist["title"])
        elif action == "delete":
            await self.db.delete_playlist(playlist["id"])
            return web.json_response({"deleted": True})
        else:
            raise web.HTTPNotFound()
        return web.json_response(await self._playlist_json(request["user_id"], await self.db.get_playlist(playlist["id"])))

    async def shared_playlist(self, request: web.Request) -> web.Response:
        playlist = await self.db.get_playlist(share_code=request.match_info["code"])
        if not playlist:
            return error("Плейлист не найден или удалён", 404)
        return web.json_response(await self._playlist_json(request["user_id"], playlist))

    async def save_shared(self, request: web.Request) -> web.Response:
        playlist = await self.db.get_playlist(share_code=request.match_info["code"])
        if not playlist:
            return error("Плейлист не найден или удалён", 404)
        playlist_id = await self.db.create_playlist(request["user_id"], playlist["title"],
                                                    [t.key for t in playlist["tracks"]])
        return web.json_response(await self._playlist_json(request["user_id"], await self.db.get_playlist(playlist_id)))

    # downloads: the track is sent to the user's chat with the bot
    async def download(self, request: web.Request) -> web.Response:
        user_id = request["user_id"]
        body = await self._json(request)
        keys = body.get("keys") or [body.get("key")]
        active = [j for j in self._jobs.values() if j.user_id == user_id and j.state in ("queued", "running")]
        if len(active) + len(keys) > MAX_QUEUED:
            return error("Слишком много загрузок в очереди, подожди немного", 429)

        busy_keys = {j.track.key for j in active}
        created = []
        for key in keys[:MAX_QUEUED]:
            if not isinstance(key, str) or key in busy_keys:
                continue
            track = await self.music.track(key)
            if not track:
                log.warning("Download of unknown track %s requested by %s", key, user_id)
                continue
            created.append(self._start(Job(uuid.uuid4().hex[:12], user_id, track)))
        return web.json_response({"jobs": [j.json() for j in created]})

    def _start(self, job: Job) -> Job:
        self._jobs[job.id] = job
        task = asyncio.create_task(self._run(job))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job

    async def cut(self, request: web.Request) -> web.Response:
        """A piece of a track sent to the chat as a voice message, ringtone or video note."""
        if self._active_jobs(request["user_id"]) >= MAX_QUEUED:
            return error("Слишком много активных задач, дождись завершения текущих")
        body = await self._json(request)
        fmt = body.get("format")
        track = await self.music.track(str(body.get("key") or ""))
        if not track or fmt not in cutter.FORMATS:
            return error("Не понял, что вырезать")
        try:
            start, end = float(body.get("start", 0)), float(body.get("end", 0))
        except (TypeError, ValueError):
            return error("Неверные границы отрывка")
        if not (math.isfinite(start) and math.isfinite(end)):
            return error("Неверные границы отрывка")
        job = Job(uuid.uuid4().hex[:12], request["user_id"], track, kind="cut",
                  params={"start": start, "end": end, "fmt": fmt})
        return web.json_response({"jobs": [self._start(job).json()]})

    async def recognize(self, request: web.Request) -> web.Response:
        """Shazam for a recording made in the Mini App."""
        data = await request.content.read(8 * 1024 * 1024)
        if len(data) < 2000:
            return error("Запись слишком короткая")
        suffix = ".mp4" if "mp4" in (request.content_type or "") else ".ogg" if "ogg" in (request.content_type or "") else ".webm"
        try:
            found = await self.recognizer.recognize_bytes(data, suffix)
        except Exception:
            log.exception("Recognition failed")
            return error("Не получилось распознать, попробуй ещё раз", 502)
        if not found:
            return web.json_response({"recognized": None, "tracks": []})
        tracks = [found.track] if found.track else []
        try:
            more = await self.music.search("yt", f"{found.artist.split(',')[0]} {found.title}")
            tracks += [t for t in more[:10] if not found.track or t.key != found.track.key]
        except Exception:
            log.warning("No alternatives for %s", found.title, exc_info=True)
        return web.json_response({
            "recognized": {"title": found.title, "artist": found.artist, "cover": found.cover,
                           "album": found.album, "year": found.year},
            "tracks": await self._tracks_json(request["user_id"], tracks),
        })

    async def _run(self, job: Job) -> None:
        slots = self._user_slots.setdefault(job.user_id, asyncio.Semaphore(self.cfg.max_per_user))
        try:
            async with slots:
                job.state = "running"
                if job.kind == "anim":
                    try:
                        await animated.send_circle(self.bot, self.cfg, self.music, self.sharing, job.user_id,
                                                   job.track, job.params.get("position"), job.progress)
                        job.state = "done"
                    except DownloadError as e:
                        log.warning("Video note of %s for %s failed: %s", job.track.key, job.user_id, e)
                        job.progress.error = str(e)
                        job.state = "error"
                elif job.kind == "cut":
                    try:
                        await cutter.cut_and_send(self.bot, self.cfg, self.music, self.sharing, job.user_id,
                                                  job.track, progress=job.progress, **job.params)
                        job.state = "done"
                    except DownloadError as e:
                        log.warning("Cut of %s for %s failed: %s", job.track.key, job.user_id, e)
                        job.progress.error = str(e)
                        job.state = "error"
                else:
                    user = await self.db.get_user(job.user_id)
                    ok = await deliver(
                        self.bot, job.user_id, job.user_id, job.track,
                        music=self.music, db=self.db, quality=user["quality"],
                        show_progress=False, progress=job.progress,
                    )
                    job.state = "done" if ok else "error"
        except Exception:
            log.exception("Job %s failed", job.id)
            job.state = "error"
            job.progress.error = job.progress.error or "Не получилось отправить трек"
        job.finished = time.time()
        now = time.time()
        for job_id in [i for i, j in self._jobs.items() if j.finished and now - j.finished > JOB_TTL]:
            del self._jobs[job_id]

    async def jobs(self, request: web.Request) -> web.Response:
        user_id = request["user_id"]
        return web.json_response({"jobs": [j.json() for j in self._jobs.values() if j.user_id == user_id]})

    async def card_preview(self, request: web.Request) -> web.Response:
        """The «сейчас слушает» card in the chosen design, for the settings screen."""
        user_id = request["user_id"]
        theme = request.query.get("theme") if request.query.get("theme") in cards.THEMES else "spotify"
        if request.query.get("theme") == "xp" and request["user_id"] in self.cfg.admin_ids:
            theme = "xp"
        if request.query.get("theme","").startswith("amp"):
            if request.query["theme"] != request.get("amp"):
                raise web.HTTPForbidden()
            theme = request["amp"]
        style = self._query_style(request) if theme == "custom" else None
        style = cards.normalize_style(style) if style is not None else None
        history = await self.db.get_history(user_id, 1)
        track = history[0] if history else Track("yt", "", "Название трека", "Исполнитель", 207, album="Альбом")
        db_user = await self.db.get_user(user_id)
        user = User(id=user_id, is_bot=False, first_name=db_user.get("name") or "Ты", username=db_user.get("username"))

        async def render() -> bytes:
            return await self.sharing.render_card(user, track, theme, "сейчас слушает",
                                                  track.duration * 0.35 if track.duration else None, style,
                                                  second=request.query.get("variant") == "2")

        jpeg = await self._cached(request, render)
        return self._picture(request, jpeg, "no-cache")

    async def card_background(self, request: web.Request) -> web.Response:
        """The user's own picture for the «Своя» card background."""
        data = await request.content.read(MAX_BACKGROUND + 1)
        log.info("Card background from %s: %d bytes, %s", request["user_id"], len(data), request.content_type)
        if len(data) > MAX_BACKGROUND:
            return error("Картинка больше 10 МБ")
        try:
            await self.sharing.save_background(request["user_id"], data, request.query.get("variant") == "2")
        except Exception:
            log.warning("Bad card background from %s", request["user_id"], exc_info=True)
            return error("Не получилось открыть картинку, попробуй другую (JPG или PNG)")
        return web.json_response({"ok": True})

    def _query_style(self, request: web.Request) -> dict | None:
        """The editor's unsaved style, base64 JSON in ?style= (for the live preview)."""
        if not (encoded := request.query.get("style")):
            return None
        try:
            style = json.loads(base64.urlsafe_b64decode(encoded + "=="))
        except (ValueError, TypeError):
            return None
        if isinstance(style, dict) and str(style.get("theme","")).startswith("amp") and style["theme"] != request.get("amp"):
            raise web.HTTPForbidden()
        if isinstance(style, dict) and style.get("theme") == "xp" and request["user_id"] not in self.cfg.admin_ids:
            return None
        return style if isinstance(style, dict) else None

    async def _cached(self, request: web.Request, render) -> bytes:
        """A card picture drawn once per 5 minutes for the same query and the same saved settings:
        the cards tab asks for a dozen theme thumbnails at once."""
        user = await self.db.get_user(request["user_id"])
        background = self.sharing.background_path(request["user_id"], request.query.get("variant") == "2")
        key = (request.path, request["user_id"],
               tuple(sorted((k, v) for k, v in request.query.items() if k not in ("t", "v"))),
               tuple(user.get(c) for c in ("card_theme", "card_style", "card_lyrics", "second_card_style",
                                           "second_card_lyrics", "stat_style", "profile_style", "platform",
                                           "platform_name", "statsfm", "listenbrainz", "lastfm", "stat_source", "name")),
               self.sharing.icon_version(request["user_id"]),
               background.stat().st_mtime if background.exists() else 0)
        now = time.monotonic()
        if (hit := self._renders.get(key)) and now - hit[0] < (15 if request.query.get("kind") == "recent" else RENDER_TTL):
            self._renders.move_to_end(key)
            return hit[1]
        jpeg = await render()
        self._renders[key] = (now, jpeg)
        while len(self._renders) > MAX_RENDERS:
            self._renders.popitem(last=False)
        return jpeg

    @staticmethod
    def _shrink_jpeg(jpeg: bytes) -> bytes:
        from PIL import Image
        image = Image.open(io.BytesIO(jpeg))
        image.thumbnail((360, 450))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=82)
        return buf.getvalue()

    async def _picture_async(self, request: web.Request, jpeg: bytes, cache: str) -> web.Response:
        """?small=1: a 360 px wide copy, for theme thumbnails (resized off the event loop)."""
        if request.query.get("small"):
            jpeg = await asyncio.to_thread(self._shrink_jpeg, jpeg)
        return web.Response(body=jpeg, content_type="image/jpeg", headers={"Cache-Control": cache})

    @staticmethod
    def _picture(request: web.Request, jpeg: bytes, cache: str) -> web.Response:
        """Sync wrapper kept for callers that already hold final bytes."""
        if request.query.get("small"):
            jpeg = WebApp._shrink_jpeg(jpeg)
        return web.Response(body=jpeg, content_type="image/jpeg", headers={"Cache-Control": cache})

    async def platform_icon(self, request: web.Request) -> web.Response:
        """The icon of the user's own music app, for the badge on their cards."""
        data = await request.content.read(MAX_BACKGROUND + 1)
        if len(data) > MAX_BACKGROUND:
            return error("Картинка больше 10 МБ")
        try:
            await self.sharing.save_platform_icon(request["user_id"], data)
        except Exception:
            log.warning("Bad platform icon from %s", request["user_id"], exc_info=True)
            return error("Не получилось открыть картинку, попробуй другую (PNG или JPG)")
        await self.db.set_user(request["user_id"], platform=platforms.CUSTOM)
        return await self.me(request)

    async def platform_icon_picture(self, request: web.Request) -> web.Response:
        path = self.sharing.platform_icon_path(request["user_id"])
        if not path.exists():
            raise web.HTTPNotFound()
        return web.Response(body=path.read_bytes(), content_type="image/png", headers={"Cache-Control": "no-cache"})

    # avatars
    def _avatar_url(self, viewer: int, user_id: int) -> str:
        return f"/media/avatar/{user_id}?t={self._token(viewer)}"

    async def avatar(self, request: web.Request) -> web.Response:
        viewer, user_id = request["user_id"], int(request.match_info["id"])
        if viewer != user_id:
            raise web.HTTPForbidden()
        if request.query.get("friend"):
            try:
                link = int(request.query["friend"])
            except ValueError:
                raise web.HTTPNotFound()
            user_id = await self.sharing.friends.avatar_target(viewer, link)
            if not user_id:
                raise web.HTTPNotFound()
        data = await self.sharing.avatar(user_id)
        if not data:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    # statistics cards (stats.fm / ListenBrainz)
    async def _stat(self, request: web.Request, kind: str, range_: str, style: dict | None = None):
        db_user = await self.db.get_user(request["user_id"])
        return await self.sharing.stats.make(db_user, db_user.get("name") or "Я", kind, range_, style)

    async def friends_picture(self, request: web.Request) -> web.Response:
        try:
            page = int(request.query.get("page", "1"))
            jpeg = await self.sharing.friends.board.preview(request["user_id"], self._query_style(request), page)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        return await self._picture_async(request, jpeg, "private, no-store")

    async def stat_picture(self, request: web.Request) -> web.Response:
        async def render() -> bytes:
            card = await self._stat(request, request.query.get("kind", "month"), request.query.get("range", "month"),
                                    self._query_style(request))
            return card.jpeg

        try:
            jpeg = await self._cached(request, render)
        except NoData as e:
            raise web.HTTPNotFound(text=str(e))
        except Exception:
            log.warning("Stat picture failed for %s", request["user_id"], exc_info=True)
            raise web.HTTPBadGateway(text="Сервис статистики временно недоступен")
        return await self._picture_async(request, jpeg, "no-cache")

    async def stat_share(self, request: web.Request) -> web.Response:
        """A stats card to the chat with the bot ("send") or through Telegram's share sheet ("share")."""
        body = await self._json(request)
        user_id = request["user_id"]
        try:
            card = await self._stat(request, str(body.get("kind") or "month"), str(body.get("range") or "month"))
        except NoData as e:
            return error(str(e))
        except Exception:
            log.warning("Stat share failed for %s", user_id, exc_info=True)
            return error("Сервис статистики временно недоступен, попробуй позже", 502)
        if request.match_info["action"] == "send":
            await self.bot.send_photo(user_id, BufferedInputFile(card.jpeg, "stats.jpg"), caption=card.caption)
            return web.json_response({"ok": True})
        photo_id = await self.sharing.stash_photo(user_id, card.jpeg)
        prepared = await self.bot.save_prepared_inline_message(
            user_id=user_id,
            result=InlineQueryResultCachedPhoto(id=uuid.uuid4().hex, photo_file_id=photo_id, caption=card.caption),
            allow_user_chats=True, allow_bot_chats=True, allow_group_chats=True, allow_channel_chats=True,
        )
        return web.json_response({"id": prepared.id})

    # «сейчас слушаю»
    async def share_card(self, request: web.Request) -> web.Response:
        """Prepares the card post, so the app shares it with Telegram's share sheet without closing."""
        user = request["user"]
        db_user = await self.db.get_user(user.id)
        body = await self._json(request)
        if key := body.get("key"):
            track = await self.music.track(str(key))
            if not track:
                return error("Трек не найден", 404)
            try:
                position = float(body["position"]) if body.get("position") is not None else None
            except (TypeError, ValueError):
                position = None
            now = NowPlaying(track, body.get("playing", True) is not False, position)
        elif not (now := await self.sharing.listening(db_user)):
            return error("Сейчас ничего не играет: подключи stats.fm или ListenBrainz в настройках")

        from ..handlers import inline as inline_h

        caption = "сейчас слушает" if now.playing else "недавно слушал(а)"
        second = body.get("variant") == 2 and bool(db_user["second_enabled"])
        db_user = card_user(db_user, second)
        card_id = await self.sharing.card_file(user, now.track, db_user["card_theme"], caption, now.position,
                                               second=second)
        attach = inline_h.ATTACH_OFF if now.track.source == "lf" else int(db_user["card_attach"])
        link_btn = bool(db_user.get("card_link"))
        audio_id = None
        card_token = None
        if attach == inline_h.ATTACH_AUTO:
            try:
                audio_id = await asyncio.wait_for(
                    safe_upload(self.sharing.audio_file(now.track, db_user["quality"], user.id)), timeout=45)
            except TimeoutError:
                log.warning("Card audio for %s is not ready in time, sharing the card alone", now.track.key)
        elif attach == inline_h.ATTACH_BUTTON:
            if not second:
                self.sharing.card_posts[(user.id, now.track.key)] = card_id
            inline_h._remember_inline(now.track.key, user.id, db_user["quality"])
            card_token = inline_h._issue_card_token(user.id, now.track.key, card_id, db_user["quality"], second)
        reply_markup = inline_h._card_kb(
            now.track, load_button=(attach == inline_h.ATTACH_BUTTON), link_button=link_btn,
            link_source=db_user.get("card_link_source"), card_token=card_token,
        )
        log.info("Card of %s prepared for %s, audio %s", now.track.key, user.id,
                 "attached" if audio_id else "button" if attach == inline_h.ATTACH_BUTTON else "off" if not attach else "missing")
        result = (
            InlineQueryResultCachedPhoto(
                id=uuid.uuid4().hex,
                photo_file_id=card_id,
                title=f"🎧 {now.track.full_title}",
                reply_markup=reply_markup,
            )
            if attach == inline_h.ATTACH_OFF
            else InlineQueryResultArticle(
                id=uuid.uuid4().hex,
                title=f"🎧 {now.track.full_title}",
                input_message_content=InputRichMessageContent(rich_message=rich_post(card_id, audio_id)),
                reply_markup=reply_markup,
            )
        )
        prepared = await self.bot.save_prepared_inline_message(
            user_id=user.id,
            result=result,
            allow_user_chats=True, allow_bot_chats=True, allow_group_chats=True, allow_channel_chats=True,
        )
        return web.json_response({"id": prepared.id, "key": now.track.key if audio_id else None})

    async def card_sent(self, request: web.Request) -> web.Response:
        """The share sheet reports the card went out: its track goes to the «Карточки» list."""
        key = str((await self._json(request)).get("key") or "")
        if key and await self.db.get_track(key):
            await self.db.add_card_track(request["user_id"], key)
        return web.json_response({"ok": True})

    # an iPhone Shortcut sends the current song here: a personal link, no Telegram login on the phone
    async def push_now(self, request: web.Request) -> web.Response:
        user = await self.db.user_by_push_token(request.match_info["token"])
        if not user or user.get("banned"):
            return web.Response(status=404, text="Ссылка устарела: возьми новую в мини-аппе")
        values = dict(request.query)
        if request.can_read_body:
            try:
                body = await request.json() if request.content_type == "application/json" else dict(await request.post())
                if isinstance(body, dict):
                    values.update(body)
            except ValueError:
                pass
        values = {k.lower(): v for k, v in values.items()}

        def text(*keys: str) -> str:
            for key in keys:
                if value := str(values.get(key) or "").strip():
                    return value[:200]
            return ""

        def seconds(value) -> int | None:
            # Shortcuts may send 207, 207.5, "3:27" or "207 sec"
            if isinstance(value, (int, float)):
                return int(value)
            parts = re.findall(r"\d+(?:[.,]\d+)?", str(value or ""))
            if not parts:
                return None
            if ":" in str(value):
                total = 0
                for part in parts[:3]:
                    total = total * 60 + int(float(part.replace(",", ".")))
                return total
            return int(float(parts[0].replace(",", ".")))

        if str(values.get("stop", "")).lower() in ("1", "true", "yes") \
                or str(values.get("playing", "")).lower() in ("false", "0"):
            await self.sharing.stop_now(user["id"])
            return web.Response(text="Остановлено")
        title = text("title", "name", "название")
        if not title:
            return web.Response(status=400, text="Сейчас ничего не играет")
        pushed = {"title": title, "artist": text("artist", "исполнитель"), "album": text("album", "альбом") or None,
                  "duration": seconds(values.get("duration") or values.get("длительность")) or 0,
                  "position": seconds(values.get("position")) if values.get("position") not in (None, "") else None,
                  "ts": int(time.time())}
        position = pushed.pop("position")
        pushed.pop("ts")
        await self.sharing.push_now(user["id"], pushed, position)
        log.info("Now playing pushed by %s", user["id"])
        return web.Response(text=f"Готово: {pushed['artist']} — {title}".replace(":  — ", ": "))

    async def now_json(self, request: web.Request) -> web.Response:
        """What the user listens to now, for the PC scrobbler: it shows it in Discord."""
        user = await self.db.user_by_push_token(request.match_info["token"])
        if not user or user.get("banned"):
            return web.json_response({"error": "bad token"}, status=404)
        out = {"discordApp": self.cfg.discord_app_id, "bot": (await self.bot.me()).username, "playing": False}
        if now := await self.sharing.listening(user):
            t = now.track
            out.update(playing=now.playing, title=t.title, artist=t.artist, album=t.album, cover=t.cover,
                       duration=t.duration, position=now.position)
        return web.json_response(out, headers=NO_CACHE)

    async def listenbrainz_api(self, request: web.Request) -> web.Response:
        """The two calls scrobbler apps make to a ListenBrainz server: validate-token and submit-listens.
        «playing_now» becomes what's playing; «single» and «import» count as listens. «paused» is ours."""
        tail = request.match_info["tail"].strip("/")
        auth = request.headers.get("Authorization", "")
        token = (auth.split(" ", 1)[1] if " " in auth else auth).strip() or request.query.get("token", "")
        user = await self.db.user_by_push_token(token) if token else None
        if user and user.get("banned"):
            user = None
        if tail.endswith("validate-token"):
            if not user:
                return web.json_response({"code": 200, "message": "Token invalid.", "valid": False})
            return web.json_response({"code": 200, "message": "Token valid.", "valid": True,
                                      "user_name": f"hidemusic-{user['id']}"})
        if not tail.endswith("submit-listens") or request.method != "POST":
            return web.json_response({"code": 404, "error": "Not found"}, status=404)
        if not user:
            return web.json_response({"code": 401, "error": "Invalid authorization token."}, status=401)
        try:
            body = json.loads(await request.text())
            kind, listens = body["listen_type"], body.get("payload") or []
            if kind not in ("playing_now", "single", "import", "paused") or not isinstance(listens, list):
                raise ValueError
            if any(not isinstance(item, dict) for item in listens):
                raise ValueError
        except Exception:
            return web.json_response({"code": 400, "error": "Bad listen"}, status=400)

        def song(listen: dict) -> dict | None:
            meta = listen.get("track_metadata") or {}
            if not isinstance(meta, dict):
                return None
            info = meta.get("additional_info") or {}
            if not isinstance(info, dict):
                return None
            title = str(meta.get("track_name") or "").strip()[:200]
            if not title:
                return None
            try:
                duration = max(0, int(float(info.get("duration") or float(info.get("duration_ms") or 0) / 1000)))
            except (TypeError, ValueError, OverflowError):
                duration = 0
            service = body.get("service") or info.get("music_service_name") or info.get("music_service")
            extra = {}
            if isinstance(service,str) and service.casefold() in ("soundcloud","soundcloud.com","vk","vk music","vk.com"):
                extra["platform"] = "SoundCloud" if "soundcloud" in service.lower() else "VK"
            elif service in ("YouTube", "YouTube Music", "Apple Music", "Spotify", "Яндекс Музыка", "Deezer", "Amazon Music"):
                extra["platform"] = service
            cover = body.get("cover")
            if extra.get("platform") == "SoundCloud" and isinstance(cover,str) and re.fullmatch(r"https://i1\.sndcdn\.com/[a-zA-Z0-9._/-]{1,350}",cover):
                extra["cover"] = cover
            return {**extra,"title": title, "artist": str(meta.get("artist_name") or "").strip()[:200],
                    "album": str(meta.get("release_name") or "").strip()[:200] or None, "duration": duration,
                    "position": info.get("position")}

        player_art = None
        if kind in ("playing_now", "single") and len(listens)==1 and body.get("artId") and song(listens[0]):
            try:
                player_art = await asyncio.to_thread(self._player_art, user["id"], body)
            except Exception:
                log.debug("Player cover rejected", exc_info=True)
        device = str(body.get("device") or "")[:64]
        if kind == "paused":
            await self.sharing.stop_now(user["id"], device)
        elif kind == "playing_now":
            if listens and (now := song(listens[0])):
                if player_art:
                    now["cover"] = player_art
                now = Sharing.clean_metadata(now,user.get("platform"))
                if device:
                    now["device"] = device
                position = now.pop("position")
                if not isinstance(position, (int, float)) or not math.isfinite(position) or position < 0:
                    position = None
                await self.sharing.push_now(user["id"], now, position)
                if (user.get("card_lyrics") or user.get("second_card_lyrics")) and now["artist"]:
                    self._spawn(self.sharing.lyrics.for_track(
                        now["artist"], now["title"], now["album"], now["duration"], position))
        else:
            month_ago = time.time() - 30 * 86400
            saved = 0
            for listen in listens[-50:]:
                at = listen.get("listened_at")
                if not isinstance(at, (int, float)) or not math.isfinite(at) or at < month_ago or at > time.time() + 600 or not (heard := song(listen)):
                    continue
                if player_art:
                    heard["cover"] = player_art
                await self.sharing.scrobble(user["id"], Sharing.clean_metadata(heard,user.get("platform")), int(at))
                saved += 1
            if kind == "single" and not saved:
                return web.json_response({"error": "Invalid listen"}, status=400)
            return web.json_response({"status": "ok", "saved": saved})
        return web.json_response({"status": "ok", "artSaved": bool(player_art)})

    def _player_art(self, uid, body):
        from PIL import Image
        digest = body.get("artId")
        if not (self.cfg.webapp_url and isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)):
            return None
        secret = self.cfg.bot_token.encode()
        def token(value):
            return hmac.new(secret, value.encode(), hashlib.sha256).hexdigest()
        owner = token(f"player:{uid}")[:24]
        key = token(f"art:{uid}:{digest}")
        folder = self.cfg.data_dir / "player-art" / owner
        path = folder / (key + ".jpg")
        if not path.is_file():
            data = body.get("artJpeg")
            if not isinstance(data, str) or not 0 < len(data) <= 320000:
                return None
            raw = base64.b64decode(data, validate=True)
            if hashlib.sha256(raw).hexdigest() != digest:
                return None
            with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
                if max(image.size) > 512 or min(image.size) < 16:
                    return None
                clean = image.convert("RGB")
                clean.info.clear()
                folder.mkdir(parents=True, exist_ok=True)
                temp = folder / (uuid.uuid4().hex + ".tmp")
                try:
                    clean.save(temp, "JPEG", quality=90)
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
            # Bound disk usage per user. History falls back to the catalog after eviction.
            files = sorted(folder.glob("*.jpg"), key=lambda f:f.stat().st_mtime)
            for stale in files[:-256]:
                stale.unlink(missing_ok=True)
        return self.cfg.webapp_url.rstrip("/") + f"/player-art/{owner}/{key}.jpg"

    async def player_art(self, request):
        owner, file = request.match_info["owner"], request.match_info["file"]
        if not re.fullmatch("[a-f0-9]{24}",owner) or not re.fullmatch(r"[a-f0-9]{64}\.jpg",file):
            raise web.HTTPNotFound()
        path = self.cfg.data_dir / "player-art" / owner / file
        if not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path,headers={"Cache-Control":"public, max-age=86400","X-Content-Type-Options":"nosniff"})

    async def download_file(self, request: web.Request) -> web.Response:
        """Files for users that don't belong in the image: the PC scrobbler."""
        folder = (self.cfg.data_dir / "downloads").resolve()
        path = (folder / request.match_info["name"]).resolve()
        if path.parent != folder or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Content-Disposition": f'attachment; filename="{path.name}"'})

    # the free layout editor: the card's values, so the canvas in the app shows what will be drawn
    async def card_data(self, request: web.Request) -> web.Response:
        uid = request["user_id"]
        user = await self.db.get_user(uid)
        target = request.query.get("target", "now")
        avatar = self._avatar_url(uid, uid)
        name = user.get("name") or "Я"
        badge = await self.sharing.badge(user)
        badge_json = None
        if badge:
            code = user.get("platform")
            icon = (f"/static/platforms/{code}.png" if platforms.has_icon(code or "") else
                    f"/media/platform.png?t={self._token(uid)}" if code == platforms.CUSTOM and badge.icon else None)
            badge_json = {"name": badge.name, "color": "#%02x%02x%02x" % badge.color, "icon": icon}
        second = target == "now" and request.query.get("variant") == "2"
        background = await self.sharing.background(uid, second)

        def row(title, subtitle="", value="", picture=None):
            return {"title": title, "subtitle": subtitle, "value": value, "picture": picture}

        if target == "now":
            style = cards.normalize_style(self._query_style(request) or await self.sharing.card_style(uid, second))
            history = await self.db.get_history(uid, 1)
            track = history[0] if history else Track("yt", "", "Название трека", "Исполнитель", 207, album="Альбом")
            size, palette, light = cards.custom_palette(style, await self.sharing.fetch(track.cover), background)
            elapsed = int(track.duration * 0.35) if track.duration else 0
            body = {
                "fields": {"title": track.title, "artist": track.artist, "album": track.album or "", "name": name,
                           "caption": style["caption"] or "сейчас слушает"},
                "images": {"cover": track.cover, "avatar": avatar},
                "lists": {},
                "progress": {"value": 0.35, "elapsed": fmt_duration(max(elapsed, 1)), "total": fmt_duration(track.duration)}
                if track.duration else None,
                "defaults": layout.default_now(size),
            }
        else:
            style = poster.normalize(self._query_style(request) or self.sharing.saved_style(
                user, {"stat": "stat_style", "friends": "friends_style"}.get(target, "profile_style")))
            first = None
            if target == "friends":
                _, slots, pages = await self.sharing.friends.board.snapshot(uid, style)
                slots = slots[:friendboard.SIZE]
                first = next((s.song.cover for s in slots if s.cover), None)
                body = {"fields": friendboard.fields(slots, 1, pages, style, name),
                        "lists": {"list": list(friendboard.list_rows(slots, style, urls=True))},
                        "defaults": layout.default_poster("friends")}
            elif target == "profile":
                data = await profile.build(self.db, uid, self.sharing.stats)
                repeat = data.on_repeat
                first = repeat[0].cover if repeat else None
                body = {
                    "fields": {"name": style["title"] or data.name, "username": f"@{data.username}" if data.username else "",
                               "number": data.metric[0],
                               "numberLabel": data.metric[1],
                               "summary": f"{data.tracks_month} {plural(data.tracks_month, ('трек', 'трека', 'треков'))} за месяц"
                                          f" · {data.playlists} {plural(data.playlists, ('плейлист', 'плейлиста', 'плейлистов'))}"},
                    "lists": {"list": [row(a) for a, _ in data.artists[:5]],
                              "list2": [row(repeat[0].title, repeat[0].artist, f"×{repeat[1]}", first)] if repeat else []},
                    "defaults": layout.default_poster("profile"),
                }
            else:
                kind = request.query.get("kind", "month")
                range_ = request.query.get("range", "month")
                try:
                    if kind == "recent":
                        recent = await self.sharing.stats._recent_listens(user)
                        rows = [row(r.title, r.artist, "", r.cover) for r in recent]
                        heading, subtitle = "Недавно слушал(а)", "последние треки"
                    else:
                        label, days = statcards.RANGES.get(range_, statcards.RANGES["month"])
                        period = await self.sharing.stats.period(user, 30 if kind == "month" else days)
                        if kind == "month":
                            first = period.tracks[0][0].cover if period.tracks else None
                            body = {
                                "fields": {"name": name, "subtitle": style["title"] or wrapped.period_label(),
                                           **wrapped.totals(period)},
                                "lists": {"list": [row(a[0], value=wrapped.play_count(a[1])) for a in period.artists[:5]],
                                          "list2": [row(t.title, t.artist, wrapped.play_count(n), t.cover) for t, n in period.tracks[:5]]},
                                "defaults": layout.default_poster("month"),
                            }
                        else:
                            if kind == "artists":
                                rows = [row(a[0], a[3], statcards._streams(a[1]), a[2]) for a in period.artists[:5]]
                            else:
                                rows = [row(t.title, t.artist, statcards._streams(n), t.cover) for t, n in period.tracks[:5]]
                            heading, subtitle = ("Топ артистов" if kind == "artists" else "Топ треков"), label
                except statcards.NoData as e:
                    return error(str(e))
                if kind != "month":
                    first = rows[0]["picture"] if rows else None
                    body = {"fields": {"name": name, "subtitle": subtitle, "heading": style["title"] or heading},
                            "lists": {"list": rows}, "defaults": layout.default_poster("list")}
            body["fields"]["footer"] = style["footer"]
            body["images"] = {"avatar": avatar, "cover": first}
            body["progress"] = None
            p = poster.Poster(style, await self.sharing.fetch(first), background)
            size, light = (poster.W, poster.H), p.light
            palette = {"title": p.title, "body": p.body, "muted": p.muted, "accent": p.accent,
                       **dict(zip(("cover", "cover2"), poster.cover_colors(p.picture)))}
        return web.json_response({**body, "size": list(size), "light": light, "palette": layout.palette_hex(palette),
                                  "badge": badge_json, "stickers": layout.stickers()})

    # profile
    async def profile(self, request: web.Request) -> web.Response:
        user_id = request["user_id"]
        data = await profile.build(self.db, user_id, self.sharing.stats)
        favorites = await self.db.favorite_keys(user_id)
        return web.json_response({
            "name": data.name,
            "username": data.username,
            "avatar": self._avatar_url(user_id, user_id),
            "minutesMonth": data.minutes_month,
            "playsMonth": data.plays_month,
            "minutesTotal": data.minutes_total,
            "tracksTotal": data.tracks_total,
            "playlists": data.playlists,
            "onRepeat": {"track": track_json(data.on_repeat[0], favorites), "plays": data.on_repeat[1]}
            if data.on_repeat else None,
            "artists": [{"name": name, "plays": plays} for name, plays in data.artists],
            "tracks": [{**track_json(t, favorites), "plays": n} for t, n in data.tracks],
        })

    async def profile_picture(self, request: web.Request) -> web.Response:
        me = await self.bot.me()
        jpeg = await self._cached(request, lambda: profile.picture(
            self.db, self.sharing, request["user_id"], me.username, self._query_style(request)))
        return self._picture(request, jpeg, "no-cache")

    async def share_profile(self, request: web.Request) -> web.Response:
        """The profile card through Telegram's share sheet (the app stays open)."""
        user_id = request["user_id"]
        me = await self.bot.me()
        jpeg = await profile.picture(self.db, self.sharing, user_id, me.username)
        photo_id = await self.sharing.stash_photo(user_id, jpeg)
        prepared = await self.bot.save_prepared_inline_message(
            user_id=user_id,
            result=InlineQueryResultCachedPhoto(
                id=uuid.uuid4().hex, photo_file_id=photo_id,
                caption=f"🎧 Мой музыкальный профиль · @{me.username}",
            ),
            allow_user_chats=True, allow_bot_chats=True, allow_group_chats=True, allow_channel_chats=True,
        )
        return web.json_response({"id": prepared.id})

    # animated card
    async def animated_card(self, request: web.Request) -> web.Response:
        if self._active_jobs(request["user_id"]) >= MAX_QUEUED:
            return error("Слишком много активных задач, дождись завершения текущих")
        body = await self._json(request)
        track = await self.music.track(str(body.get("key") or ""))
        if not track:
            return error("Трек не найден", 404)
        try:
            position = float(body["position"]) if body.get("position") is not None else None
        except (TypeError, ValueError):
            position = None
        if position is not None and not math.isfinite(position):
            position = None
        job = Job(uuid.uuid4().hex[:12], request["user_id"], track, kind="anim", params={"position": position})
        return web.json_response({"jobs": [self._start(job).json()]})

    async def daily_now(self, request: web.Request) -> web.Response:
        webapp = self.cfg.webapp_url or f"{request.scheme}://{request.host}"
        if not await daily.send_mix(self.bot, self.db, self.music, request["user_id"], webapp):
            return error("Для подборки пока мало данных: послушай хотя бы несколько треков")
        return web.json_response({"ok": True})

    # admin panel API
    def _require_admin(self, request: web.Request) -> None:
        if request["user_id"] not in self.cfg.admin_ids:
            raise web.HTTPForbidden(text="admin only")

    async def admin_stats(self, request: web.Request) -> web.Response:
        self._require_admin(request)
        s = await self.db.stats(top_limit=10)
        return web.json_response({
            "users": s["users"],
            "newDay": s["new_day"],
            "newWeek": s["new_week"],
            "activeDay": s["active_day"],
            "activeWeek": s["active_week"],
            "banned": s["banned"],
            "downloads": s["downloads"],
            "cardsSent": s["cards_sent"],
            "listensDay": s["listens_day"],
            "listensWeek": s["listens_week"],
            "files": s["files"],
            "playlists": s["playlists"],
            "linkedStatsfm": s["linked_statsfm"],
            "linkedLb": s["linked_lb"],
            "linkedPush": s["linked_push"],
            "dbBytes": s["db_bytes"],
            "uptime": int(time.time() - self.started_at),
            "activeDownloads": sum(self.music.busy.values()),
            "sources": [SOURCES[c][0] for c in self.music.enabled_sources()],
            "top": [{"title": t.full_title, "plays": n} for t, n in s["top"]],
        })

    async def admin_users(self, request: web.Request) -> web.Response:
        self._require_admin(request)
        q = request.query.get("q", "").strip()
        try:
            page = max(0, int(request.query.get("page", "0")))
        except ValueError:
            page = 0
        limit = 20
        rows, total = await self.db.admin_users(q, limit=limit, offset=page * limit)
        return web.json_response({
            "total": total,
            "page": page,
            "pages": max(1, (total + limit - 1) // limit),
            "users": [
                {
                    "id": u["id"],
                    "name": u.get("name") or "",
                    "username": u.get("username") or "",
                    "downloads": u.get("downloads") or 0,
                    "banned": bool(u.get("banned")),
                    "lastSeen": u.get("last_seen"),
                    "statsfm": u.get("statsfm") or "",
                    "listenbrainz": u.get("listenbrainz") or "",
                    "platform": u.get("platform") or "",
                    "scrobbler": bool(u.get("push_token")),
                }
                for u in rows
            ],
        })

    async def admin_ban(self, request: web.Request) -> web.Response:
        self._require_admin(request)
        body = await self._json(request)
        try:
            uid = int(body.get("userId"))
        except (TypeError, ValueError):
            return error("Неверный userId")
        banned = bool(body.get("banned"))
        if uid == request["user_id"] and banned:
            return error("Себя забанить нельзя")
        if not await self.db.get_user_if_exists(uid):
            return error("Пользователь не найден", 404)
        await self.db.set_user(uid, banned=int(banned))
        if self.users:
            await self.users.refresh_bans()
        return web.json_response({"ok": True, "userId": uid, "banned": banned})

    async def admin_clear_cache(self, request: web.Request) -> web.Response:
        self._require_admin(request)
        removed = await self.db.clear_files_cache()
        return web.json_response({"ok": True, "removed": removed})

    async def admin_broadcast(self, request: web.Request) -> web.Response:
        self._require_admin(request)
        body = await self._json(request)
        text = str(body.get("text") or "").strip()
        if not text:
            return error("Напиши текст рассылки")
        admin_id = request["user_id"]
        user_ids = await self.db.all_user_ids()

        async def _send_all() -> None:
            from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
            sent = blocked = failed = 0
            for uid in user_ids:
                while True:
                    try:
                        await self.bot.send_message(uid, text)
                        sent += 1
                    except TelegramRetryAfter as e:
                        await asyncio.sleep(e.retry_after)
                        continue
                    except TelegramForbiddenError:
                        blocked += 1
                    except Exception:
                        failed += 1
                    break
                await asyncio.sleep(0.05)
            with suppress(Exception):
                await self.bot.send_message(
                    admin_id,
                    f"📣 Рассылка завершена: доставлено <b>{sent}</b>, заблокировали <b>{blocked}</b>, ошибок <b>{failed}</b>",
                )

        self._spawn(_send_all())
        return web.json_response({"ok": True, "queued": len(user_ids)})
