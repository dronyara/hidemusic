import re
import secrets
import time
from pathlib import Path

import aiosqlite

from .models import Track

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    source      TEXT    NOT NULL DEFAULT 'yt',
    quality     INTEGER NOT NULL DEFAULT 192,
    downloads   INTEGER NOT NULL DEFAULT 0,
    created_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    body TEXT NOT NULL,
    photo TEXT,
    status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','work','done')),
    UNIQUE(user_id,message_id)
);
CREATE INDEX IF NOT EXISTS feedback_queue ON feedback(status,id);
CREATE TABLE IF NOT EXISTS new_year_2027 (
    id INTEGER PRIMARY KEY CHECK(id=1),
    goal INTEGER NOT NULL CHECK(goal >= 7),
    drawn_at INTEGER,
    final_count INTEGER
);
INSERT OR IGNORE INTO new_year_2027(id, goal) VALUES(1, 10);
CREATE TABLE IF NOT EXISTS wishes_2027 (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    wish TEXT NOT NULL CHECK(length(wish) BETWEEN 1 AND 300),
    pickup TEXT NOT NULL DEFAULT '',
    winner INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS telegram_friends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender INTEGER NOT NULL REFERENCES users(id),
    recipient INTEGER NOT NULL REFERENCES users(id),
    accepted INTEGER NOT NULL DEFAULT 0,
    CHECK(sender != recipient)
);
CREATE UNIQUE INDEX IF NOT EXISTS telegram_pair ON telegram_friends(min(sender,recipient), max(sender,recipient));
CREATE INDEX IF NOT EXISTS telegram_sender ON telegram_friends(sender);
CREATE INDEX IF NOT EXISTS telegram_recipient ON telegram_friends(recipient);
CREATE TABLE IF NOT EXISTS music_friends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner INTEGER NOT NULL REFERENCES users(id),
    service TEXT NOT NULL,
    name TEXT NOT NULL COLLATE NOCASE,
    UNIQUE(owner,service,name)
);
CREATE TABLE IF NOT EXISTS tracks (
    key       TEXT PRIMARY KEY,
    source    TEXT    NOT NULL,
    id        TEXT    NOT NULL,
    title     TEXT    NOT NULL,
    artist    TEXT    NOT NULL,
    duration  INTEGER NOT NULL,
    cover     TEXT,
    album     TEXT
);
-- Telegram file_id of already uploaded audio, so repeats are instant.
CREATE TABLE IF NOT EXISTS inline_card_retry (
    token TEXT PRIMARY KEY, owner INTEGER NOT NULL, track_key TEXT NOT NULL,
    photo TEXT NOT NULL, quality INTEGER NOT NULL, second INTEGER NOT NULL, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS card_retry_time ON inline_card_retry(created);
CREATE TABLE IF NOT EXISTS files (
    key      TEXT    NOT NULL,
    quality  INTEGER NOT NULL,
    file_id  TEXT    NOT NULL,
    PRIMARY KEY (key, quality)
);
CREATE TABLE IF NOT EXISTS history (
    user_id  INTEGER NOT NULL,
    key      TEXT    NOT NULL,
    ts       INTEGER NOT NULL,
    PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    title       TEXT    NOT NULL,
    share_code  TEXT    UNIQUE,
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS playlist_tracks (
    playlist_id  INTEGER NOT NULL,
    key          TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    PRIMARY KEY (playlist_id, key)
);
CREATE INDEX IF NOT EXISTS playlists_by_user ON playlists (user_id);
CREATE TABLE IF NOT EXISTS friends (
    user_id     INTEGER NOT NULL,
    friend_id   INTEGER NOT NULL,
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (user_id, friend_id)
);
-- Every play in the Mini App and every download: the feed and the monthly recap are built from it.
CREATE TABLE IF NOT EXISTS listens (
    user_id  INTEGER NOT NULL,
    key      TEXT    NOT NULL,
    ts       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS listens_by_user ON listens (user_id, ts);
CREATE TABLE IF NOT EXISTS favorites (
    user_id  INTEGER NOT NULL,
    key      TEXT    NOT NULL,
    ts       INTEGER NOT NULL,
    PRIMARY KEY (user_id, key)
);
-- Tracks sent under a «сейчас слушаю» card: the «Карточки» list in the library.
CREATE TABLE IF NOT EXISTS card_tracks (
    user_id  INTEGER NOT NULL,
    key      TEXT    NOT NULL,
    ts       INTEGER NOT NULL,
    times    INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, key)
);
"""

# Columns added after the first release; created on start if an older database lacks them.
MIGRATIONS = [
    ("music_friends", "nickname", "TEXT"),
    ("tracks", "url", "TEXT"),
    ("users", "card_theme", "TEXT NOT NULL DEFAULT 'spotify'"),
    ("users", "card_attach", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "lastfm", "TEXT"),
    ("users", "lastfm_key", "TEXT"),
    ("users", "stat_source", "TEXT"),
    ("users", "name", "TEXT"),
    ("users", "username", "TEXT"),
    ("users", "invite_code", "TEXT"),
    ("users", "banned", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "last_seen", "INTEGER"),
    ("users", "statsfm", "TEXT"),
    ("users", "card_style", "TEXT"),
    ("users", "app_theme", "TEXT"),
    ("users", "seen_version", "TEXT"),
    ("users", "daily_mix", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "daily_hour", "INTEGER NOT NULL DEFAULT 9"),
    ("users", "daily_sent", "TEXT"),
    ("users", "daily_playlist", "INTEGER"),
    ("users", "listenbrainz", "TEXT"),
    ("users", "friends_style", "TEXT"),
    ("users", "stat_style", "TEXT"),
    ("users", "profile_style", "TEXT"),
    ("users", "platform", "TEXT"),
    ("users", "platform_name", "TEXT"),
    ("users", "push_token", "TEXT"),
    ("users", "pushed", "TEXT"),
    ("users", "last_device_song", "TEXT"),
    ("users", "daily_source", "TEXT"),
    ("users", "card_link", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "card_link_source", "TEXT NOT NULL DEFAULT 'auto'"),
    ("users", "card_lyrics", "INTEGER NOT NULL DEFAULT 0"),
]

CARD_FIELDS = ("card_theme", "card_attach", "card_link", "card_link_source", "card_lyrics", "card_style")
MIGRATIONS += [
    ("users", "second_" + name, ddl)
    for table, name, ddl in MIGRATIONS if table == "users" and name in CARD_FIELDS
]
MIGRATIONS.append(("users", "second_enabled", "INTEGER NOT NULL DEFAULT 0"))


def card_user(user: dict, second: bool) -> dict:
    if not second:
        return user
    return {**user, **{name: user["second_" + name] for name in CARD_FIELDS}}


USER_FIELDS = {"source", "quality", "card_theme", "card_attach", "card_link", "card_link_source", "card_lyrics",
               "lastfm", "lastfm_key", "stat_source", "statsfm", "listenbrainz", "banned", "card_style", "app_theme", "seen_version", "daily_mix", "daily_hour",
               "daily_sent", "daily_playlist", "stat_style", "friends_style", "profile_style", "platform", "platform_name",
               "push_token", "pushed", "last_device_song", "daily_source", "second_enabled"}
USER_FIELDS.update("second_" + name for name in CARD_FIELDS)


def _track(row: aiosqlite.Row) -> Track:
    return Track(
        source=row["source"], id=row["id"], title=row["title"], artist=row["artist"],
        duration=row["duration"], cover=row["cover"], album=row["album"], url=row["url"],
    )


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        assert self._conn, "Database.connect() was not called"
        return self._conn

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        # Earlier installs used "friends" for two incompatible schemas.
        columns = await self._conn.execute_fetchall("PRAGMA table_info(friends)")
        if {"id", "owner", "service", "name"} <= {row["name"] for row in columns}:
            await self._conn.execute("ALTER TABLE friends RENAME TO music_friends")
        await self._conn.executescript(SCHEMA)
        for table, column, ddl in MIGRATIONS:
            async with self._conn.execute(f"PRAGMA table_info({table})") as cur:
                columns = {row["name"] for row in await cur.fetchall()}
            if column not in columns:
                await self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        await self._conn.execute("CREATE INDEX IF NOT EXISTS idx_users_push_token ON users (push_token)")
        await self._conn.execute("CREATE INDEX IF NOT EXISTS idx_listens_ts ON listens (ts)")
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()

    # users
    async def get_user_if_exists(self, user_id: int) -> dict | None:
        async with self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_user(self, user_id: int) -> dict:
        if existing := await self.get_user_if_exists(user_id):
            return existing
        await self.conn.execute(
            "INSERT OR IGNORE INTO users (id, created_at) VALUES (?, ?)", (user_id, int(time.time()))
        )
        await self.conn.commit()
        async with self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cur:
            return dict(await cur.fetchone())

    async def set_user(self, user_id: int, **fields) -> None:
        assert fields.keys() <= USER_FIELDS
        sets = ", ".join(f"{name} = ?" for name in fields)
        await self.conn.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), user_id))
        await self.conn.commit()

    async def user_by_push_token(self, token: str) -> dict | None:
        async with self.conn.execute("SELECT * FROM users WHERE push_token = ?", (token,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def listenbrainz_users(self) -> list[str]:
        async with self.conn.execute("SELECT DISTINCT listenbrainz FROM users WHERE listenbrainz IS NOT NULL "
                                     "AND listenbrainz != '' AND NOT banned") as cur:
            return [row[0] for row in await cur.fetchall()]

    async def count_download(self, user_id: int) -> None:
        await self.conn.execute("UPDATE users SET downloads = downloads + 1 WHERE id = ?", (user_id,))
        await self.conn.commit()

    # tracks
    async def save_tracks(self, tracks: list[Track]) -> None:
        # Keeps known covers, durations and URLs when a poorer copy of the same track comes in.
        await self.conn.executemany(
            "INSERT INTO tracks (key, source, id, title, artist, duration, cover, album, url) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET "
            "title = excluded.title, artist = excluded.artist, "
            "duration = MAX(excluded.duration, tracks.duration), "
            "cover = COALESCE(excluded.cover, tracks.cover), album = COALESCE(excluded.album, tracks.album), "
            "url = COALESCE(excluded.url, tracks.url)",
            [(t.key, t.source, t.id, t.title, t.artist, t.duration, t.cover, t.album, t.url) for t in tracks],
        )
        await self.conn.commit()

    async def get_track(self, key: str) -> Track | None:
        async with self.conn.execute("SELECT * FROM tracks WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return _track(row) if row else None

    # uploaded files
    async def remember_card_button(self, token, owner, key, photo, quality, second):
        now = int(time.time())
        await self.conn.execute("DELETE FROM inline_card_retry WHERE created < ?", (now - 7*86400,))
        await self.conn.execute("INSERT INTO inline_card_retry VALUES(?,?,?,?,?,?,?)",
                                (token, owner, key, photo, quality, int(second), now))
        await self.conn.commit()

    async def card_button(self, token):
        async with self.conn.execute(
            "SELECT owner,track_key,photo,quality,second FROM inline_card_retry WHERE token=? AND created>=?",
            (token, int(time.time()) - 7*86400)
        ) as cur:
            row = await cur.fetchone()
            return tuple(row) if row else None

    async def get_file(self, key: str, quality: int) -> str | None:
        async with self.conn.execute(
            "SELECT file_id FROM files WHERE key = ? AND quality = ?", (key, quality)
        ) as cur:
            row = await cur.fetchone()
        return row["file_id"] if row else None

    async def set_file(self, key: str, quality: int, file_id: str) -> None:
        await self.conn.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (key, quality, file_id))
        await self.conn.commit()

    # history & favorites
    async def add_history(self, user_id: int, key: str) -> None:
        await self.conn.execute(
            "INSERT INTO history VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET ts = excluded.ts",
            (user_id, key, int(time.time())),
        )
        await self.conn.commit()

    async def get_history(self, user_id: int, limit: int = 100) -> list[Track]:
        return await self._library("history", user_id, limit)

    async def get_favorites(self, user_id: int, limit: int = 500) -> list[Track]:
        return await self._library("favorites", user_id, limit)

    async def add_card_track(self, user_id: int, key: str) -> None:
        """A track went out under a card: it counts as sent, so it's also in the history."""
        now = int(time.time())
        await self.conn.execute(
            "INSERT INTO card_tracks VALUES (?, ?, ?, 1) "
            "ON CONFLICT (user_id, key) DO UPDATE SET ts = excluded.ts, times = times + 1",
            (user_id, key, now),
        )
        await self.conn.execute(
            "INSERT INTO history VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET ts = excluded.ts",
            (user_id, key, now),
        )
        await self.conn.commit()

    async def get_card_tracks(self, user_id: int, limit: int = 200) -> list[Track]:
        return await self._library("card_tracks", user_id, limit)

    async def card_counts(self, user_id: int) -> tuple[int, int]:
        """(cards sent with a track, different tracks among them)."""
        async with self.conn.execute(
            "SELECT COALESCE(SUM(times), 0), COUNT(*) FROM card_tracks WHERE user_id = ?", (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0], row[1]

    async def _library(self, table: str, user_id: int, limit: int) -> list[Track]:
        async with self.conn.execute(
            f"SELECT t.* FROM {table} l JOIN tracks t ON t.key = l.key "
            "WHERE l.user_id = ? ORDER BY l.ts DESC LIMIT ?",
            (user_id, limit),
        ) as cur:
            return [_track(row) for row in await cur.fetchall()]

    async def is_favorite(self, user_id: int, key: str) -> bool:
        async with self.conn.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND key = ?", (user_id, key)
        ) as cur:
            return await cur.fetchone() is not None

    async def favorite_keys(self, user_id: int) -> set[str]:
        async with self.conn.execute("SELECT key FROM favorites WHERE user_id = ?", (user_id,)) as cur:
            return {row["key"] for row in await cur.fetchall()}

    async def toggle_favorite(self, user_id: int, key: str) -> bool:
        """Returns True if the track is now a favorite."""
        cur = await self.conn.execute("DELETE FROM favorites WHERE user_id = ? AND key = ?", (user_id, key))
        added = cur.rowcount == 0
        if added:
            await self.conn.execute("INSERT INTO favorites VALUES (?, ?, ?)", (user_id, key, int(time.time())))
        await self.conn.commit()
        return added

    # playlists
    async def create_playlist(self, user_id: int, title: str, keys: list[str] = ()) -> int:
        now = int(time.time())
        cur = await self.conn.execute(
            "INSERT INTO playlists (user_id, title, share_code, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, title[:100], secrets.token_urlsafe(6), now, now),
        )
        await self.conn.commit()
        if keys:
            await self.add_to_playlist(cur.lastrowid, list(keys))
        return cur.lastrowid

    async def list_playlists(self, user_id: int) -> list[dict]:
        async with self.conn.execute(
            "SELECT p.id, p.title, p.share_code, COUNT(pt.key) AS count FROM playlists p "
            "LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id "
            "WHERE p.user_id = ? GROUP BY p.id ORDER BY p.updated_at DESC",
            (user_id,),
        ) as cur:
            playlists = [dict(row) for row in await cur.fetchall()]
        for playlist in playlists:
            playlist["covers"] = await self._playlist_covers(playlist["id"])
        return playlists

    async def _playlist_covers(self, playlist_id: int, limit: int = 4) -> list[str]:
        async with self.conn.execute(
            "SELECT t.cover FROM playlist_tracks pt JOIN tracks t ON t.key = pt.key "
            "WHERE pt.playlist_id = ? AND t.cover IS NOT NULL ORDER BY pt.position",
            (playlist_id,),
        ) as cur:
            covers = [row["cover"] for row in await cur.fetchall()]
        return list(dict.fromkeys(covers))[:limit]

    async def get_playlist(self, playlist_id: int | None = None, *, share_code: str | None = None) -> dict | None:
        """The playlist with its tracks, by id or by share code."""
        column, value = ("share_code", share_code) if share_code else ("id", playlist_id)
        async with self.conn.execute(f"SELECT * FROM playlists WHERE {column} = ?", (value,)) as cur:
            row = await cur.fetchone()
        if not row:
            return None
        playlist = dict(row)
        async with self.conn.execute(
            "SELECT t.* FROM playlist_tracks pt JOIN tracks t ON t.key = pt.key "
            "WHERE pt.playlist_id = ? ORDER BY pt.position",
            (playlist["id"],),
        ) as cur:
            playlist["tracks"] = [_track(r) for r in await cur.fetchall()]
        playlist["covers"] = await self._playlist_covers(playlist["id"])
        return playlist

    async def add_to_playlist(self, playlist_id: int, keys: list[str]) -> int:
        """Appends tracks that aren't in the playlist yet; returns how many were added."""
        async with self.conn.execute(
            "SELECT COALESCE(MAX(position), 0) FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,)
        ) as cur:
            position = (await cur.fetchone())[0]
        added = 0
        for key in dict.fromkeys(keys):
            position += 1
            cur = await self.conn.execute(
                "INSERT OR IGNORE INTO playlist_tracks VALUES (?, ?, ?)", (playlist_id, key, position)
            )
            added += cur.rowcount
        await self._touch(playlist_id)
        return added

    async def clear_playlist(self, playlist_id: int) -> None:
        await self.conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
        await self._touch(playlist_id)

    async def daily_due(self, hour: int, today: str) -> list[dict]:
        async with self.conn.execute(
            "SELECT * FROM users WHERE daily_mix = 1 AND banned = 0 AND daily_hour = ? "
            "AND (daily_sent IS NULL OR daily_sent != ?)",
            (hour, today),
        ) as cur:
            return [dict(row) for row in await cur.fetchall()]

    async def remove_from_playlist(self, playlist_id: int, key: str) -> None:
        await self.conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ? AND key = ?", (playlist_id, key))
        await self._touch(playlist_id)

    async def reorder_playlist(self, playlist_id: int, keys: list[str]) -> None:
        await self.conn.executemany(
            "UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND key = ?",
            [(i, playlist_id, key) for i, key in enumerate(keys, 1)],
        )
        await self._touch(playlist_id)

    async def rename_playlist(self, playlist_id: int, title: str) -> None:
        await self.conn.execute("UPDATE playlists SET title = ? WHERE id = ?", (title[:100], playlist_id))
        await self._touch(playlist_id)

    async def delete_playlist(self, playlist_id: int) -> None:
        await self.conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
        await self.conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
        await self.conn.commit()

    async def _touch(self, playlist_id: int) -> None:
        await self.conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (int(time.time()), playlist_id))
        await self.conn.commit()

    # who the user is (names for friends and the feed), bans
    async def touch_user(self, user_id: int, name: str | None, username: str | None) -> None:
        await self.get_user(user_id)
        await self.conn.execute(
            "UPDATE users SET name = ?, username = ?, last_seen = ? WHERE id = ?",
            (name, username, int(time.time()), user_id),
        )
        await self.conn.commit()

    async def banned_ids(self) -> set[int]:
        async with self.conn.execute("SELECT id FROM users WHERE banned = 1") as cur:
            return {row["id"] for row in await cur.fetchall()}

    async def all_user_ids(self) -> list[int]:
        async with self.conn.execute("SELECT id FROM users WHERE banned = 0") as cur:
            return [row["id"] for row in await cur.fetchall()]

    # A scrobble is one listen, not the shared track or a downloaded file.
    async def scrobbles(self, uid, page=0, size=20):
        rows = await self.conn.execute_fetchall(
            "SELECT l.key,l.ts,t.artist,t.title FROM listens l JOIN tracks t ON t.key=l.key "
            "WHERE l.user_id=? AND t.source='lf' AND l.key GLOB 'lf:*' "
            "ORDER BY l.ts DESC,l.rowid DESC LIMIT ? OFFSET ?", (uid,size+1,page*size))
        return [dict(id=f"{r['ts']}.{r['key'][3:]}",ts=r["ts"],artist=r["artist"],title=r["title"])
                for r in rows[:size]], len(rows)>size

    async def delete_scrobbles(self, uid, ids):
        if not isinstance(ids,list) or not 1<=len(ids)<=20 or not all(
                isinstance(i,str) and re.fullmatch(r"[0-9]{1,10}\.[a-f0-9]{24}",i) for i in ids):
            raise ValueError("Выбери от 1 до 20 скробблов")
        args = [uid]
        for item in ids:
            ts, key = item.split(".")
            args.extend((int(ts),"lf:"+key))
        pairs = ",".join(["(?,?)"]*len(ids))
        cur = await self.conn.execute(
            "DELETE FROM listens WHERE user_id=? AND (ts,key) IN (VALUES "+pairs+") "
            "AND EXISTS(SELECT 1 FROM tracks t WHERE t.key=listens.key AND t.source='lf')",args)
        if cur.rowcount:
            await self.conn.execute("UPDATE users SET last_device_song=NULL WHERE id=?", (uid,))
        await self.conn.commit()
        return cur.rowcount

    # listens
    async def add_listen(self, user_id: int, key: str, at: int | None = None) -> None:
        await self.conn.execute("INSERT INTO listens VALUES (?, ?, ?)", (user_id, key, at or int(time.time())))
        await self.conn.commit()

    async def listens_since(self, user_id: int, since: int) -> list[Track]:
        async with self.conn.execute(
            "SELECT t.* FROM listens l JOIN tracks t ON t.key = l.key WHERE l.user_id = ? AND l.ts >= ?",
            (user_id, since),
        ) as cur:
            return [_track(row) for row in await cur.fetchall()]

    # admin
    async def stats(self, top_limit: int = 10) -> dict:
        now = int(time.time())
        queries = {
            "users": "SELECT COUNT(*) FROM users",
            "new_day": f"SELECT COUNT(*) FROM users WHERE created_at >= {now - 86400}",
            "new_week": f"SELECT COUNT(*) FROM users WHERE created_at >= {now - 7 * 86400}",
            "active_day": f"SELECT COUNT(*) FROM users WHERE last_seen >= {now - 86400}",
            "active_week": f"SELECT COUNT(*) FROM users WHERE last_seen >= {now - 7 * 86400}",
            "banned": "SELECT COUNT(*) FROM users WHERE banned = 1",
            "downloads": "SELECT COALESCE(SUM(downloads), 0) FROM users",
            "listens_day": f"SELECT COUNT(*) FROM listens WHERE ts >= {now - 86400}",
            "listens_week": f"SELECT COUNT(*) FROM listens WHERE ts >= {now - 7 * 86400}",
            "files": "SELECT COUNT(*) FROM files",
            "playlists": "SELECT COUNT(*) FROM playlists",
            "cards_sent": "SELECT COALESCE(SUM(times), 0) FROM card_tracks",
            "linked_statsfm": "SELECT COUNT(*) FROM users WHERE statsfm IS NOT NULL AND statsfm != ''",
            "linked_lb": "SELECT COUNT(*) FROM users WHERE listenbrainz IS NOT NULL AND listenbrainz != ''",
            "linked_push": "SELECT COUNT(*) FROM users WHERE push_token IS NOT NULL AND push_token != ''",
        }
        result = {}
        for name, sql in queries.items():
            async with self.conn.execute(sql) as cur:
                result[name] = (await cur.fetchone())[0]
        result["db_bytes"] = self.path.stat().st_size if self.path.exists() else 0
        async with self.conn.execute(
            "SELECT t.*, COUNT(*) AS plays FROM listens l JOIN tracks t ON t.key = l.key "
            f"WHERE l.ts >= {now - 7 * 86400} GROUP BY l.key ORDER BY plays DESC LIMIT ?",
            (top_limit,),
        ) as cur:
            result["top"] = [(_track(row), row["plays"]) for row in await cur.fetchall()]
        return result

    async def admin_users(self, query: str = "", limit: int = 15, offset: int = 0) -> tuple[list[dict], int]:
        q = query.strip().lstrip("@")
        where = ""
        params: list = []
        if q:
            if q.isdigit():
                where = "WHERE id = ? OR LOWER(COALESCE(name,'')) LIKE ? OR LOWER(COALESCE(username,'')) LIKE ?"
                like = f"%{q.lower()}%"
                params = [int(q), like, like]
            else:
                where = "WHERE LOWER(COALESCE(name,'')) LIKE ? OR LOWER(COALESCE(username,'')) LIKE ? OR LOWER(COALESCE(statsfm,'')) LIKE ?"
                like = f"%{q.lower()}%"
                params = [like, like, like]
        async with self.conn.execute(f"SELECT COUNT(*) FROM users {where}", params) as cur:
            total = (await cur.fetchone())[0]
        async with self.conn.execute(
            f"SELECT id, name, username, downloads, banned, last_seen, created_at, statsfm, listenbrainz, lastfm, "
            f"platform, push_token FROM users {where} ORDER BY COALESCE(last_seen, created_at) DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ) as cur:
            rows = [dict(row) for row in await cur.fetchall()]
        return rows, total

    async def find_user(self, query: str) -> dict | None:
        rows, _ = await self.admin_users(query, limit=1, offset=0)
        return rows[0] if rows else None

    async def clear_files_cache(self) -> int:
        cur = await self.conn.execute("DELETE FROM files")
        await self.conn.commit()
        return cur.rowcount
