"""HideMusic Scrobbler for Windows.

Takes what plays on the PC (Spotify, Яндекс Музыка, Apple Music, a browser — anything that shows up in the
Windows media overlay), sends it to @hidemusicbot and shows it in Discord as «Слушает …».
When nothing plays on the PC, Discord shows what the bot knows from the phone (stats.fm, Pano Scrobbler, iPhone).
"""

import asyncio
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as Manager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
)

VERSION = "1.0"
CONFIG = Path(os.environ.get("APPDATA", ".")) / "HideMusicScrobbler" / "config.json"
TICK = 3            # seconds between looks at the player
MIRROR_EVERY = 20   # seconds between asks for the phone's track when the PC is quiet


def log(text: str) -> None:
    print(time.strftime("%H:%M:%S"), text, flush=True)


# settings
def load_settings() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ask_link() -> dict:
    print("Открой @hidemusicbot → мини-апп → «Карточки» → «Скробблер» и скопируй свою ссылку.")
    while True:
        link = input("Ссылка: ").strip()
        if match := re.match(r"(https?://[^/\s]+)/np/([\w-]+)", link):
            settings = {"server": match.group(1), "token": match.group(2)}
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps(settings), encoding="utf-8")
            return settings
        print("Это не та ссылка: нужна вида https://…/np/…")


# the bot
class Bot:
    def __init__(self, server: str, token: str) -> None:
        self.server, self.token = server, token

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.server + path, method=method, data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Token {self.token}", "Content-Type": "application/json",
                     "User-Agent": f"HideMusicScrobbler/{VERSION}"})
        with urllib.request.urlopen(request, timeout=15) as resp:
            return json.loads(resp.read() or b"{}")

    def submit(self, kind: str, song: dict | None = None, listened_at: int | None = None) -> None:
        listen = {}
        if song:
            listen["track_metadata"] = {
                "track_name": song["title"], "artist_name": song["artist"], "release_name": song["album"] or None,
                "additional_info": {"duration": song["duration"] or None, "position": song.get("position"),
                                    "submission_client": "HideMusic Scrobbler", "submission_client_version": VERSION}}
        if listened_at:
            listen["listened_at"] = listened_at
        self._call("POST", "/lb/1/submit-listens", {"listen_type": kind, "payload": [listen] if listen else []})

    def now(self) -> dict:
        return self._call("GET", f"/np/{self.token}/now")

    def valid(self) -> bool:
        try:
            return bool(self._call("GET", "/lb/1/validate-token").get("valid"))
        except (OSError, ValueError):
            return True  # the server may be down for a minute: don't make the user re-enter the link


# Discord (the local RPC pipe of the desktop app)
class Discord:
    def __init__(self, app_id: str) -> None:
        self.app_id = app_id
        self.pipe = None
        self.shown: str | None = None

    def _send(self, op: int, payload: dict) -> dict:
        data = json.dumps(payload).encode()
        self.pipe.write(struct.pack("<II", op, len(data)) + data)
        _, length = struct.unpack("<II", self.pipe.read(8))
        return json.loads(self.pipe.read(length))

    def _connect(self) -> bool:
        for i in range(10):
            try:
                self.pipe = open(rf"\\.\pipe\discord-ipc-{i}", "r+b", buffering=0)
            except OSError:
                continue
            try:
                self._send(0, {"v": 1, "client_id": self.app_id})
                log("Discord подключён")
                return True
            except (OSError, ValueError, struct.error):
                self._close()
        return False

    def _close(self) -> None:
        if self.pipe:
            try:
                self.pipe.close()
            except OSError:
                pass
        self.pipe = None
        self.shown = None

    def show(self, song: dict | None, bot_name: str = "hidemusicbot") -> None:
        """song: title, artist, album, cover, duration, position, playing. None clears the status."""
        if not self.app_id:
            return
        key = json.dumps(song and {k: song.get(k) for k in ("title", "artist", "cover", "playing")}, sort_keys=True)
        if key == self.shown and not (song and song.get("seek")):
            return
        if not self.pipe and not self._connect():
            return
        activity = None
        if song and song.get("playing"):
            def text(value: str) -> str:
                value = (value or "").strip()[:128]
                return value if len(value) >= 2 else (value + "  ")[:2] if value else "——"
            activity = {"type": 2, "status_display_type": 2, "details": text(song["title"]),
                        "state": text(song["artist"]),
                        "buttons": [{"label": "Скачать в HideMusic", "url": f"https://t.me/{bot_name}"}]}
            if song.get("position") is not None:
                start = time.time() - song["position"]
                activity["timestamps"] = {"start": int(start * 1000)}
                if song.get("duration"):
                    activity["timestamps"]["end"] = int((start + song["duration"]) * 1000)
            assets = {}
            if song.get("cover", "").startswith("https://"):
                assets["large_image"] = song["cover"]
            if song.get("album"):
                assets["large_text"] = text(song["album"])
            if assets:
                activity["assets"] = assets
        try:
            reply = self._send(1, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": activity},
                                   "nonce": str(uuid.uuid4())})
            if reply.get("evt") == "ERROR":
                log(f"Discord не принял статус: {reply.get('data', {}).get('message')}")
            self.shown = key
        except (OSError, ValueError, struct.error):
            self._close()


