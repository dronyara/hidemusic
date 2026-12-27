"""Public music bookmarks and mutual Telegram friendships."""
import asyncio
import json
import logging
from html import escape
import re
import secrets
import time
from collections import OrderedDict
from urllib.parse import unquote, urlsplit

from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .nowplaying import Listening
from .friendboard import FriendBoard

log = logging.getLogger(__name__)

MUSIC = {"statsfm": "stats.fm", "listenbrainz": "ListenBrainz"}
SERVICES = {**MUSIC, "telegram": "Telegram"}
HOSTS = {"t.me": "telegram", "telegram.me": "telegram", "stats.fm": "statsfm", "listenbrainz.org": "listenbrainz"}


def nickname(value):
    if not isinstance(value, str) or len(value.strip()) > 32:
        raise ValueError("Ник должен быть не длиннее 32 символов")
    return " ".join(value.split()) or None


def parse_profile(value):
    if not isinstance(value, str):
        raise ValueError("Введи ник или ссылку на профиль")
    value = value.strip()
    service = None
    if "/" in value:
        url = urlsplit(value if "://" in value else "https://" + value)
        service = HOSTS.get((url.hostname or "").removeprefix("www."))
        path = url.path.strip("/").split("/")
        if not service or not (len(path) == 2 and path[0] == "user" or len(path) == 1 and service in ("statsfm", "telegram")):
            raise ValueError("Нужна ссылка на профиль Telegram, stats.fm или ListenBrainz")
        value = unquote(path[-1])
    name = value.removeprefix("@")
    if not re.fullmatch(r"[\w.-]{1,64}", name) or ".." in name or name == ".":
        raise ValueError("Проверь ник или вставь ссылку на профиль")
    return service, name


