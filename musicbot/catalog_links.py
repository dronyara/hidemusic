"""Metadata-only search. Every button opens the provider, never a download."""
import asyncio
import logging
from urllib.parse import quote, urlsplit

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .models import SOURCES, Track
from .sources import ranking

log = logging.getLogger(__name__)
SEARCH = {
    "dz": "https://www.deezer.com/search/",
    "yt": "https://www.youtube.com/results?search_query=",
    "bc": "https://bandcamp.com/search?item_type=t&q=",
}


def matches(original: Track, hit: Track) -> bool:
    title, credits = ranking.recording_parts(original)
    if not title or not credits or (title, credits) != ranking.recording_parts(hit):
        return False
    return not (original.duration and hit.duration and abs(original.duration-hit.duration) > 3)


async def alternatives(music, query: str, original: Track | None = None):
    query = " ".join(query.split())[:180]

    async def one(code):
        name = SOURCES[code][0]
        fallback = InlineKeyboardButton(text=f"Искать в {name}", url=SEARCH[code]+quote(query, safe=""))
        source = music.source(code)
        if not source or not getattr(source, "can_search", True):
            return fallback
        try:
            hits = await asyncio.wait_for(source.search(query), 2.5)
            for hit in ranking.prioritize(query, hits):
                if original and not matches(original, hit):
                    continue
                if not original and not set(ranking.words(query)) <= set(ranking.words(hit.full_title)):
                    continue
                url = hit.web_url
                if not url:
                    continue
                parts = urlsplit(url)
                domain = {"dz":"deezer.com", "yt":"youtube.com", "bc":"bandcamp.com"}[code]
                if parts.scheme != "https" or not ("." + (parts.hostname or "")).endswith("." + domain):
                    continue
                return InlineKeyboardButton(text=f"{name} · {hit.full_title[:48]}", url=url)
        except Exception as exc:
            log.info("Alternate catalog %s unavailable: %s", code, type(exc).__name__)
        return fallback

    buttons = await asyncio.gather(*(one(code) for code in SEARCH))
    return InlineKeyboardMarkup(inline_keyboard=[[b] for b in buttons])

