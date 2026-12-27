"""HideMusic Scrobbler for Windows.

Takes what plays on the PC (Spotify, Яндекс Музыка, Apple Music, a browser — anything that shows up in the
Windows media overlay), sends it to @hidemusicbot and shows it in Discord as «Слушает …».
When nothing plays on the PC, Discord shows what the bot knows from the phone (stats.fm, Pano Scrobbler, iPhone).
"""

import asyncio
import base64
import functools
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

VERSION = "2.8"
CONFIG = Path(os.environ.get("APPDATA", ".")) / "HideMusicScrobbler" / "config.json"
TICK = 3            # seconds between looks at the player
MIRROR_EVERY = 20   # seconds between asks for the phone's track when the PC is quiet


def log(text: str) -> None:
    events.put(("status", text))


# settings
def load_settings() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# the bot
@functools.lru_cache(maxsize=1)
def pack_art(raw):
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > 16000000:
                return None
            im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.convert("RGB").save(out, "JPEG", quality=83)
            data = out.getvalue()
            if len(data) <= 240000:
                return hashlib.sha256(data).hexdigest(), base64.b64encode(data).decode("ascii")
    except Exception:
        pass
    return None


class Bot:
    def __init__(self, server: str, token: str) -> None:
        self.server, self.token = server, token
        self.device = ""
        self.sent_art = ""
        self.history_art = {}

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.server + path, method=method, data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Token {self.token}", "Content-Type": "application/json",
                     "User-Agent": f"HideMusicScrobbler/{VERSION}"})
        with urllib.request.urlopen(request, timeout=7) as resp:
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
        payload = {"listen_type": kind, "payload": [listen] if listen else []}
        if song and self.server != "https://api.listenbrainz.org":
            identity = (song["title"], song["artist"], song.get("album"), song.get("duration"))
            if kind == "playing_now" and song.get("art"):
                packed = pack_art(song["art"])
                if packed:
                    digest, data = packed
                    payload["artId"] = digest
                    if digest != self.sent_art:
                        payload["artJpeg"] = data
            elif kind == "single" and identity in self.history_art:
                payload["artId"] = self.history_art[identity]
            app = (song.get("app") or "").casefold()
            if song.get("site"):
                payload["service"]=song["site"]
            elif "soundcloud" in app:
                payload["service"] = "SoundCloud"
            elif "vk" in app:
                payload["service"] = "VK"
        if self.device:
            payload["device"] = self.device
        path = "/1/submit-listens" if self.server == "https://api.listenbrainz.org" else "/lb/1/submit-listens"
        result = self._call("POST", path, payload)
        if kind == "playing_now" and "artId" in payload:
            self.sent_art = payload["artId"] if result.get("artSaved") is True else ""
            if self.sent_art:
                self.history_art[identity] = self.sent_art
                if len(self.history_art) > 24:
                    self.history_art.pop(next(iter(self.history_art)))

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
                hello=self._send(0, {"v": 1, "client_id": self.app_id})
                if hello.get("evt")!="READY":
                    self._close()
                    events.put(("delivery",("Discord","Discord отклонил Application ID")))
                    return False
                log("Discord подключён")
                return True
            except (OSError, ValueError, struct.error):
                self._close()
        events.put(("delivery",("Discord","Открой Discord для Windows")))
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
        if key == self.shown and not (song and song.get("seek")) and time.monotonic()-self.last_sent<20:
            return
        if not self.pipe and not song:return
        if not self.pipe and time.monotonic()<getattr(self,"retry",0):return
        if not self.pipe and not self._connect():
            self.retry=time.monotonic()+5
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
            if (song.get("cover") or "").startswith("https://"):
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
                events.put(("delivery",("Discord","Статус отклонён Discord")))
                self._close()
                return
            events.put(("delivery",("Discord","Статус обновлён" if song else "Статус снят")))
            self.last_sent=time.monotonic()
            self.shown = key
        except (OSError, ValueError, struct.error):
            self._close()


# Paired Chromium helper. It reports only audible titles on supported domains.
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
SITES={"music.youtube.com":"YouTube Music","www.youtube.com":"YouTube","youtube.com":"YouTube",
       "open.spotify.com":"Spotify","soundcloud.com":"SoundCloud","www.soundcloud.com":"SoundCloud",
       "music.yandex.ru":"Яндекс Музыка","music.yandex.com":"Яндекс Музыка","vk.com":"VK","music.vk.com":"VK",
       "music.apple.com":"Apple Music","www.deezer.com":"Deezer","music.amazon.com":"Amazon Music"}
site_rule=None
site_reports={}
bridge=None
def browser(app):
    return any(s in app.casefold() for s in ("chrome","chromium","edge","firefox","opera","brave","vivaldi","yandexbrowser","browser.exe","yandex.browser"))
def site_for(title,artist):
    def norm(s):return " ".join(re.findall(r"\w+",s.casefold()))
    title=norm(title)
    if not title:return None
    hits=set()
    for stamp,rows in list(site_reports.values()):
        if time.monotonic()-stamp>7:continue
        for site,text in rows:
            text=norm(text)
            if (" "+title+" ") in (" "+text+" "):
                hits.add(site)
    return next(iter(hits)) if len(hits)==1 else None
