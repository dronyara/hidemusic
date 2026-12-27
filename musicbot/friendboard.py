"""Six friends per page, sent as one Telegram article."""
import asyncio
import io
import logging
import time
from collections import OrderedDict
from PIL import Image
from dataclasses import dataclass

from aiogram.types import (
    InlineQueryResultArticle, InputMediaPhoto, InputRichBlockPhoto, InputRichBlockSlideshow,
    InputRichMessage, InputRichMessageContent,
)

from . import cards, layout, platforms, poster
from .models import fmt_duration
from .nowplaying import Listening

log = logging.getLogger(__name__)
TITLE = "Что слушают друзья"
SIZE = 6


@dataclass
class Slot:
    name: str
    platform: str
    song: Listening | None = None
    cover: bytes | None = None
    avatar: bytes | None = None


def small_cover(data):
    image = cards._open(data)
    if not image:
        return None
    image.thumbnail((512, 512))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def details(slot):
    song = slot.song
    if not song:
        return "Нет данных о треке", "", None
    duration = max(0, song.duration or 0)
    pos = max(0, song.position) if song.playing and song.position is not None else None
    stamp = fmt_duration(duration) if duration else ""
    progress = None
    if pos is not None:
        if duration:
            pos = min(pos, duration)
            progress = pos / duration
        elapsed = fmt_duration(int(pos)) if pos >= 1 else "0:00"
        stamp = elapsed + (" / " + stamp if stamp else "")
    elif song.playing and stamp:
        stamp = "–:–– / " + stamp
    return song.title, stamp, progress


def fields(slots, page, pages, style, name):
    playing = sum(bool(s.song and s.song.playing) for s in slots)
    subtitle = f"Сейчас слушают · {playing} из {len(slots)}" if slots else "Добавь друзей во вкладке «Друзья»"
    if pages > 1:
        subtitle += f"   ·   {page}/{pages}"
    return dict(name=name, subtitle=subtitle, heading=style["title"] or TITLE)


def list_rows(slots, style, urls=False):
    for slot in slots:
        title, stamp, _ = details(slot)
        song = slot.song
        yield dict(title=f"{slot.name} · {slot.platform}",
                   subtitle=f"{title} — {song.artist}" if song else title,
                   value=(stamp if song.playing else "Недавно") if song and style["showCounts"] else "",
                   picture=(song.cover if song else None) if urls else slot.cover)


def render_page(slots, page, pages, style=None, name="Я", avatar=None, background=None, badge=None):
    jpeg = _portrait(slots, page, pages, style, name, avatar, background, badge)
    if pages <= 1 or (style and style.get("elements") == []) or (style and (style.get("theme") == "xp" or style.get("theme") in poster.amp.THEMES)):
        return jpeg
    # Keep the header and footer outside the mobile crop and page dots.
    with Image.open(io.BytesIO(jpeg)) as image:
        w, h = image.size
        size, top = 1518, 30
        left = (size-w)//2
        square = Image.new("RGB",(size,size))
        square.paste(image,(left,top))
        if left:  # Free layouts keep their original portrait coordinates.
            square.paste(image.crop((0,0,1,h)).resize((left,h)), (0,top))
            square.paste(image.crop((w-1,0,w,h)).resize((left,h)), (size-left,top))
        square.paste(square.crop((0,top,size,top+1)).resize((size,top)))
        square.paste(square.crop((0,h+top-1,size,h+top)).resize((size,size-h-top)),(0,h+top))
        out = io.BytesIO()
        square.resize((h,h), Image.Resampling.LANCZOS).save(out, "JPEG", quality=95, subsampling=0)
        return out.getvalue()