class Friends:
    def __init__(self, sharing):
        self.sharing = sharing
        self.board = FriendBoard(self)
        self.snapshots = OrderedDict()
        self.slots = asyncio.Semaphore(8)

    async def _telegram_user(self, uid, name):
        if name.isascii() and name.isdecimal() and len(name) <= 16:
            field, value = "id", int(name)
        elif re.fullmatch(r"[a-zA-Z0-9_]{1,32}", name):
            field, value = "username COLLATE NOCASE", name
        else:
            return None
        rows = await self.sharing.db.conn.execute_fetchall(
            f"SELECT id,username,name FROM users WHERE {field}=? AND banned=0 AND id>0 "
            "ORDER BY last_seen DESC LIMIT 1", (value,))
        return rows[0] if rows and rows[0]["id"] != uid else None

    @staticmethod
    def _identity(row):
        return dict(service="telegram", name=row["username"] or row["name"] or "Пользователь",
                    display=row["name"] or "", username=row["username"] or "")

    async def _list(self, uid):
        conn = self.sharing.db.conn
        rows = await conn.execute_fetchall(
            "SELECT id,service,name,nickname AS display FROM music_friends WHERE owner=? ORDER BY id DESC", (uid,))
        profiles = [dict(row) for row in rows]
        links = await conn.execute_fetchall(
            "SELECT f.id,f.sender,f.accepted,u.username,u.name FROM telegram_friends f "
            "JOIN users u ON u.id=CASE WHEN f.sender=? THEN f.recipient ELSE f.sender END "
            "WHERE (f.sender=? OR f.recipient=?) AND u.banned=0 ORDER BY f.id DESC", (uid, uid, uid))
        pending, accepted = [], []
        for row in links:
            # Negative IDs keep the two lists distinct without exposing Telegram IDs.
            item = dict(self._identity(row), id=-row["id"])
            if row["accepted"]:
                accepted.append(item)
            else:
                pending.append(dict(item, incoming=row["sender"] != uid))
        return dict(profiles=accepted + profiles, pending=pending)

    async def profiles(self, uid):
        return (await self._list(uid))["profiles"]

    async def avatar_target(self, uid, link):
        rows = await self.sharing.db.conn.execute_fetchall(
            "SELECT u.id FROM telegram_friends f JOIN users u "
            "ON u.id=CASE WHEN f.sender=? THEN f.recipient ELSE f.sender END "
            "WHERE f.id=? AND (f.sender=? OR f.recipient=?) AND u.banned=0",
            (uid, link, uid, uid))
        return rows[0][0] if rows else None

    async def _telegram_songs(self, uid, profile, history):
        rows = await self.sharing.db.conn.execute_fetchall(
            "SELECT u.* FROM telegram_friends f JOIN users u "
            "ON u.id=CASE WHEN f.sender=? THEN f.recipient ELSE f.sender END "
            "WHERE f.id=? AND f.accepted=1 AND (f.sender=? OR f.recipient=?) AND u.banned=0",
            (uid, -profile["id"], uid, uid))
        if not rows:
            raise ValueError("Нет доступа к прослушиваниям")
        return await self._user_songs(dict(rows[0]), history)

    async def _user_songs(self, user, history, *, listening=None):
        songs = []
        try:
            if listening is not None:
                now = await asyncio.shield(listening)
            else:
                async with asyncio.timeout(8):
                    now = await self.sharing.listening(user)
        except TimeoutError:
            now = await self.sharing.last_local(await self.sharing.db.get_user(user["id"]))
        if now:
            t = now.track
            platform = getattr(now, "platform", "")
            if platform == "stats.fm" and not user.get("platform"):
                platform = "Spotify"
            if user.get("platform"):
                badge = await self.sharing.badge(user)
                platform = badge.name if badge else platform
            songs.append(Listening(t.title, t.artist, t.album, t.cover, now.playing,
                                   now.position, t.duration, t.id if t.source == "sp" else None,
                                   played_at=getattr(now, "played_at", 0), platform=platform))
        if not history:
            return songs
        if history:
            for service in MUSIC:
                if user.get(service):
                    try:
                        async with asyncio.timeout(4):
                            songs.extend(await getattr(self.sharing, service).recent(user[service], 6))
                    except Exception:
                        continue
                    if len(songs) > 1:
                        break
        if history or not songs or not songs[0].playing:
            recent = await self.sharing.db.conn.execute_fetchall(
                "SELECT t.title,t.artist,t.album,t.cover,t.duration,l.ts FROM listens l "
                "JOIN tracks t ON l.key=t.key WHERE l.user_id=? AND t.source='lf' "
                "ORDER BY l.ts DESC,l.rowid DESC LIMIT 12", (user["id"],))
            songs.extend(Listening(r["title"], r["artist"], r["album"], r["cover"], False,
                                   duration=r["duration"], played_at=r["ts"], platform="HideMusic") for r in recent)
        songs.sort(key=lambda s: (s.playing, s.played_at), reverse=True)
        if history:
            # Downloads belong in the expanded history, never in the current song slot.
            downloads = await self.sharing.db.conn.execute_fetchall(
                "SELECT t.title,t.artist,t.album,t.cover,t.duration FROM listens l "
                "JOIN tracks t ON l.key=t.key WHERE l.user_id=? AND t.source!='lf' "
                "ORDER BY l.ts DESC,l.rowid DESC LIMIT 6", (user["id"],))
            songs.extend(Listening(r["title"], r["artist"], r["album"], r["cover"], False,
                                   duration=r["duration"]) for r in downloads)
        return songs[:1] if not history else songs

    async def check(self, service, name):
        provider = getattr(self.sharing, service)
        async with self.slots, asyncio.timeout(6):
            if service == "statsfm":
                profile = await provider.profile(name)
                if not profile:
                    return "Профиль не найден на stats.fm"
                if (profile.get("privacySettings") or {}).get("currentlyPlaying") is False:
                    return "Профиль скрыл прослушивания на stats.fm"
                return None
            return await provider.check(name)

    async def songs(self, uid, profile, history=False):
        if profile["service"] == "telegram":
            tracks = await self._telegram_songs(uid, profile, history)
            if profile not in await self.profiles(uid):
                raise ValueError("Доступ к профилю изменился")
        else:
            tracks = await self._music_songs(profile, history)
        return self._snapshots(uid, profile, tracks)

    async def _music_songs(self, profile, history):
        service, name = profile["service"], profile["name"]
        provider = getattr(self.sharing, service)
        async with self.slots, asyncio.timeout(8):
            if service == "statsfm":
                info = await provider.profile(name)
                if not info or (info.get("privacySettings") or {}).get("currentlyPlaying") is False:
                    raise ValueError("Прослушивания скрыты")
                if (info.get("privacySettings") or {}).get("recentlyPlayed") is False:
                    history = False
            now = await provider.listening(name)
            tracks = [now] if now and now.title else []
            if history:
                try:
                    async with asyncio.timeout(4):
                        tracks.extend(await provider.recent(name, 6))
                except Exception:
                    if not tracks:
                        raise
        return tracks

    def _snapshots(self, uid, profile, tracks):
        found = []
        seen = set()
        for song in tracks:
            if not song.title or (song.title, song.artist) in seen:
                continue
            seen.add((song.title, song.artist))
            token = secrets.token_urlsafe(10)
            self.snapshots[token] = (time.monotonic(), uid, profile, song)
            while len(self.snapshots) > 1024:
                self.snapshots.popitem(last=False)
            found.append(dict(title=song.title, artist=song.artist, playing=song.playing,
                              cover=song.cover, token=token))
        return found[:6]

    async def resolve(self, uid, token):
        snap = self.snapshots.get(token)
        if not snap or snap[1] != uid or time.monotonic() - snap[0] > 600:
            return None
        if snap[2].get("id") != 0 and snap[2] not in await self.profiles(uid):
            return None
        return snap[2], snap[3]

    async def _notify(self, bot, uid, recipient, key):
        sender = await self.sharing.db.get_user(uid)
        name = escape(sender.get("name") or sender.get("username") or "Пользователь")
        if sender.get("username"):
            name += " (@" + escape(sender["username"]) + ")"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Принять", callback_data=f"friend:accept:{key}"),
            InlineKeyboardButton(text="Отклонить", callback_data=f"friend:decline:{key}"),
        ]])
        try:
            await bot.send_message(
                recipient, f"👋 <b>Заявка в друзья</b>\n\n{name} хочет добавить тебя в друзья.\n"
                "Вы сможете видеть и отправлять текущие и недавние треки друг друга, включая скачанные в боте.",
                reply_markup=keyboard, request_timeout=5)
        except (TelegramAPIError, TimeoutError):
            log.info("Could not deliver friend request %d", key)
            return False
        return True

    async def request(self, uid, body, *, bot=None):
        action = body.get("action", "list")
        if action in ("now", "history") and type(body.get("id")) is int and body["id"] == 0:
            user = await self.sharing.db.get_user(uid)
            profile = dict(id=0, service="telegram", name=user.get("name") or "Я")
            tracks = await self._user_songs(user, action == "history")
            if tracks:
                tracks[0].cover = await self.sharing.stats.artwork(tracks[0])
            return {"songs": self._snapshots(uid, profile, tracks)}
        if action == "list":
            return await self._list(uid)
        conn = self.sharing.db.conn
        if action in ("accept", "decline", "remove") and type(body.get("id")) is int and body["id"] < 0:
            key = -body["id"]
            if action == "accept":
                cursor = await conn.execute(
                    "UPDATE telegram_friends SET accepted=1 WHERE id=? AND recipient=? AND accepted=0 "
                    "AND sender IN (SELECT id FROM users WHERE banned=0)", (key, uid))
            elif action == "decline":
                cursor = await conn.execute(
                    "DELETE FROM telegram_friends WHERE id=? AND recipient=? AND accepted=0", (key, uid))
            else:
                cursor = await conn.execute(
                    "DELETE FROM telegram_friends WHERE id=? AND (sender=? OR recipient=?)", (key, uid, uid))
            await conn.commit()
            if not cursor.rowcount:
                raise ValueError("Заявка уже недоступна")
            return await self._list(uid)
        if action == "rename":
            if type(body.get("id")) is not int:
                raise ValueError("Неверный профиль")
            cursor = await conn.execute(
                "UPDATE music_friends SET nickname=? WHERE owner=? AND id=? AND service='statsfm'",
                (nickname(body.get("nickname")), uid, body["id"]))
            await conn.commit()
            if not cursor.rowcount:
                raise ValueError("Профиль stats.fm не найден")
            return await self._list(uid)
        if action in ("search", "add"):
            raw = body.get("name")
            if (action == "search" and body.get("discover") and not body.get("service")
                    and isinstance(raw, str) and "/" not in raw and not raw.startswith("@")):
                phrase = raw.strip()[:64]
                if not phrase:
                    raise ValueError("Введи имя")
                exact = re.fullmatch(r"[\w.-]{1,64}", phrase) and ".." not in phrase and phrase != "."
                async def discover():
                    async with asyncio.timeout(6):
                        return await self.sharing.statsfm.search_users(phrase)
                async def lookup():
                    if exact:
                        return await self.request(uid, dict(action="search", name=phrase))
                    return dict(matches=[], errors=[])
                result, users = await asyncio.gather(lookup(), discover(), return_exceptions=True)
                if isinstance(result, Exception):
                    result = dict(matches=[], errors=[])
                if isinstance(users, Exception):
                    result["errors"].append("Поиск stats.fm временно недоступен")
                    return result
                seen = {p["name"].casefold() for p in result["matches"] if p["service"] == "statsfm"}
                for row in users:
                    if not isinstance(row, dict) or (row.get("privacySettings") or {}).get("currentlyPlaying") is False:
                        continue
                    handle = str(row.get("customId") or row.get("id") or "")
                    if not re.fullmatch(r"[\w.-]{1,64}", handle) or ".." in handle or handle.casefold() in seen:
                        continue
                    seen.add(handle.casefold())
                    result["matches"].append(dict(service="statsfm", name=handle,
                                                   display=str(row.get("displayName") or handle)[:64]))
                if not result["matches"] and not result["errors"]:
                    result["errors"].append("Пользователи не найдены")
                return result
            source, name = parse_profile(raw)
            service = body.get("service") or source
            if service is not None and (not isinstance(service, str) or service not in SERVICES or source and source != service):
                raise ValueError("Проверь выбранный сервис")
            if service == "telegram":
                target = await self._telegram_user(uid, name)
                if not target:
                    raise ValueError("Пользователь не найден в HideMusic")
                if action == "search":
                    links = await conn.execute_fetchall(
                        "SELECT accepted,sender FROM telegram_friends WHERE "
                        "(sender=? AND recipient=?) OR (recipient=? AND sender=?)",
                        (uid, target["id"], uid, target["id"]))
                    status = None
                    if links:
                        status = "accepted" if links[0]["accepted"] else (
                            "outgoing" if links[0]["sender"] == uid else "incoming")
                    return dict(matches=[dict(self._identity(target), lookup=name, status=status)], errors=[])
                cursor = await conn.execute(
                    "INSERT OR IGNORE INTO telegram_friends(sender,recipient) VALUES(?,?)", (uid, target["id"]))
                await conn.commit()
                result = await self._list(uid)
                if cursor.rowcount and bot:
                    result["notified"] = await self._notify(bot, uid, target["id"], cursor.lastrowid)
                return result
            if action == "search":
                services = [service] if service else list(MUSIC)
                results = await asyncio.gather(*(self.check(s, name) for s in services), return_exceptions=True)
                matches, errors = [], []
                for s, result in zip(services, results):
                    if result is None:
                        matches.append(dict(service=s, name=name))
                    else:
                        errors.append(result if isinstance(result, str) else SERVICES[s] + " не отвечает")
                return dict(matches=matches, errors=errors)
            if not service:
                raise ValueError("Выбери профиль")
            problem = await self.check(service, name)
            if problem:
                raise ValueError(problem)
            await self.sharing.db.conn.execute(
                "INSERT OR IGNORE INTO music_friends(owner,service,name,nickname) VALUES(?,?,?,?)",
                (uid, service, name, nickname(body.get("nickname", "")) if service == "statsfm" else None))
        else:
            if type(body.get("id")) is not int:
                raise ValueError("Неверный профиль")
            profile = next((p for p in await self.profiles(uid) if p["id"] == body.get("id")), None)
            if not profile:
                raise ValueError("Профиль не найден")
            if action in ("now", "history"):
                return {"songs": await self.songs(uid, profile, action == "history")}
            if action != "remove":
                raise ValueError("Неизвестное действие")
            await self.sharing.db.conn.execute("DELETE FROM music_friends WHERE owner=? AND id=?", (uid, profile["id"]))
        await self.sharing.db.conn.commit()
        return await self._list(uid)
