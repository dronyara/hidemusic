"""Passive Ynison observer. No Telegram, audio download or playback commands."""
from dataclasses import dataclass
from pathlib import Path
import json
import logging
import os
import sqlite3
import time
import uuid


@dataclass
class Sample:
    track: str
    title: str
    artist: str
    album: str | None
    cover: str | None
    duration: float
    position: float
    paused: bool
    device: str
    index: int
    speed: float = 1.0

    def listening(self, started):
        # Directly consumable as musicbot.nowplaying.Listening(**fields).
        return dict(title=self.title, artist=self.artist, album=self.album, cover=self.cover,
                    duration=round(self.duration), position=round(self.position, 2),
                    playing=not self.paused and self.position < self.duration,
                    played_at=started, platform="Яндекс Музыка")


class Journal:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS history(play TEXT PRIMARY KEY, track TEXT, started INTEGER, payload TEXT);
            CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), state TEXT);
            CREATE TABLE IF NOT EXISTS current(id INTEGER PRIMARY KEY CHECK(id=1), updated REAL, payload TEXT);
        """)
        row = self.db.execute("SELECT state FROM checkpoint").fetchone()
        self.state = json.loads(row[0]) if row else None
        self.gap()

    def gap(self):
        self.last = None
        with self.db:
            self.db.execute("DELETE FROM current")

    def feed(self, sample, tick, wall):
        s = self.state
        same = s and s["track"] == sample.track
        if same:
            # A seek or a device handoff alone cannot create a new listen.
            near_end = s["pos"] >= max(s["duration"] - 6, s["duration"] * .9)
            repeat = (s["device"] == sample.device and sample.position <= 4 and
                      ((near_end and s["pos"] > 5) or s["index"] != sample.index))
            same = not repeat
        if not same:
            s = self.state = dict(track=sample.track, play=uuid.uuid4().hex,
                                  heard=0., started=int(wall), counted=False)
        elif self.last is not None and not s["paused"] and s["device"] == sample.device:
            elapsed = tick - self.last
            delta = sample.position - s["pos"]
            if 0 < elapsed <= 4 and 0 < delta <= elapsed * s["speed"] + .75:
                s["heard"] += min(delta, elapsed * s["speed"])
        self.last = tick
        s.update(pos=sample.position, duration=sample.duration, paused=sample.paused,
                 device=sample.device, index=sample.index, speed=sample.speed)
        logged = False
        with self.db:
            if (not s["counted"] and sample.duration >= 30 and sample.artist and sample.title
                    and s["heard"] >= min(240, sample.duration / 2)):
                entry = sample.listening(s["started"])
                entry.update(playing=False, position=None)
                logged = bool(self.db.execute("INSERT OR IGNORE INTO history VALUES(?,?,?,?)",
                    (s["play"],sample.track,s["started"],json.dumps(entry))).rowcount)
                s["counted"] = True
            self.db.execute("INSERT OR REPLACE INTO checkpoint VALUES(1,?)", (json.dumps(s),))
            self.db.execute("INSERT OR REPLACE INTO current VALUES(1,?,?)",
                            (wall,json.dumps(sample.listening(s["started"]))))
        return logged


def current(db, now):
    row = db.execute("SELECT updated,payload FROM current WHERE id=1").fetchone()
    if row and 0 <= now-row[0] <= 5:
        return json.loads(row[1])
    return None


def snapshot(state, metadata, now_ms):
    from yandex_music.ynison.playback import ItemType
    item, status, device = state.current_item, state.status, state.active_device
    if not item or item.type != ItemType.TRACK or not device or device.is_offline:
        return None
    track_id = str(item.id).split(":")[0]
    duration = status.duration_ms or item.duration_ms or metadata.get("duration", 0)
    if not track_id or duration <= 0:
        return None
    pos = min(duration, max(0, status.get_position_ms(now_ms)))
    return Sample(track_id, metadata.get("title") or item.title, metadata.get("artist",""),
                  metadata.get("album"), metadata.get("cover") or
                  (item.cover_url.replace("%%","600x600") if item.cover_url else None),
                  duration / 1000, pos / 1000, status.paused, device.id,
                  state.queue.current_index, status.speed)


def lookup(api, track_id, album_id):
    tracks = api.tracks([track_id], with_positions=False, timeout=6)
    t = next(t for t in tracks if str(t.id) == track_id)
    albums = t.albums or []
    album = next((a for a in albums if str(a.id) == album_id), albums[0] if albums else None)
    return dict(title=t.title, artist=", ".join(a.name for a in t.artists or [] if a.name),
                album=album.title if album else None, duration=t.duration_ms or 0,
                cover=t.get_cover_url("600x600") if t.cover_uri else None)


def observe(client, api, journal):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from yandex_music.ynison.playback import ConnectionState, ItemType
    gap = Event()
    client.on_connection(lambda _: gap.set())
    cache, retry = {}, {}
    pending = None
    with ThreadPoolExecutor(max_workers=1) as pool, client.session(timeout=25):
        while True:
            tick = time.monotonic()
            if gap.is_set():
                gap.clear()
                journal.gap()
            connection = client.connection_state
            if connection == ConnectionState.DISCONNECTED:
                raise RuntimeError("session ended")
            state = client.playback_state if connection == ConnectionState.PASSIVE else None
            item = state.current_item if state else None
            if pending and pending[1].done():
                key, future = pending
                pending = None
                try:
                    cache[key] = future.result()
                    if len(cache) > 200:
                        cache.pop(next(iter(cache)))
                except Exception:
                    retry[key] = tick + 20
                    print("Нет метаданных. Повтор через 20 секунд.", flush=True)
            sample = None
            if item and item.type == ItemType.TRACK:
                key = (str(item.id).split(":")[0], str(item.album_id or ""))
                if key not in cache and not pending and retry.get(key, 0) <= tick:
                    pending = key, pool.submit(lookup, api, *key)
                sample = snapshot(state, cache.get(key, {}), int(time.time()*1000))
            if sample and not gap.is_set():
                journal.feed(sample, tick, time.time())
            else:
                journal.gap()
            time.sleep(.8)


def main():
    import sys
    from contextlib import redirect_stdout
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    output = sys.stdout
    with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
        from yandex_music import Client
        from yandex_music.ynison import YnisonClient

        if sys.argv[1] == "check":
            assert callable(Client.device_auth)
            return
        if sys.argv[1] == "auth":
            if output.isatty():
                raise RuntimeError()
            def display(code):
                print(json.dumps([code.verification_url, code.user_code]), file=output, flush=True)
            token = Client().device_auth(display, device_name="HideMusic", timeout=180).access_token
            print(json.dumps(token), file=output, flush=True)
            return
        token = json.loads(sys.stdin.readline())
        journal = Journal(sys.argv[2])
        observe(YnisonClient(token, device_title="HideMusic", protocol="v1"), Client(token), journal)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(1) from None