def _portrait(slots, page, pages, style, name, avatar, background, badge):
    style = poster.normalize(style)
    cover = next((s.cover for s in slots if s.cover), None)
    wide = pages > 1 and style["elements"] is None
    canvas_w = 1518 if wide else poster.W
    margin = 132 if wide else poster.PAD
    if style["theme"] in poster.amp.THEMES:
        return poster.amp.contacts(style,slots,page,pages,name)
    if style["theme"] == "xp":
        from . import xp_views
        return xp_views.contacts(style,slots,fields(slots,page,pages,style,name),avatar,badge,pages)
    p = poster.Poster(style, cover, background, width=canvas_w, margin=margin)
    if style["accent"] == "auto" and p.light:
        # Keep the cover hue but lift dark auto-colors for the small names.
        while cards._luminance(p.accent) < 0.4:
            p.accent = tuple(v + (255-v+5)//6 for v in p.accent)
    data = fields(slots, page, pages, style, name)
    if p.free:
        return p.render_free(data, dict(avatar=avatar, cover=cover),
                             {"list": [layout.Row(**r) for r in list_rows(slots, style)]}, badge)

    centered_face = p.center and style["showAvatar"] and avatar
    if centered_face and style["header"] == "bottom":
        # Leave room for the second line and footer in the centered header.
        p.style = {**style, "showAvatar": False}
        face = cards._open(avatar)
        if face:
            cards._paste(p.canvas, cards._circle(face, 96), (canvas_w//2-48, 1020))
    logo = cards._icon(badge.icon, 48) if badge and style["showBadge"] and style["showServiceIcons"] else None
    if logo:
        cards._paste(p.canvas, logo, (canvas_w-128, 40 if p.center or style["header"] == "bottom" else 96))
    p.header(name, avatar, data["subtitle"], None if logo else badge, name_size=36)
    y = (200 if style["header"] == "top" else poster.PAD) + (82 if centered_face and style["header"] == "top" else 0)
    if style["header"] == "bottom" and badge and style["showBadge"]:
        y += 14
    p.text(y, data["heading"], cards._font(800, 58), p.title)
    y += 98
    bottom = 1010 if centered_face and style["header"] == "bottom" else p.body_bottom
    step = (bottom - y) // SIZE
    side = max(104, step - 44)
    x = margin + side + 26
    right = canvas_w - margin
    draw = p.draw

    def label(left, top, value, size, width, color, weight=700, anchor="lm"):
        font = cards._font(weight, size)
        text = " ".join(str(value).split())[:100]
        draw.text((left, top), cards._fit(draw, text, font, width), font=font, fill=color, anchor=anchor)

    def service(slot, edge, cy, limit, recent):
        code = next((key for key, (title, _) in platforms.PLATFORMS.items()
                     if slot.platform.casefold() in (title.casefold(), key)), None)
        icon = cards._icon(platforms.icon(code), 36) if code and style["showServiceIcons"] else None
        if icon:
            cards._paste(p.canvas, icon, (edge-36, cy-18))
            if recent:
                label(edge-50, cy, "Недавно", 25, limit-50, p.body, anchor="rm")
                return 168
            return 36
        text = slot.platform + (" · Недавно" if recent else "")
        size = 23 if grid else 27
        label(edge, cy, text, size, limit, p.body, anchor="rm")
        return min(limit, draw.textlength(text, font=cards._font(700, size)))

    def progress_bar(left, edge, bar, progress):
        if progress is None or not style["showCounts"]:
            return
        draw.rounded_rectangle((left, bar, edge, bar+5), 3, (*p.title, 55))
        if progress:
            draw.rounded_rectangle((left, bar, left+max(2, int((edge-left)*progress)), bar+5), 3, p.accent)

    def nickname(slot, left, cy, width, color, size):
        if style["showFriendAvatars"]:
            face = cards._open(slot.avatar)
            diameter = 38 if grid else 32
            if face:
                face = cards._circle(face, diameter)
                cards._paste(p.canvas, face, (left, cy-diameter//2))
            else:
                draw.ellipse((left, cy-diameter//2, left+diameter, cy+diameter//2), (*p.title, 48))
                label(left+diameter//2, cy, slot.name[:1].upper(), 20, diameter, color, anchor="mm")
            left += diameter + 9
            width -= diameter + 9
        label(left, cy, slot.name, size, max(width, 10), color, 800)

    grid = style["friendLayout"] == "grid"
    gap = 24
    width = (canvas_w - 2*margin - gap)//2
    height = (bottom - y + gap)//3 - gap
    if grid:
        side = 112 if wide and height >= 260 else 96
        inset = side + 16
        for i in range(SIZE):
            left = margin + i%2*(width+gap)
            top = y + i//2*(height+gap)
            draw.rounded_rectangle((left, top, left+width, top+height), 26,
                                   (0, 0, 0, 76) if p.light else (255, 255, 255, 147))
            if i >= len(slots):
                label(left+width//2, top+height//2, "Свободный слот", 26, width-40, p.muted, anchor="mm")
    for i, slot in enumerate(slots):
        top = y + i * step
        song = slot.song
        live = song and song.playing
        title, stamp, progress = details(slot)
        art = cards._open(slot.cover)
        art = cards._square(art, side) if art else cards._placeholder(side, p.accent)
        art = art.convert("RGBA")
        if grid:
            left = margin + i%2*(width+gap) + 22
            top = y + i//2*(height+gap)
            edge = left + width - 44
            used = service(slot, edge, top+39, 178, False)
            nickname(slot, left, top+39, edge-left-used-12, p.accent if live else p.title, 30 if wide else 27)
            middle = top + height//2
            cards._paste(p.canvas, art, (left, middle-side//2))
            label(left+inset, middle-18, title, 34 if wide else 30, edge-left-inset, p.title, 800)
            if song:
                label(left+inset, middle+23, song.artist, 28 if wide else 25, edge-left-inset, p.body, 500)
                label(left, top+height-40, "Сейчас играет" if live else "Недавно", 23, 194,
                      p.accent if live else p.body)
                if style["showCounts"]:
                    label(edge, top+height-40, stamp, 23, 200, p.body, anchor="rm")
                    progress_bar(left, edge, top+height-16, progress)
            continue
        cards._paste(p.canvas, art, (margin, top))
        used = service(slot, right, top+14, 360, song and not live)
        nickname(slot, x, top+14, right-x-used-22, p.accent if live else p.body, 27)
        label(x, top+side//2, title, 32 if side < 110 else 37, right-x, p.title, 800)
        if song:
            label(x, top+side-14, song.artist, 25 if side < 110 else 28, right-x-(245 if style["showCounts"] else 0), p.body, 500)
            if style["showCounts"]:
                label(right, top+side-14, stamp, 26, 220, p.body, anchor="rm")
                progress_bar(x, right, top+side+6, progress)
    if not slots and not grid:
        for i in range(SIZE):
            top = y + i * step
            draw.rounded_rectangle((margin, top, margin+side, top+side),
                                   0, (*p.title, 22))
            label(x, top+side//2, f"Друг {i+1}", 34, right-x, p.muted)
    if wide and style["header"] == "top" and style["footer"]:
        draw.text((canvas_w//2, 1273), style["footer"], font=cards._font(700,28), fill=p.muted, anchor="mm")
    else:
        p.footer()
    return p.jpeg()


def article_for(ids, count):
    photos = [InputRichBlockPhoto(photo=InputMediaPhoto(media=file_id)) for file_id in ids]
    blocks = [InputRichBlockSlideshow(blocks=photos)] if len(photos) > 1 else photos
    return InlineQueryResultArticle(
        id="stat:friends", title=TITLE, description=f"На карточке: {count} · Страниц: {len(ids)}",
        input_message_content=InputRichMessageContent(rich_message=InputRichMessage(blocks=blocks)))


class FriendBoard:
    def __init__(self, friends):
        self.friends = friends
        self.cache = OrderedDict()
        # Reuse tracks across theme thumbnails, the editor and sharing.
        self.snapshots = OrderedDict()
        self.pending = {}
        self.slots = asyncio.Semaphore(10)

    async def _slot(self, uid, profile):
        source = {"statsfm": "Spotify", "listenbrainz": "ListenBrainz", "telegram": "HideMusic"}
        slot = Slot(profile.get("display") or profile["name"], source[profile["service"]])
        try:
            async with self.slots, asyncio.timeout(9):
                if profile["id"] == 0:
                    tracks = profile["tracks"] if "tracks" in profile else await self.friends._user_songs(await self.friends.sharing.db.get_user(uid), False)
                elif profile["service"] == "telegram":
                    tracks = await self.friends._telegram_songs(uid, profile, False)
                else:
                    tracks = await self.friends._music_songs(profile, False)
                if tracks:
                    slot.song = tracks[0]
                    slot.platform = slot.song.platform or slot.platform
                    if profile["service"] == "statsfm" and slot.platform.casefold() in ("stats.fm", "statsfm"):
                        slot.platform = "Spotify"
                    slot.song.cover = await self.friends.sharing.stats.artwork(slot.song, slot.platform)
                    if slot.song.cover:
                        async with asyncio.timeout(2):
                            raw = await self.friends.sharing.stats._fetch(slot.song.cover)
                            slot.cover = await asyncio.to_thread(small_cover, raw)
        except Exception:
            log.debug("Friend slot unavailable", exc_info=True)
        return slot

    async def _face(self, uid, profile):
        if profile["service"] != "telegram":
            return None
        try:
            async with asyncio.timeout(2.5):
                target = uid if not profile["id"] else await self.friends.avatar_target(uid, -profile["id"])
                if target:
                    return await self.friends.sharing.avatar(target)
        except Exception:
            log.debug("No friend avatar", exc_info=True)

    async def _collect(self, uid, profiles, owner, faces=False):
        people = profiles + ([owner] if owner else [])
        async def collect(p):
            if not faces:
                return await self._slot(uid, p)
            row, face = await asyncio.gather(self._slot(uid, p), self._face(uid, p))
            row.avatar = face
            return row
        rows = await asyncio.gather(*(collect(p) for p in people))
        mine = rows.pop() if owner else None
        rows.sort(key=lambda r: 0 if r.song and r.song.playing else 1 if r.song else 2)
        if profiles != await self.friends.profiles(uid):
            raise ValueError("Список друзей изменился. Обнови карточку.")
        return [mine, *rows] if mine else rows

    async def snapshot(self, uid, style=None, profiles=None, *, mine=None, stamp=None):
        if profiles is None:
            profiles = await self.friends.profiles(uid)
        owner = mine
        if owner is None and style and style.get("showSelf") is True:
            user = await self.friends.sharing.db.get_user(uid)
            owner, stamp = await self._owner(user, None)
        faces = bool(style and style.get("showFriendAvatars"))
        cache_key = (uid, owner["name"] if owner else None, faces, stamp)
        hit = self.snapshots.get(cache_key)
        if not hit or hit[1] != profiles or hit[0] < time.monotonic() or hit[2].cancelled():
            task = asyncio.create_task(self._collect(uid, profiles, owner, faces))
            self.snapshots[cache_key] = (time.monotonic()+20, profiles, task)
            self.snapshots.move_to_end(cache_key)
            while len(self.snapshots) > 12:
                self.snapshots.popitem(last=False)
        else:
            task = hit[2]
        try:
            rows = await asyncio.shield(task)
        except Exception:
            if self.snapshots.get(cache_key, (None, None, None))[2] is task:
                self.snapshots.pop(cache_key)
            raise
        return profiles, rows, max(1, (len(rows)+SIZE-1)//SIZE)

    async def _options(self, uid, user, raw=None):
        sharing = self.friends.sharing
        style = poster.normalize(raw or sharing.saved_style(user, "friends_style"))
        avatar, background, badge = await asyncio.gather(
            sharing.avatar(uid), sharing.background(uid), sharing.badge(user))
        return style, user.get("name") or "Я", avatar, background, badge

    async def preview(self, uid, raw, page=1):
        options = await self._options(uid, await self.friends.sharing.db.get_user(uid), raw)
        _, rows, pages = await self.snapshot(uid, options[0])
        page = min(max(1, page), pages)
        return await asyncio.to_thread(render_page, rows[(page-1)*SIZE:page*SIZE], page, pages, *options)

    async def _build(self, uid, user, rows, pages):
        options = await self._options(uid, user)
        images = []
        for i in range(pages):
            jpeg = await asyncio.to_thread(render_page, rows[i*SIZE:(i+1)*SIZE], i+1, pages, *options)
            images.append(jpeg)
        ids = await asyncio.gather(*(self.friends.sharing.stash_photo(uid, image) for image in images))
        return article_for(ids, len(rows))

    async def _owner(self, user, listening):
        tracks = await self.friends._user_songs(user, False, listening=listening)
        owner = dict(id=0, service="telegram", name=user.get("name") or "Я", tracks=tracks)
        if not tracks:
            return owner, None
        t = tracks[0]
        return owner, (t.title, t.artist, t.album, t.duration, t.cover, t.playing, t.platform,
                       int(t.position or 0) // 20 if t.playing else t.played_at)

    async def article(self, uid, *, quick=False, listening=None):
        sharing = self.friends.sharing
        user = await sharing.db.get_user(uid)
        style = poster.normalize(sharing.saved_style(user, "friends_style"))
        profiles = await self.friends.profiles(uid)
        if not profiles:
            return None
        mine, stamp = await self._owner(user, listening) if style.get("showSelf") else (None, None)
        bg = sharing.background_path(uid)
        key = (uid, stamp, tuple(p["id"] for p in profiles), user.get("friends_style"), user.get("name"),
               user.get("platform"), user.get("platform_name"), sharing.icon_version(uid),
               bg.stat().st_mtime_ns if bg.exists() else 0)
        cached = self.cache.get(uid)
        if cached and cached[0] > time.monotonic() and cached[1] == key and cached[2] == profiles:
            return cached[3]
        async def fresh():
            _, rows, pages = await self.snapshot(uid, style, profiles, mine=mine, stamp=stamp)
            result = await self._build(uid, user, rows, pages)
            if profiles != await self.friends.profiles(uid):
                raise ValueError("Список друзей изменился. Обнови карточку.")
            self.cache[uid] = (time.monotonic()+20, key, profiles, result)
            self.cache.move_to_end(uid)
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
            return result

        if key not in self.pending:
            task = asyncio.create_task(fresh())
            self.pending[key] = task
            def complete(done):
                self.pending.pop(key, None)
                if not done.cancelled() and done.exception():
                    log.warning("Friends refresh failed", exc_info=done.exception())
            task.add_done_callback(complete)
        task = self.pending[key]
        if (quick and cached and cached[1] == key and cached[2] == profiles
                and cached[0] + 40 > time.monotonic()):
            # Only reuse a recent page while its replacement is still rendering.
            done, _ = await asyncio.wait([task], timeout=0.55)
            if not done and profiles == await self.friends.profiles(uid):
                return cached[3]
        return await asyncio.shield(task)
