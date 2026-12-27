"""Private winter mail. Draw, composition and delivery are separate operations."""
import hashlib
import io
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite
from PIL import Image, ImageDraw, ImageFont, ImageOps

ART = Path(__file__).with_name("winter2027")
INDEX = ART / "index.json"
DESIGNS = json.loads(INDEX.read_text("utf8")) if INDEX.exists() else []
PRIZE = "Ты в числе семи победителей! Я напишу тебе насчёт подарка."
FIELDS = {"greeting": 240, "reply": 420, "prize": 100}


async def schema(c):
    await c.execute("CREATE TABLE IF NOT EXISTS letter_art27(uid INTEGER PRIMARY KEY, audio TEXT, art BLOB)")
    await c.execute("""CREATE TABLE IF NOT EXISTS letters27(
        uid INTEGER PRIMARY KEY, design INTEGER UNIQUE, greeting TEXT NOT NULL,
        reply TEXT DEFAULT '', prize TEXT NOT NULL, audio TEXT DEFAULT '', track TEXT DEFAULT '',
        status TEXT DEFAULT 'draft', touched INTEGER DEFAULT 0, message_id INTEGER)""")
    await c.execute("""CREATE TABLE IF NOT EXISTS prompts27(
        admin INTEGER, msg INTEGER, uid INTEGER, field TEXT, created INTEGER,
        PRIMARY KEY(admin,msg))""")


    await c.execute("""CREATE TABLE IF NOT EXISTS replacements27(
        removed INTEGER PRIMARY KEY, added INTEGER UNIQUE, admin INTEGER, changed_at INTEGER)""")


async def freeze(c):
    await schema(c)
    if await c.execute_fetchall("SELECT 1 FROM letters27 LIMIT 1"):
        return
    rows = await c.execute_fetchall(
        "SELECT user_id,wish FROM wishes_2027 JOIN users ON users.id=user_id WHERE banned=0")
    keys = [hashlib.sha256(" ".join(w.split()).encode()).hexdigest() for _, w in rows]
    for (uid, _), key in zip(rows, keys):
        account = hashlib.sha256(f"winter27:{uid}".encode()).hexdigest()
        matches = [i for i, t in enumerate(DESIGNS)
                   if (t["account"] == account if "account" in t
                       else t["match"] == key and keys.count(key) == 1)]
        n = matches[0] if len(matches) == 1 else None
        greeting = DESIGNS[n]["greeting"] if n is not None else "Счастья и хорошей музыки в новом году!"
        await c.execute("INSERT INTO letters27(uid,design,greeting,prize) VALUES(?,?,?,?)",
                        (uid, n, greeting, PRIZE))


@asynccontextmanager
async def transaction(path):
    async with aiosqlite.connect(path, timeout=10) as c:
        c.row_factory = aiosqlite.Row
        await c.execute("BEGIN IMMEDIATE")
        if not (await c.execute_fetchall("SELECT drawn_at FROM new_year_2027"))[0][0]:
            raise ValueError("Сначала выбери победителей")
        await freeze(c)
        yield c
        await c.commit()


async def rows(c):
    return [dict(r) for r in await c.execute_fetchall("""
        SELECT l.*,u.name,u.username,u.banned,w.winner,w.wish,w.pickup,a.art
        FROM letters27 l JOIN users u ON u.id=l.uid JOIN wishes_2027 w ON w.user_id=l.uid
        LEFT JOIN letter_art27 a ON a.uid=l.uid AND a.audio=l.audio
        ORDER BY design IS NULL, design,uid""")]


def find(group, uid):
    for r in group:
        if r["uid"] == uid:
            return r
    raise ValueError("Нет такого письма")


def ready(r):
    return bool(r["reply"] and r["greeting"] and r["audio"] and
                (not r["winner"] or r["prize"]))


def digest(group):
    snapshot = [dict(r, art=hashlib.sha256(r["art"]).hexdigest()) if r.get("art") else r
                for r in group]
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()[:20]