# the PC player
async def player() -> dict | None:
    """What plays in Windows now: the playing session if there is one, else the current one."""
    manager = await Manager.request_async()
    sessions = list(manager.get_sessions())
    session = next((s for s in sessions if s.get_playback_info().playback_status == Status.PLAYING), None) \
        or manager.get_current_session()
    if not session:
        return None
    props = await session.try_get_media_properties_async()
    if not props or not props.title:
        return None
    timeline = session.get_timeline_properties()
    playing = session.get_playback_info().playback_status == Status.PLAYING
    duration = int((timeline.end_time - timeline.start_time).total_seconds()) if timeline else 0
    position = None
    if timeline and duration > 0:
        position = timeline.position.total_seconds()
        if playing and timeline.last_updated_time.year > 2000:
            position += (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
        position = max(0, min(position, duration))
    artist = props.artist or props.album_artist or ""
    title = props.title
    if not artist and " - " in title:  # browsers: «Artist - Song»
        artist, title = title.split(" - ", 1)
    return {"title": title.strip(), "artist": artist.strip(), "album": props.album_title or "",
            "duration": duration if duration > 0 else 0, "position": position, "playing": playing,
            "app": session.source_app_user_model_id}


async def main() -> None:
    print(f"HideMusic Scrobbler {VERSION} · закрой окно, чтобы остановить\n")
    settings = load_settings() or ask_link()
    bot = Bot(settings["server"], settings["token"])
    if not bot.valid():
        print("Ссылка устарела.")
        settings = ask_link()
        bot = Bot(settings["server"], settings["token"])
    try:
        info = bot.now()
    except (OSError, ValueError):
        info = {}
    discord = Discord(info.get("discordApp") or settings.get("discordApp", ""))
    bot_name = info.get("bot") or "hidemusicbot"
    if not discord.app_id:
        log("Discord-статус выключен на сервере (нет DISCORD_APP_ID), работаю только с ботом")
    log("Слежу за плеером")

    current = None          # (title, artist) of the PC track
    started = 0.0           # when it started playing here
    heard = 0.0             # seconds of it actually played
    scrobbled = False
    was_playing = False
    cover: str | None = None
    last_tick = time.time()
    last_mirror = 0.0
    last_push = 0.0

    while True:
        now_ts = time.time()
        step, last_tick = min(max(0.0, now_ts - last_tick), TICK * 3), now_ts
        try:
            song = await player()
        except Exception as e:  # the media API can fail while an app is closing
            log(f"Плеер не отвечает: {e}")
            song = None

        try:
            if song:
                key = (song["title"], song["artist"])
                if key != current:
                    current, started, heard, scrobbled, cover = key, now_ts, 0.0, False, None
                    was_playing = False
                if song["playing"]:
                    heard += step
                # the bot: «playing now» on start/resume and every few minutes, «paused» on pause
                if song["playing"] and (not was_playing or now_ts - last_push > 240):
                    bot.submit("playing_now", song)
                    last_push = now_ts
                    log(f"▶ {song['artist']} — {song['title']}")
                    try:
                        info = bot.now()
                        if info.get("title") == song["title"]:
                            cover = info.get("cover")
                    except (OSError, ValueError):
                        pass
                    song["seek"] = True
                elif not song["playing"] and was_playing:
                    bot.submit("paused")
                    log("⏸ пауза")
                    last_mirror = 0.0
                was_playing = song["playing"]
                # a listen counts after half the song or four minutes, at least 30 seconds
                need = min(song["duration"] / 2, 240) if song["duration"] else 60
                if not scrobbled and heard >= max(30, need):
                    bot.submit("single", song, listened_at=int(started))
                    scrobbled = True
                    log("✓ засчитано в статистику")
                if song["playing"]:
                    discord.show({**song, "cover": cover or ""}, bot_name)
            if not song or not song["playing"]:
                if was_playing and not song:
                    bot.submit("paused")
                    was_playing = False
                # the PC is quiet: show what the phone plays, if the bot knows
                if now_ts - last_mirror > MIRROR_EVERY:
                    last_mirror = now_ts
                    info = bot.now()
                    discord.show(info if info.get("playing") else None, bot_name)
        except urllib.error.HTTPError as e:
            log(f"Бот ответил {e.code}")
        except (OSError, ValueError) as e:
            log(f"Нет связи с ботом: {e}")
        await asyncio.sleep(TICK)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\nОшибка: {e}")
        input("Нажми Enter, чтобы закрыть")
        sys.exit(1)