def enable_bridge(cfg):
    global bridge
    if bridge:return
    token=cfg.setdefault("browser_key",secrets.token_hex(24))
    save(cfg)
    class Receiver(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_POST(self):
            try:
                n=int(self.headers.get("Content-Length","0"))
                if (self.path!="/playing" or self.headers.get("Host")!="127.0.0.1:39764" or
                    not self.headers.get("Origin","").startswith("chrome-extension://") or
                    self.headers.get("Authorization")!="Bearer "+token or not 0<n<=32768):
                    self.send_error(403);return
                body=json.loads(self.rfile.read(n))
                rows=[(SITES[host],title[:400]) for host,title in body["rows"] if host in SITES and isinstance(title,str)]
                if len(site_reports)>16:site_reports.clear()
                site_reports[str(body["id"])[:48]]=(time.monotonic(),rows)
                self.send_response(204);self.end_headers()
            except Exception:self.send_error(400)
    class Server(HTTPServer):
        def get_request(self):
            sock,addr=super().get_request()
            sock.settimeout(2)
            return sock,addr
    bridge=Server(("127.0.0.1",39764),Receiver)
    threading.Thread(target=bridge.serve_forever,daemon=True).start()

def extension(cfg):
    enable_bridge(cfg)
    folder=CONFIG.parent/"Browser"
    folder.mkdir(exist_ok=True,parents=True)
    hosts=["https://"+h+"/*" for h in SITES]
    manifest=dict(manifest_version=3,name="HideMusic · Сайты",version="1.0",permissions=["alarms"],
                  host_permissions=hosts+["http://127.0.0.1/*"],background=dict(service_worker="worker.js"))
    (folder/"manifest.json").write_text(json.dumps(manifest),encoding="utf8")
    js="""
const id = crypto.randomUUID();
let running=false;
async function sync(){
  if(running)return;
  running=true;
  try{
    const tabs=await chrome.tabs.query({audible:true,url:HOSTS});
    const rows=tabs.filter(t=>!t.incognito && !t.mutedInfo?.muted && t.url && t.title)
      .map(t=>[new URL(t.url).hostname,t.title.slice(0,400)]);
    await fetch('http://127.0.0.1:39764/playing',{method:'POST',
      headers:{Authorization:'Bearer TOKEN'},body:JSON.stringify({id,rows}),signal:AbortSignal.timeout(1800)});
  }catch{}finally{running=false}
}
chrome.tabs.onUpdated.addListener((_,c)=>{if('audible' in c||'title' in c||'mutedInfo' in c)sync()});
chrome.tabs.onRemoved.addListener(sync);
chrome.alarms.onAlarm.addListener(sync);
chrome.alarms.create('check',{periodInMinutes:0.5});
setInterval(sync,2000);
sync();
"""
    (folder/"worker.js").write_text(js.replace("HOSTS",json.dumps(hosts)).replace("TOKEN",cfg["browser_key"]),encoding="utf8")
    return folder

# the PC player
source_rule=("all",frozenset())
seen_players=set()


def allowed(app, rule):
    mode, ids=rule
    return mode=="all" or ((app in ids)==(mode=="only"))

async def discover():
    manager=await Manager.request_async()
    sessions=list(manager.get_sessions())
    current=manager.get_current_session()
    if current and not any(x.source_app_user_model_id==current.source_app_user_model_id for x in sessions):
        sessions.append(current)
    with player_lock:
        new={x.source_app_user_model_id for x in sessions if x.source_app_user_model_id}-seen_players
        if new:
            seen_players.update(new)
            events.put(("players",sorted(seen_players)))
    return sessions,current

async def player() -> dict | None:
    sessions,current=await discover()
    rule=source_rule
    candidates=[x for x in sessions if x.get_playback_info().playback_status==Status.PLAYING]
    if current and current.get_playback_info().playback_status!=Status.PLAYING:
        candidates.append(current)
    for session in candidates:
        app=session.source_app_user_model_id or ""
        if not allowed(app,rule):continue
        props=await session.try_get_media_properties_async()
        if not props or not props.title:
            if site_rule is not None:continue
            return None
        site=None
        if site_rule is not None and browser(app):
            site=site_for(props.title,props.artist)
            if not site or site not in site_rule:continue
        break
    else:
        return None
    timeline = session.get_timeline_properties()
    playing = session.get_playback_info().playback_status == Status.PLAYING
    duration = int((timeline.end_time - timeline.start_time).total_seconds()) if timeline else 0
    position = None
    if timeline and duration > 0:
        position = (timeline.position - timeline.start_time).total_seconds()
        if playing and timeline.last_updated_time.year > 2000:
            elapsed = (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
            if 0 < elapsed < duration:
                position += elapsed * (session.get_playback_info().playback_rate or 1)
        position = max(0, min(position, duration))
    artist = props.artist or props.album_artist or ""
    title = props.title
    app = (session.source_app_user_model_id or "").casefold()
    if "vk" in app or site=="VK":
        title = re.sub(r"^(?:\[E\]|🅴|Ⓔ)\s*|\s+(?:\[E\]|\(E\)|🅴|Ⓔ|E)$", "", title.strip()) or title
    if not artist and " - " in title:  # browsers: «Artist - Song»
        artist, title = title.split(" - ", 1)
    return {"title": title.strip(), "artist": artist.strip(), "album": props.album_title or "",
            "duration": duration if duration > 0 else 0, "position": position, "playing": playing,
            "app": session.source_app_user_model_id, "site":site, "art": await artwork(props, session.source_app_user_model_id)}


import hashlib
import threading
import queue
import tkinter as tk
from urllib.parse import urlencode
import webbrowser

events = queue.Queue()
player_lock=threading.Lock()


def last_api(cfg, method, **params):
    params.update(method=method, api_key=cfg["api"])
    data = "".join(k + str(params[k]) for k in sorted(params)) + cfg["secret"]
    params.update(api_sig=hashlib.md5(data.encode()).hexdigest(), format="json")
    req = urllib.request.Request("https://ws.audioscrobbler.com/2.0/", urlencode(params).encode(),
                                 headers={"User-Agent": "HideMusic/2.0"})
    with urllib.request.urlopen(req, timeout=9) as resp:
        result = json.load(resp)
    if "error" in result or int(result.get("scrobbles", {}).get("@attr", {}).get("ignored", 0)):
        raise ValueError("Last.fm")
    return result


def last_send(cfg, song, started=None):
    if not song["artist"]:
        raise ValueError("Missing artist")
    args = dict(artist=song["artist"], track=song["title"], sk=cfg["session"])
    if song["album"]:
        args["album"] = song["album"]
    if song["duration"]:
        args["duration"] = song["duration"]
    if started:
        args["timestamp"] = int(started)
    last_api(cfg, "track.scrobble" if started else "track.updateNowPlaying", **args)


class Playback:
    def __init__(self):
        self.key = self.pos = None
        self.last = self.sent = self.heard = 0
        self.done = self.playing = False

    def tick(self, song, clock, wall):
        if not song or not song["playing"]:
            paused, self.playing = self.playing, False
            if clock - self.last > 300:
                self.key = None
            return ["paused"] if paused else []
        dt = min(5, max(0, clock - self.last))
        key = song["title"], song["artist"], song["app"], song.get("site")
        pos, duration = song["position"], song["duration"]
        seek = self.pos is not None and pos is not None and abs(pos-self.pos-dt) > 1.8
        repeat = seek and duration and pos < 3 and self.pos >= duration-4
        new = key != self.key or repeat
        actions = []
        if new:
            self.started, self.heard, self.done = int(wall), 0, False
        elif self.playing:
            self.heard += dt
        art = song.get("art")
        changed_art = bool(art and art != getattr(self, "previous_art", None))
        self.previous_art = art
        if new or not self.playing or seek or changed_art or clock-self.sent >= 15:
            actions.append("playing_now" if new or not self.playing else "sync")
            self.sent = clock
        if not self.done and (not duration or duration > 30) and self.heard >= (min(240, duration/2) if duration else 60):
            actions.append("single")
            self.done = True
        self.pos, self.last, self.key, self.playing = pos, clock, key, True
        return actions


import io
import sqlite3
from contextlib import closing
from PIL import Image, ImageDraw, ImageOps

_art_key = None
_art = None

async def artwork(props, app=""):
    global _art_key, _art
    key = (app, props.title, props.artist, props.album_title)
    if _art_key == key and _art and time.monotonic() - artwork.checked < 12:
        return _art
    _art = None
    try:
        from winrt.windows.storage.streams import DataReader
        stream = await props.thumbnail.open_read_async()
        try:
            if 0 < stream.size <= 6_000_000:
                reader = DataReader(stream)
                size = await reader.load_async(stream.size)
                data = bytearray(size)
                reader.read_bytes(data)
                _art = bytes(data)
        finally:
            stream.close()
    except Exception:
        pass
    artwork.checked = time.monotonic()
    _art_key = key
    return _art


class History:
    def __init__(self, cfg):
        self.owner = hashlib.sha256((cfg.get("server","")+cfg.get("token","")).encode()).hexdigest()
        self.path = CONFIG.with_name("history.db")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS plays(owner TEXT, ts INTEGER, data TEXT, sent INTEGER DEFAULT 0, PRIMARY KEY(owner, ts))")
            if "hidden" not in {row[1] for row in db.execute("PRAGMA table_info(plays)")}:
                db.execute("ALTER TABLE plays ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
            db.execute("DELETE FROM plays WHERE ts < ?", (time.time()-29*86400,))

    def add(self, song, at):
        data = {k:song.get(k) for k in ("title","artist","album","duration","position")}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO plays(owner,ts,data) VALUES(?,?,?)",(self.owner,at,json.dumps(data)))
        self.report()

    def clear(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM plays WHERE owner=? AND sent=1",(self.owner,))
            db.execute("UPDATE plays SET hidden=1 WHERE owner=? AND sent=0",(self.owner,))
        self.report()

    def report(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            rows = db.execute("SELECT ts,data,sent FROM plays WHERE owner=? AND hidden=0 ORDER BY ts DESC LIMIT 20",(self.owner,)).fetchall()
        events.put(("history", [(at,json.loads(data),sent) for at,data,sent in rows]))

    def flush(self, bot):
        with closing(sqlite3.connect(self.path)) as db, db:
            rows = db.execute("SELECT ts,data FROM plays WHERE owner=? AND sent=0 ORDER BY ts LIMIT 10",(self.owner,)).fetchall()
            for at,data in rows:
                bot.submit("single",json.loads(data),at)
                db.execute("DELETE FROM plays WHERE owner=? AND ts=? AND hidden=1",(self.owner,at))
                db.execute("UPDATE plays SET sent=1 WHERE owner=? AND ts=?",(self.owner,at))
                db.commit()
                self.report()
        return bool(rows)


def deliver(cfg, stop):
    from concurrent.futures import ThreadPoolExecutor
    bot = Bot(cfg["server"], cfg["token"]) if cfg.get("token") else None
    if bot:
        bot.device = cfg["device"]
    lb = Bot("https://api.listenbrainz.org", cfg["lb"]) if cfg.get("lb") else None
    discord = Discord(cfg.get("discordApp", "") if cfg.get("discord") else "")
    history = History(cfg) if bot else None
    playback = Playback()
    pools, busy = {}, {}
    def submit(name, fn, *args, replaceable=False):
        if replaceable and name in busy and not busy[name].done():
            return
        if name not in pools:
            pools[name] = ThreadPoolExecutor(max_workers=1)
        def run():
            try:
                result = fn(*args)
                if name != "Discord" and result is not False:
                    events.put(("delivery",(name,"Доставлено")))
            except Exception as exc:
                code = getattr(exc,"code",0)
                error = "Проверь ключ" if code in (401,403) else "Ошибка "+str(code) if code else "Нет связи"
                events.put(("delivery",(name,error)))
        busy[name] = pools[name].submit(run)

    def cover_for(expected):
        info = bot.now()
        if (playback.playing and playback.key == expected and
            (info.get("title"),info.get("artist")) == expected[:2]):
            discord.cover = info.get("cover") or ""
        return False

    def mirror(expected):
        info = bot.now()
        discord.app_id = discord.app_id or info.get("discordApp")
        if playback.playing and info.get("title") == expected:
            discord.cover = info.get("cover") or ""
        elif not playback.playing:
            discord.show(info if info.get("playing") else None, info.get("bot") or "hidemusicbot")

    async def watch():
        last_mirror = retry = 0
        if history:
            history.report()
        while not stop.is_set():
            clock = time.monotonic()
            if history and clock >= retry:
                submit("История", history.flush, bot, replaceable=True)
                retry = clock + 20
            try:
                song = await asyncio.wait_for(player(), 4)
            except Exception:
                events.put(("status","Нет доступа к плееру Windows"))
                await asyncio.sleep(2)
                continue
            if song and not allowed(song["app"],source_rule):
                song=None
            events.put(("song",song))
            actions = playback.tick(song,time.monotonic(),time.time())
            for kind in actions:
                at = playback.started if kind == "single" else None
                if bot:
                    if at:
                        history.add(song,at)
                        submit("История", history.flush, bot)
                    else:
                        submit("HideMusic",bot.submit,"playing_now" if kind=="sync" else kind,
                               song if kind!="paused" else None,None,replaceable=kind=="sync")
                if kind in ("single","playing_now"):
                    if cfg.get("session"):
                        submit("Last.fm",last_send,cfg,song,at)
                    if lb:
                        submit("ListenBrainz",lb.submit,kind,song,at)
                if kind in ("playing_now","paused"):
                    discord.cover = ""
                    last_mirror = clock+2 if kind=="playing_now" else 0
            if cfg.get("discord"):
                if "paused" in actions:
                    submit("Discord",discord.show,None)
                if bot and playback.playing and clock >= last_mirror:
                    last_mirror = clock+20
                    submit("Обложка",cover_for,playback.key,replaceable=True)
                if bot and not playback.playing and clock >= last_mirror:
                    last_mirror = clock+20
                    submit("Discord",mirror,song.get("title") if song else "",replaceable=True)
                if playback.playing:
                    submit("Discord",discord.show,dict(song,cover=getattr(discord,"cover",""),seek=bool(actions)),replaceable=True)
            await asyncio.sleep(1)
    try:
        asyncio.run(watch())
    finally:
        if bot and playback.playing:
            submit("HideMusic",bot.submit,"paused")
        for pool in pools.values():
            pool.shutdown()
        discord.show(None)
        discord._close()


def save(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg), encoding="utf-8")
    tmp.replace(CONFIG)


def edit_field(entry, action):
    if str(entry.cget("state")) != "normal":
        return "break"
    if action == "select":
        entry.selection_range(0, "end")
        entry.icursor("end")
    elif action == "paste":
        try:
            value = entry.clipboard_get().strip()
        except tk.TclError:
            return "break"
        if value:
            if entry.selection_present():
                entry.delete("sel.first", "sel.last")
            entry.insert("insert", value)
    elif entry.selection_present():
        # Tk's default copy returns masking bullets for password entries.
        value = entry.get()[entry.index("sel.first"):entry.index("sel.last")]
        entry.clipboard_clear()
        entry.clipboard_append(value)
        if action == "cut":
            entry.delete("sel.first", "sel.last")
    return "break"


def field_shortcut(event):
    # Windows virtual keys stay the same when the keyboard switches to Cyrillic.
    action = {65:"select", 67:"copy", 86:"paste", 88:"cut"}.get(event.keycode)
    if action and not event.state & 0x20000:
        return edit_field(event.widget, action)


def main():
    import customtkinter as ui
    themes = {
        "Эфир": ("#0d0e10","#191a1d","#2b2c30","#ff7771","#fafafa","#b9bac6"),
        "Журнал": ("#f1eee5","#e7e2d6","#d1cbbc","#9d311c","#24251e","#615e56"),
        "Студия": ("#101917","#192823","#30453c","#b4edaf","#eff8f2","#acc3bc"),
    }
    global source_rule, site_rule
    from tkinter import messagebox
    cfg=load_settings()
    source_rule=(cfg.get("source_mode","all"),frozenset(cfg.get("source_ids",[])))
    if cfg.get("browser_sites"):
        site_rule=frozenset(cfg["browser_sites"])
        try:enable_bridge(cfg)
        except OSError:messagebox.showerror("HideMusic","Порт фильтра занят. Браузеры заблокированы до перезапуска.")
    seen_players.update(cfg.get("seen_players",[]))
    seen_players.update(source_rule[1])
    root=ui.CTk()
    root.title("HideMusic   ·   Скробблер")
    root.geometry("980x662")
    root.minsize(920,650)
    stop=worker=None
    current_song={}
    history=[]
    current_page=0
    covers={}

    # All Tk operations stay on the main thread, including tray commands.
    import pystray
    tray_ready=threading.Event()
    quitting=False
    def dispatch(action):
        def send(icon,item):
            events.put(("tray",action))
        return send
    def tray_label(item):
        return "Приостановить" if worker else "Запустить"
    pic=Image.new("RGBA",(64,64))
    draw=ImageDraw.Draw(pic)
    draw.rounded_rectangle((1,1,62,62),16,fill="#191a1d")
    for x,h in zip((10,20,30,40,50),(14,32,46,26,18)):
        draw.rounded_rectangle((x-1,32-h//2,x+4,32+h//2),3,fill="#ff7771")
    tray=pystray.Icon("HideMusic",pic,"HideMusic",pystray.Menu(
        pystray.MenuItem("Открыть HideMusic",dispatch(0),default=True),
        pystray.MenuItem("История",dispatch(1)),
        pystray.MenuItem("Настройки",dispatch(2)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(tray_label,dispatch("toggle"),enabled=lambda item:not worker or not stop.is_set()),
        pystray.MenuItem("Выйти",dispatch("exit"))))
    def ready(icon):
        icon.visible=True
        tray_ready.set()
    def run_tray():
        try:
            tray.run(ready)
        finally:
            tray_ready.clear()
            events.put(("tray","lost"))
    tray_thread=threading.Thread(target=run_tray,daemon=True,name="HideMusicTray")
    tray_thread.start()
    def restore():
        root.deiconify()
        root.lift()
        root.focus_force()

    def build(theme, draft=None):
        nonlocal worker,stop
        journal=theme=="Журнал"
        split=theme!="Студия"
        bg,panel,line,amber,white,muted=themes[theme]
        ui.set_appearance_mode("light" if journal else "dark")
        root.configure(fg_color=bg)
        side=420 if theme=="Эфир" else 332 if journal else 196
        tick_id=None
        def box(parent, color="transparent", radius=0, border=0):
            return ui.CTkFrame(parent,fg_color=color,corner_radius=radius,border_width=border,border_color=line)
        def label(parent,text,size=14,color=white,bold=False,**kw):
            return ui.CTkLabel(parent,text=text,text_color=color,anchor="w",height=size+6,
                                font=("Segoe UI",size,"bold" if bold else "normal"),**kw)
        def button(parent,text,fn,primary=False,**kw):
            return ui.CTkButton(parent,text=text,command=fn,corner_radius=10,height=40,
                                fg_color=amber if primary else line,hover_color=("#852612" if journal else muted) if primary else panel,
                                text_color=bg if primary else white,font=("Segoe UI",14,"bold"),**kw)
        def icon(which):
            im=Image.new("RGBA",(96,96))
            d=ImageDraw.Draw(im)
            if which=="logo":
                pass
                for i,h in enumerate([20,42,63,34,18]):
                    x=17+i*14
                    d.rounded_rectangle((x,48-h//2,x+7,48+h//2),4,fill=amber)
            elif which==0:
                for i,h in enumerate([25,51,74,45,21]):
                    x=6+i*19
                    d.rounded_rectangle((x,48-h//2,x+8,48+h//2),4,fill=white)
            elif which==1:
                d.arc((10,10,86,86),200,520,fill=white,width=8)
                d.line([(6,15),(9,40),(33,35)],fill=white,width=8)
                d.line([(49,26),(49,49),(67,59)],fill=white,width=8)
            else:
                for y,x in ((19,60),(48,27),(77,54)):
                    d.line((6,y,90,y),fill=white,width=7)
                    d.ellipse((x-10,y-10,x+10,y+10),fill=panel,outline=white,width=6)
            return ui.CTkImage(im,size=(37,37) if which=="logo" else (19,19))
        header=box(root)
        header.pack(fill="x",padx=28,pady=(12,10))
        rule=box(root,line)
        rule.configure(height=1)
        rule.pack(fill="x")
        label(header,"",image=icon("logo")).pack(side="left",padx=(0,10))
        label(header,"HideMusic",19,white,True).pack(side="left")
        crumb=label(header,"",16,muted)
        crumb.pack(side="left",padx=14)
        shell=box(root)
        shell.pack(fill="both",expand=True)
        home,archive,body=pages=[box(shell) for _ in range(3)]
        def switch(idx):
            nonlocal current_page
            current_page=idx
            for page in pages:
                page.pack_forget()
            pages[idx].pack(fill="both",expand=True,padx=32,pady=(22,20))
            crumb.configure(text=["","/    История","/    Настройки"][idx])
            nav.configure(text="Настройки" if not idx else "На главную",image=icon(2) if not idx else None)
        nav=button(header,"Настройки",lambda:switch(0 if current_page else 2),width=130)
        nav.configure(fg_color="transparent",hover_color=panel,text_color=muted)
        nav.pack(side="right")
        root.bind("<Escape>",lambda event:switch(0))
        root.bind("<Control-comma>",lambda event:switch(2))
        def change_theme(name):
            if not header.winfo_exists() or name==theme:
                return
            cfg["theme"]=name
            save(cfg)
            form=(link.get(),lb.get(),dc.get(),status.cget("text"),start.cget("text"),
                  {key:widget.cget("text") for key,widget in rows.items()},discord_id.get())
            root.after_cancel(tick_id)
            rule.destroy()
            header.destroy()
            shell.destroy()
            build(name,form)

        air=theme=="Эфир"
        upper=home if split else box(home)
        if not split:
            upper.pack(fill="x")
        left=box(upper)
        left.pack(side="left",anchor="n",padx=(0,32),expand=not split,fill="both" if not split else "none")
        right=box(upper)
        right.pack(side="right",fill="both",expand=split)
        art_label=label(left,"",width=side)
        if split:
            art_label.pack(anchor="w")
        else:
            art_label.pack(side="left",padx=(0,20))
        info=box(left)
        if not air:
            info.pack(fill="both",expand=True,pady=16)
        state=label(info,"Ожидание",13,amber,True)
        state.pack(fill="x")
        title=label(info,"Включи музыку",29,white,True,width=1)
        if journal:
            title.configure(font=("Georgia",29))
        title.pack(fill="x",pady=(10,4))
        by=label(info,"Плеер Windows",16,muted,width=1)
        by.pack(fill="x")
        timing=box(info)
        timing.pack(side="bottom",fill="x",pady=(6,0))
        elapsed=label(timing,"0:00",13,muted)
        elapsed.pack(side="left")
        duration=label(timing,"–:––",13,muted)
        duration.pack(side="right")
        bar=ui.CTkProgressBar(info,height=4,progress_color=amber,fg_color=line,corner_radius=2)
        bar.pack(side="bottom",fill="x",pady=(20,0))
        bar.set(0)
        if not split:
            bar.pack_forget()
            wave=tk.Canvas(info,height=42,bg=bg,highlightthickness=0)
            wave.pack(side="bottom",fill="x")
        import math
        def peaks():
            for i in range(80):
                yield i,0.12+0.88*abs(math.sin(i*37)*math.cos(i*.13))
        def draw_wave(progress):
            w=wave.winfo_width()/80
            wave.delete("all")
            for i,h in peaks():
                wave.create_line((i+.5)*w,21-19*h,(i+.5)*w,21+19*h,
                    fill=amber if i/80<progress else muted,width=max(1,w*.52),capstyle="round")
        if not split:
            wave.bind("<Configure>",lambda _:draw_wave(bar.get()))
        from PIL import ImageFont
        def sleeve(image,song):
            art=image.convert("RGBA")
            shade=Image.new("RGBA",art.size)
            pen=ImageDraw.Draw(shade)
            for y in range(180,480):
                pen.line((0,y,480,y),fill=(9,12,29,min(248,int((y-180)*1.6))))
            art=Image.alpha_composite(art,shade)
            pen=ImageDraw.Draw(art)
            def line_text(value,y,size,color=white,bold=False):
                try:
                    font=ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf",size)
                except OSError:
                    font=ImageFont.load_default(size)
                value=value[:128]
                while len(value)>1 and pen.textlength(value,font=font)>426:
                    value=value[:-2]+"…"
                pen.text((26,y),value,font=font,fill=color)
            line_text("Сейчас играет" if song.get("playing") else "На паузе" if song else "Ожидание",245,17,amber)
            line_text(song.get("title") or "Включи музыку",273,37,bold=True)
            line_text(song.get("artist") or "Плеер Windows",329,20,"#d4d6e0")
            progress=(song.get("position") or 0)/(song.get("duration") or 1)
            for i,h in peaks():
                x=27+i*5.36
                pen.line((x,404-20*h,x,404+20*h),fill=amber if i/80<progress else "#777a89",width=3)
            for x,t in ((26,song.get("position")),(394,song.get("duration"))):
                pen.text((x,434),stamp(t),font=ImageFont.truetype("segoeui.ttf",16),fill=white)
            return art
        def stamp(t):
            return "–:––" if t is None else f"{int(t)//60}:{int(t)%60:02}"
        def clipped(widget,value,size,bold=False):
            from tkinter.font import Font
            font=Font(family="Segoe UI",size=-int(size*widget._get_widget_scaling()),weight="bold" if bold else "normal")
            width=(int(side*widget._get_widget_scaling())-8 if split else max(290,widget.winfo_width()-8))
            text=value[:128]
            while len(text)>2 and font.measure(text)>width:
                text=text[:-2]+"…"
            widget.configure(text=text)
        previous=None
        # Keep covers only for the current process. HideMusic sends a compressed copy on its own worker.
        def paint(song):
            nonlocal previous,current_song
            current_song=song
            data=song.get("art")
            key_data=(data,song.get("title"),song.get("artist"),song.get("playing"),int(song.get("position") or 0),song.get("duration")) if air else (data,)
            if previous!=key_data:
                previous=key_data
                try:
                    art=ImageOps.fit(Image.open(io.BytesIO(data)).convert("RGB"),(480,480),Image.Resampling.LANCZOS)
                except Exception:
                    art=Image.new("RGB",(480,480),"#38383e")
                    pen=ImageDraw.Draw(art)
                    for r in range(219,50,-4):
                        pen.ellipse((240-r,240-r,240+r,240+r),fill="#131619",outline="#292d30",width=2)
                    pen.ellipse((178,178,302,302),fill=amber)
                    pen.ellipse((229,229,251,251),fill=bg)
                if air:
                    art=sleeve(art,song)
                mask=Image.new("L",art.size)
                ImageDraw.Draw(mask).rounded_rectangle((0,0,479,479),34,fill=255)
                if data and song.get("title"):
                    key=(song["title"],song.get("artist"))
                    if key not in covers:
                        try:
                            thumb=ImageOps.fit(Image.open(io.BytesIO(data)).convert("RGB"),(92,92))
                            covers[key]=thumb
                            if len(covers)>24:
                                covers.pop(next(iter(covers)))
                        except (OSError,ValueError):
                            pass
                art.putalpha(mask)
                art_label.configure(image=ui.CTkImage(art,size=(side,side)))
            pos=song.get("position")
            total=song.get("duration") or 0
            state.configure(text="Играет" if song.get("playing") else "На паузе" if song else "Ожидание")
            clipped(title,song.get("title") or "Включи музыку",29,True)
            clipped(by,song.get("artist") or ("Медиаплеер Windows" if not song else "Без исполнителя"),15)
            elapsed.configure(text=stamp(pos or 0))
            duration.configure(text=stamp(total or None))
            bar.set((pos or 0)/total if total else 0)
            if not split: draw_wave(bar.get())
        paint(current_song)
        controls_row=box(left if air else right)
        controls_row.pack(fill="x",pady=(18 if air else 0,14))
        start=button(controls_row,"Настроить",lambda:toggle(),width=108)
        start.pack(side="right")
        state_title=label(controls_row,"Скробблинг",15,white,True)
        state_title.pack(fill="x",padx=(0,14))
        status=label(controls_row,"Подключи сервисы",13,muted,wraplength=175,justify="left")
        status.pack(fill="x")
        rows={}
        def service_list(parent):
            for service in ("HideMusic","Last.fm","ListenBrainz"):
                tile=box(parent)
                tile.pack(fill="x",pady=6)
                label(tile,service,15,white,True).pack(side="left")
                rows[service]=label(tile,"Не подключён",13,muted)
                rows[service].pack(side="right",padx=(16,0))
                for child in (tile,*tile.winfo_children()):
                    child.bind("<Button-1>",lambda e:switch(2))
        if not split:
            service_list(right)
        feed=right if split else home
        head=box(feed)
        head.pack(fill="x",pady=(16 if not split else 0,12))
        label(head,"История",22,white,True).pack(side="left")
        ui.CTkButton(head,text="Все треки",text_color=amber,fg_color="transparent",hover_color=panel,
                     corner_radius=9,width=94,command=lambda:switch(1)).pack(side="right")
        recent=box(feed)
        recent.pack(fill="both",expand=True)
        archive_head=box(archive)
        archive_head.pack(fill="x")
        label(archive_head,"История",26,white,True).pack(side="left")
        def erase_history():
            if not cfg.get("token") or not history:
                return
            if messagebox.askyesno("Очистить историю на этом ПК?",
                    "Треки этого аккаунта исчезнут из списка и с главной. Очередь отправки и записи в сервисах сохранятся.",parent=root):
                try:
                    History(cfg).clear()
                    covers.clear()
                    show_history([])
                except sqlite3.Error:
                    messagebox.showerror("История","База занята. Повтори попытку.",parent=root)
        erase=button(archive_head,"Очистить историю",erase_history)
        erase.pack(side="right")
        label(archive,"Последние 20 прослушиваний HideMusic на этом ПК",14,muted).pack(fill="x",pady=(4,16))
        history_box=ui.CTkScrollableFrame(archive,fg_color=panel,corner_radius=16)
        history_box.pack(fill="both",expand=True)
        def show_history(items):
            nonlocal history
            history=items
            erase.configure(state="normal" if items else "disabled")
            for parent,limit in ((history_box,20),(recent,5 if split else 4)):
                for child in parent.winfo_children():
                    child.destroy()
                if not items:
                    label(parent,"Пока нет прослушиваний",15,white,True).pack(padx=18,pady=(22,3),fill="x")
                    label(parent,"Здесь появятся треки, отправленные в HideMusic.",13,muted).pack(padx=18,fill="x")
                for at,song,sent in items[:limit]:
                    row=box(parent)
                    row.pack(fill="x",pady=14 if split else 7)
                    key=(song["title"],song.get("artist"))
                    thumb=covers.get(key)
                    if thumb is None:
                        thumb=Image.new("RGB",(92,92),line)
                        pen=ImageDraw.Draw(thumb)
                        pen.ellipse((9,9,83,83),fill=bg)
                        pen.ellipse((35,35,57,57),fill=amber)
                    thumb=thumb.copy()
                    mask=Image.new("L",thumb.size)
                    ImageDraw.Draw(mask).rounded_rectangle((0,0,91,91),11,fill=255)
                    thumb.putalpha(mask)
                    when=time.strftime("%d.%m  %H:%M" if limit==20 else "%H:%M",time.localtime(at))
                    label(row,when if sent else "В очереди",13,muted if sent else amber).pack(side="left" if journal else "right",padx=(0,12) if journal else (10,0))
                    label(row,"",image=ui.CTkImage(thumb,size=(44,44))).pack(side="left",padx=(0,12))
                    label(row,song["title"][:52],15,white,True,width=1).pack(fill="x")
                    artist=song.get("artist") or "Без исполнителя"
                    if song.get("duration"): artist+="  ·  "+stamp(song["duration"])
                    label(row,artist,13,muted,width=1).pack(fill="x")
        show_history(history)
        if cfg.get("token") and not worker:
            History(cfg).report()
        foot=box(body)
        foot.pack(side="bottom",fill="x",pady=(12,0))
        divider=box(body,line)
        divider.configure(height=1)
        divider.pack(side="bottom",fill="x")
        prefs=box(body)
        prefs.pack(side="left",anchor="n",padx=(0,32))
        accounts=ui.CTkScrollableFrame(body,fg_color=bg)
        accounts.pack(side="right",fill="both",expand=True)
        label(prefs,"Оформление",17,white,True).pack(fill="x",pady=(0,12))
        choices=box(prefs)
        choices.pack(fill="x")
        def miniature(name):
            paper,surface,stroke,accent,ink,sub=themes[name]
            sample=Image.new("RGB",(172,114),paper)
            pen=ImageDraw.Draw(sample)
            pen.ellipse((12,10,20,18),fill=accent)
            pen.line((26,14,55,14),fill=ink,width=4)
            pen.line((0,26,172,26),fill=stroke,width=2)
            if name=="Студия":
                pen.rounded_rectangle((12,34,40,62),5,fill=surface)
                for x,h in enumerate([8,17,9,13,22,10,14,8,7,18,14,8]):
                    pen.line((48+x*5,48-h//2,48+x*5,48+h//2),fill=accent,width=3)
                offset,top=12,70
            else:
                edge=77 if name=="Эфир" else 60
                pen.rounded_rectangle((12,36,edge,24+edge),6,fill=surface)
                pen.ellipse((19,43,edge-7,17+edge),fill=stroke)
                pen.ellipse((edge//2+2,edge//2+26,edge//2+11,edge//2+35),fill=accent)
                pen.line((12,102,edge,102),fill=accent,width=3)
                offset,top=edge+12,36
            for y in range(top,103,16):
                pen.rounded_rectangle((offset,y,offset+9,y+8),2,fill=stroke)
                pen.line((offset+15,y+4,offset+51,y+4),fill=sub,width=3)
                pen.line((140,y+4,159,y+4),fill=stroke,width=3)
            return ui.CTkImage(sample,size=(86,57))
        for name in themes:
            b=button(choices,name,lambda n=name:root.after_idle(change_theme,n),width=102,
                     image=miniature(name),compound="top")
            b.configure(fg_color=bg,hover_color=panel,text_color=white,height=98,
                        border_width=2 if theme==name else 1,border_color=amber if theme==name else line)
            b.pack(side="left",padx=(0,8))
        source_names={"all":"Все приложения","only":"Только выбранные","except":"Кроме выбранных"}
        def sources_text():
            mode,ids=source_rule
            return "Источники · "+source_names[mode]+(f" ({len(ids)})" if mode!="all" else "")
        def select_sources():
            win=ui.CTkToplevel(root)
            win.title("Источники музыки")
            win.geometry("480x500")
            win.configure(fg_color=bg)
            win.transient(root)
            win.after(150,lambda:win.grab_set() if win.winfo_exists() else None)
            label(win,"Источники музыки",21,white,True).pack(fill="x",padx=20,pady=(18,10))
            mode=tk.StringVar(master=win,value=source_rule[0])
            checks={}
            tools=box(win)
            tools.pack(side="bottom",fill="x",padx=18,pady=14)
            def apply_sources():
                global source_rule, site_rule
                sites=sorted(k for k,v in site_checks.items() if v.get()) if limit.get() else []
                if limit.get() and not sites:
                    messagebox.showinfo("Сайты","Выбери хотя бы один сайт.",parent=win)
                    return
                if sites:
                    try:enable_bridge(cfg)
                    except OSError:
                        messagebox.showerror("Фильтр","Не удалось подключить расширение. Закрой второй скробблер.",parent=win)
                        return
                ids=frozenset(k for k,v in checks.items() if v.get())
                value=mode.get()
                if value=="only" and not ids:
                    messagebox.showinfo("Источники","Выбери хотя бы одно приложение.",parent=win)
                    return
                if value=="except" and not ids:value="all"
                cfg["browser_sites"]=sites
                site_rule=frozenset(sites) if sites else None
                cfg.update(source_mode=value,source_ids=sorted(ids))
                save(cfg)
                source_rule=(value,ids)
                source_btn.configure(text=sources_text())
                win.destroy()
            button(tools,"Отмена",win.destroy).pack(side="left")
            button(tools,"Применить",apply_sources,True).pack(side="right")
            for key,caption in source_names.items():
                ui.CTkRadioButton(win,text=caption,variable=mode,value=key,text_color=white,
                        fg_color=amber).pack(anchor="w",padx=20,pady=5)
            label(win,"Включи трек, чтобы плеер появился в списке.",13,muted).pack(fill="x",padx=20,pady=10)
            options=ui.CTkScrollableFrame(win,fg_color=panel)
            options.pack(fill="both",expand=True,padx=18)
            limit=tk.BooleanVar(master=win,value=site_rule is not None)
            ui.CTkSwitch(options,text="В браузере только выбранные сайты",variable=limit,
                         progress_color=amber,text_color=white).pack(anchor="w",padx=10,pady=8)
            label(options,"Chrome и Edge · Нужно расширение. Неопознанные вкладки пропускаются. Браузер должен быть разрешён ниже.",13,muted,wraplength=365,justify="left").pack(fill="x",padx=10,pady=6)
            def install():
                try:folder=extension(cfg)
                except OSError:
                    messagebox.showerror("Расширение","Не удалось запустить локальный фильтр.",parent=win)
                    return
                os.startfile(str(folder))
                messagebox.showinfo("Расширение HideMusic","Открой chrome://extensions или edge://extensions. Включи режим разработчика → Загрузить распакованное расширение → выбери открытую папку Browser. Не пересылай папку другим людям. Расширение сообщает локальному скробблеру сайт и заголовок звучащей вкладки.",parent=win)
            button(options,"Открыть папку расширения",install).pack(fill="x",padx=10,pady=6)
            site_checks={}
            for name in sorted(set(SITES.values())):
                var=site_checks[name]=tk.BooleanVar(master=win,value=name in (site_rule or ()))
                ui.CTkCheckBox(options,text=name,variable=var,text_color=white,fg_color=amber).pack(anchor="w",padx=10,pady=6)
            label(options,"Приложения",16,white,True).pack(fill="x",padx=10,pady=10)
            def scan():
                try:asyncio.run(asyncio.wait_for(discover(),3))
                except Exception:pass
            def update():
                if not win.winfo_exists():return
                with player_lock:known=sorted(seen_players,key=str.casefold)
                for app in known:
                    if app in checks:continue
                    var=checks[app]=tk.BooleanVar(master=win,value=app in source_rule[1])
                    name=app.split("!")[0].split("_")[0] if "!" in app else app
                    ui.CTkCheckBox(options,text=name,variable=var,text_color=white,fg_color=amber).pack(anchor="w",padx=10,pady=8)
                if not worker:threading.Thread(target=scan,daemon=True).start()
                win.after(2000,update)
            update()
        source_btn=button(prefs,sources_text(),select_sources)
        source_btn.pack(fill="x",pady=(12,0))
        label(prefs,"Скробблинг",17,white,True).pack(fill="x",pady=(14,4))
        auto=tk.BooleanVar(value=cfg.get("auto",True))
        def set_auto():
            cfg["auto"]=auto.get()
            save(cfg)
        ui.CTkSwitch(prefs,text="Запускать при открытии",variable=auto,command=set_auto,
                     text_color=white,progress_color=amber,button_color=white).pack(anchor="w",pady=6)
        settings_start=button(foot,"Сохранить и запустить",lambda:toggle(),True)
        settings_start.configure(fg_color=white,hover_color=muted,text_color=bg)
        settings_start.pack(side="right",ipadx=8)
        settings_status=label(foot,"",13,muted,wraplength=290,justify="left")
        settings_status.pack(side="left")
        if split:
            label(prefs,"Сервисы",17,white,True).pack(fill="x",pady=(24,8))
            service_list(prefs)
        label(prefs,"HideMusic для Windows  ·  "+VERSION,12,muted).pack(fill="x",pady=16)
        label(accounts,"Подключения",17,white,True).pack(fill="x")
        label(accounts,"Для смены аккаунта останови скробблинг.",14,muted).pack(fill="x",pady=(4,10))
        def section(name):
            card=box(accounts,bg)
            card.pack(fill="x",pady=6)
            rule=box(card,line)
            rule.configure(height=1)
            rule.pack(fill="x")
            label(card,name,15,white,True).pack(fill="x",pady=(12,1))
            return card
        def field(parent,caption,value):
            label(parent,caption,13,muted).pack(fill="x",padx=16 if isinstance(parent,ui.CTkToplevel) else 0,pady=4)
            line_box=box(parent)
            line_box.pack(fill="x",padx=16 if isinstance(parent,ui.CTkToplevel) else 0,pady=(4,10))
            e=ui.CTkEntry(line_box,fg_color=panel,border_color=line,text_color=white,border_width=1,corner_radius=8,
                          height=40,show="•",font=("Segoe UI",14))
            e.bind("<Control-KeyPress>",field_shortcut,add="+")
            if parent is main_service:
                def paste_link():
                    if e.cget("state") == "normal":
                        e._entry.selection_range(0,"end")
                        e.focus_set()
                        e._entry.icursor("end")
                        edit_field(e._entry,"paste")
                button(line_box,"Вставить",paste_link,width=100).pack(side="right",anchor="n",padx=(12,0))
            e.pack(fill="x")
            e.insert(0,value)
            return e
        main_service=section("HideMusic")
        link=field(main_service,"Личная ссылка из бота · Карточки → Скробблер",
                   cfg["server"]+"/np/"+cfg["token"] if cfg.get("token") else "")
        dc=tk.BooleanVar(value=bool(cfg.get("discordApp")) and cfg.get("discord",True))
        discord_id=field(main_service,"Discord · Application ID (не токен)",draft[6] if draft else cfg.get("discordApp",""))
        discord_id.configure(show="")
        button(main_service,"Открыть Discord Developer Portal",lambda:webbrowser.open("https://discord.com/developers/applications")).pack(anchor="w",pady=(0,8))
        dc_note=label(main_service,"Нужен запущенный Discord для Windows",13,muted)
        dc_note.pack(anchor="w",pady=4)
        discord_toggle=ui.CTkSwitch(main_service,text="Статус в Discord",variable=dc,progress_color=amber,
                     button_color=white)
        discord_toggle.pack(anchor="w",pady=(0,4))
        lb=field(section("ListenBrainz"),"Личный токен",cfg.get("lb",""))
        controls=section("Last.fm")
        def auth():
            if worker and worker.is_alive():
                status.configure(text="Сначала останови отправку")
                return
            if cfg.get("session"):
                for k in ("api","secret","session","lastName"):
                    cfg.pop(k,None)
                save(cfg)
                last.configure(text="Подключить Last.fm")
                return
            popup=ui.CTkToplevel(root,fg_color=panel)
            popup.title("Last.fm")
            popup.geometry("440x420")
            popup.transient(root)
            popup.grab_set()
            button(popup,"Получить ключи Last.fm",lambda:webbrowser.open("https://www.last.fm/api/account/create")).pack(pady=18)
            api=field(popup,"API key","")
            secret=field(popup,"Shared secret","")
            note=label(popup,"Подтверди вход в браузере",13,muted)
            note.pack(pady=5)
            pending={}
            def connect():
                try:
                    if not pending:
                        c=dict(api=api.get().strip(),secret=secret.get().strip())
                        token=last_api(c,"auth.getToken")["token"]
                        pending.update(c,token=token)
                        webbrowser.open("https://www.last.fm/api/auth/?"+urlencode(dict(api_key=c["api"],token=token)))
                        go.configure(text="Я подтвердил вход")
                    else:
                        session=last_api(pending,"auth.getSession",token=pending["token"])["session"]
                        cfg.update(api=pending["api"],secret=pending["secret"],session=session["key"],lastName=session["name"])
                        save(cfg)
                        last.configure(text="Отключить Last.fm · "+session["name"])
                        popup.destroy()
                except Exception:
                    note.configure(text="Проверь ключи и подтверждение")
                    pending.clear()
                    go.configure(text="Открыть Last.fm")
            go=button(popup,"Открыть Last.fm",connect,True)
            go.pack(pady=8)
        last=button(controls,"Отключить Last.fm · "+cfg.get("lastName","") if cfg.get("session") else "Подключить Last.fm",auth)
        last.pack(anchor="w",pady=10)

        def toggle():
            nonlocal worker,stop
            if worker:
                stop.set()
                start.configure(state="disabled",text="Остановка…")
                return
            value=link.get().strip()
            match=re.fullmatch(r"(https://[\w.:-]+)/np/([\w-]+)/?",value)
            if value and not match:
                switch(2)
                status.configure(text="Проверь ссылку HideMusic")
                return
            app_id=discord_id.get().strip()
            if dc.get() and not re.fullmatch(r"[0-9]{17,20}",app_id):
                switch(2)
                dc_note.configure(text="Введи Application ID из Developer Portal")
                status.configure(text="Проверь Discord Application ID")
                return
            if not (match or lb.get().strip() or cfg.get("session") or dc.get()):
                switch(2)
                start.configure(text="Запустить")
                status.configure(text="Подключи хотя бы один сервис")
                return
            cfg.update(server=match[1] if match else "",token=match[2] if match else "",lb=lb.get().strip(),discord=dc.get(),discordApp=app_id if app_id.isdigit() else "")
            cfg.setdefault("device","pc-"+uuid.uuid4().hex)
            save(cfg)
            switch(0)
            show_history([])
            for service,key in (("HideMusic","token"),("Last.fm","session"),("ListenBrainz","lb")):
                rows[service].configure(text="Ожидание" if cfg.get(key) else "Не подключён",text_color=muted)
            for widget in (link,lb,last,discord_toggle,discord_id):
                widget.configure(state="disabled")
            stop=threading.Event()
            worker=threading.Thread(target=deliver,args=(cfg.copy(),stop),daemon=True)
            worker.start()
            start.configure(text="Остановить")
            status.configure(text="Слежу за плеером")
        previous_tray=None
        def tick():
            nonlocal worker,tick_id,previous_tray
            if worker and not worker.is_alive():
                worker=None
                for row in rows.values():
                    row.configure(text="Остановлено",text_color=muted)
                for widget in (link,lb,last,discord_toggle,discord_id):
                    widget.configure(state="normal")
                start.configure(state="normal",text="Запустить")
                events.put(("status","Скробблер остановлен"))
                events.put(("song",None))
            while not events.empty():
                kind,v=events.get()
                if kind=="tray":
                    if v=="exit":
                        close()
                        return
                    if v=="toggle":
                        if not worker or not stop.is_set():
                            toggle()
                            if not worker:restore()
                    elif v=="lost":
                        if not quitting:restore()
                    else:
                        restore()
                        switch(v)
                elif kind=="status":
                    status.configure(text=v)
                elif kind=="delivery":
                    service,message=v
                    if service=="Discord":
                        dc_note.configure(text=message)
                    elif service=="История":
                        if message!="Доставлено":
                            status.configure(text="Нет подтверждения · повтор через 20 секунд")
                    elif service in rows:
                        rows[service].configure(text=message,text_color=amber if message=="Доставлено" else ("#9d311c" if journal else "#ff9d87"))
                elif kind=="players":
                    cfg["seen_players"]=v
                    save(cfg)
                elif kind=="history":
                    show_history(v)
                    if v and all(x[2] for x in v):
                        status.configure(text="Сохранено в "+time.strftime("%H:%M",time.localtime(v[0][0])))
                elif kind=="song":
                    paint(v or {})
            settings_status.configure(text=status.cget("text"))
            settings_start.configure(text="Остановить" if worker else "Сохранить и запустить",state=start.cget("state"))
            state_title.configure(text="Отправка включена" if worker else "Отправка выключена")
            signature=(bool(worker),bool(stop and stop.is_set()))
            if tray_ready.is_set() and signature!=previous_tray:
                try:
                    tray.title="HideMusic · "+("Остановка" if worker and stop.is_set() else "Скробблинг включён" if worker else "Остановлен")
                    tray.update_menu()
                    previous_tray=signature
                except Exception:
                    tray_ready.clear()
                    restore()
            tick_id=root.after(200,tick)
        def close():
            nonlocal quitting
            quitting=True
            if tray_ready.is_set():
                tray.stop()
                tray_ready.clear()
            if stop:
                stop.set()
            if worker and worker.is_alive():
                root.withdraw()
                root.after(250,close)
            else:
                root.destroy()
        def hide():
            if tray_ready.is_set():
                root.withdraw()
            else:
                close()
        root.protocol("WM_DELETE_WINDOW",hide)
        switch(current_page)
        if draft:
            for entry,value in zip((link,lb),draft[:2]):
                entry.delete(0,"end")
                entry.insert(0,value)
            dc.set(draft[2])
            status.configure(text=draft[3])
            start.configure(text=draft[4],state="disabled" if worker and stop.is_set() else "normal")
            for key,value in draft[5].items():
                rows[key].configure(text=value,text_color=amber if value=="Доставлено" else muted)
            if worker:
                for widget in (link,lb,last,discord_toggle,discord_id):
                    widget.configure(state="disabled")
        tick()
        if draft:
            return
        if "--tray-test" in sys.argv:
            def test_hide():
                assert tray_ready.is_set()
                hide()
                assert root.state()=="withdrawn"
                tray.menu.items[2](tray)
            def test_open():
                assert root.state()!="withdrawn" and current_page==2
                tray.menu.items[1](tray)
            def test_exit():
                assert current_page==1
                Path(CONFIG.parent,"tray-ok").write_text("ok")
                tray.menu.items[-1](tray)
            root.after(1000,test_hide)
            root.after(1700,test_open)
            root.after(2400,test_exit)
            root.after(5000,close)
        elif "--smoke" in sys.argv:
            root.after(150,lambda:switch(1))
            root.after(350,lambda:switch(2))
            root.after(550,lambda:switch(0))
            root.after(850,close)
        elif cfg.get("auto",True) and (cfg.get("token") or cfg.get("session") or cfg.get("lb") or (cfg.get("discord") and cfg.get("discordApp"))):
            toggle()
    theme=cfg.get("theme","Эфир")
    build(theme if theme in themes else "Эфир")
    try:
        root.mainloop()
    finally:
        if tray_ready.is_set():tray.stop()
        tray_thread.join(timeout=2)


if __name__ == "__main__":
    main()