async def replacement(path, admin, uid, token=None):
    """Preview eligibility or confirm one random replacement under the draw lock."""
    import secrets
    async with transaction(path) as c:
        group = await rows(c)
        old = find(group, uid)
        if not old["winner"]:
            raise ValueError("Этот участник уже не в числе победителей")
        if any(r["status"] != "draft" for r in group):
            raise ValueError("Рассылка уже началась. Менять победителей нельзя.")
        removed = {r[0] for r in await c.execute_fetchall("SELECT removed FROM replacements27")}
        if len(removed) >= 2:
            raise ValueError("Обе замены уже использованы")
        choices = [r for r in group if not r["winner"] and not r["banned"] and r["uid"] not in removed]
        if not choices:
            raise ValueError("Нет участников для замены")
        if token is None:
            return old, digest(group), 2-len(removed)
        if digest(group) != token:
            raise ValueError("Список изменился. Открой письмо заново.")
        new = secrets.choice(choices)
        await c.execute("INSERT INTO replacements27 VALUES(?,?,?,?)",
                        (uid, new["uid"], admin, int(time.time())))
        await c.execute("UPDATE wishes_2027 SET winner=(user_id=?) WHERE user_id IN (?,?)",
                        (new["uid"], uid, new["uid"]))
        await c.execute("DELETE FROM prompts27 WHERE uid=? AND field='prize'", (uid,))
        return find(await rows(c), new["uid"])


async def claim(path, token):
    async with transaction(path) as c:
        group = await rows(c)
        if not group or digest(group) != token:
            raise ValueError("Список изменился. Проверь письма заново.")
        pending = [r for r in group if not r["banned"] and r["status"] in ("draft", "failed")]
        if not pending or any(not ready(r) for r in pending):
            raise ValueError("Нет готовой рассылки")
        await c.executemany("UPDATE letters27 SET status='queued', touched=? WHERE uid=?",
                            [(int(time.time()), r["uid"]) for r in pending])
        return pending


def body(r):
    parts = [r["greeting"], r["reply"]]
    if r["winner"]:
        parts.append(r["prize"])
    return "\n\n".join(filter(None, parts))


def wrap(text, font, width):
    lines = []
    widths = {ch: font.getlength(ch) for ch in set(text)}
    for line in text.split("\n"):
        line = line.strip()
        while line:
            length = 0
            for i, ch in enumerate(line):
                length += widths[ch]
                if length > width:
                    end = line.rfind(" ", 0, i+1)
                    if end <= 0:
                        end = max(i, 1)
                    lines.append(line[:end])
                    line = line[end:].lstrip()
                    break
            else:
                lines.append(line)
                break
        if not line:
            lines.append("")
    return lines


def thumbnail(raw, embedded=False):
    try:
        if embedded:
            from mutagen.id3 import ID3
            frames = ID3(io.BytesIO(raw)).getall("APIC")
            raw = next((f for f in frames if f.type == 3), frames[0]).data
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > 16000000:
                return None
            out = io.BytesIO()
            ImageOps.fit(im.convert("RGB"), (100,100), Image.Resampling.LANCZOS).save(out,"PNG")
            return out.getvalue()
    except Exception:
        return None


def picture(r, stage):
    """Render the approved VectorCraft exports. Full text also travels in the caption."""
    n = r["design"]
    if n is None:
        return None
    data = (ART / f"{3*n+stage:02}.png").read_bytes()
    if stage != 2:
        return data
    canvas = Image.open(io.BytesIO(data)).convert("RGBA").resize((780, 1688), Image.Resampling.LANCZOS)
    layer = Image.new("RGBA", canvas.size)
    pen = ImageDraw.Draw(layer)
    fontfile = str(ART / "MarckScript.ttf")
    for size in (38, 34, 30, 27, 25):
        font = ImageFont.truetype(fontfile, size, layout_engine=ImageFont.Layout.BASIC)
        lines = wrap(body(r), font, 574)
        advance = int(size * 1.17)
        if sum(advance if s else advance // 3 for s in lines) <= 394:
            break
    y = 520
    for i, line in enumerate(lines):
        if y + 2 * advance > 914 and i < len(lines)-1:
            line = "Продолжение под письмом…"
            pen.text((104, y), line, font=font, fill="#293448")
            break
        pen.text((104, y), line, font=font, fill="#202c40")
        y += advance if line else advance // 3
    font = ImageFont.truetype(fontfile, 31)
    title = r["track"] or "Трек пока не выбран"
    while font.getlength(title) > 445:
        title = title[:-2].rstrip() + "…"
    pen.text((230, 1230), title, font=font, fill="#202c40")
    canvas.alpha_composite(layer.rotate(-2, center=(104, 520), resample=Image.Resampling.BICUBIC))
    if r.get("art"):
        mask = Image.new("L", (400,400))
        ImageDraw.Draw(mask).ellipse((0,0,399,399), fill=255)
        canvas.paste(Image.open(io.BytesIO(r["art"])), (78,1178), mask.resize((100,100),Image.Resampling.LANCZOS))
    output = io.BytesIO()
    canvas.convert("RGB").save(output, "JPEG", quality=94)
    return output.getvalue()

