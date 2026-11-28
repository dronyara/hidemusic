"""Ranking of YouTube search results.

YT Music's own order mixes originals with covers, slowed edits and random songs of the
same artist, and it doesn't know that «моргенштерн» is MORGENSHTERN. Here every candidate
gets a score: how well it matches the query comes first, popularity second.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from ..models import Track

_TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "і": "i", "ї": "i", "є": "e", "ґ": "g",
})
# Spelling differences between transliterations: kh/h, y/i, ph/f, doubled letters…
_SPELLING = [(re.compile(a), b) for a, b in [
    (r"kh", "h"), (r"ph", "f"), (r"[yj]", "i"), (r"w", "v"), (r"x", "ks"), (r"q", "k"), (r"c(?!h)", "k"), (r"(.)\1+", r"\1"),
]]
_WORD = re.compile(r"\w+")

# Versions nobody wants unless they ask for them (compared after simplify(), see below).
_VARIANT_WORDS = {
    "slowed", "sped", "nightcore", "reverb", "8d", "cover", "кавер", "karaoke", "караоке", "instrumental",
    "минус", "remix", "ремикс", "rmx", "live", "лайв", "tutorial", "разбор", "reaction", "реакция",
    "mashup", "мэшап", "boosted", "parody", "пародия", "speed", "spedup", "speedup", "урок", "lesson",
    "аккорды", "chords", "fingerstyle", "минусовка", "remake",
    "concert", "концерт", "emulation", "tribute", "трибьют", "fancam", "show", "шоу", "shorts",
}
# Phrases that mark a lesson or a cover rather than the song itself.
_VARIANT_PHRASES = ["как играть", "how to play", "на гитаре", "on guitar", "на пианино", "on piano",
                    "8-bit", "8 bit", "8bit", "eng version", "english version",
                    "originally performed", "in the style of", "made famous"]
_SOFT_VARIANT_WORDS = {"lyrics", "lyric", "текст", "клип", "hd", "4k"}
# A long video is a mix or a whole concert, unless that's what was asked for.
_LONG_VIDEO = 12 * 60
_LONG_WORDS = {"mix", "микс", "сборник", "album", "альбом", "full", "concert", "концерт", "podcast", "подкаст"}

# Junk in video titles: (Official Video), [Клип, 2016], (премьера клипа), | Lyrics…
_JUNK = re.compile(
    r"\s*[(\[【][^)\]】]*(?:official|video|клип|audio|lyric|текст|премьера|премьер|visuali[sz]er|music|mv|hd|4k|"
    r"full|album|official|звук|аудио|single|сингл|\d{4})[^)\]】]*[)\]】]|\s*\|.*$|\s+(?:official\s+(?:music\s+)?video|клип)\s*$",
    re.I,
)
_DASH = re.compile(r"\s+[-–—]\s+")
_TIGHT_DASH = re.compile(r"(?<=\w)\s*[-–—]\s*(?=\w)")


def simplify(text: str | None) -> str:
    """Lowercase latin without punctuation: «Скриптонит» -> "skriptonit", "Skryptonite" -> "skriptonite"."""
    text = (text or "").lower().translate(_TRANSLIT)
    for pattern, replacement in _SPELLING:
        text = pattern.sub(replacement, text)
    return text


_VARIANTS = {simplify(w) for w in _VARIANT_WORDS}
_SOFT_VARIANTS = {simplify(w) for w in _SOFT_VARIANT_WORDS}
_LONG = {simplify(w) for w in _LONG_WORDS}


def words(text: str | None) -> list[str]:
    return [simplify(w) for w in _WORD.findall((text or "").lower())]


def squash(text: str | None) -> str:
    return "".join(words(text))


def similar(a: str, b: str) -> float:
    """0..1 similarity of two simplified strings."""
    if a == b:
        return 1.0
    if len(a) >= 3 and (b.startswith(a) or a.startswith(b)):
        return 0.9
    ratio = SequenceMatcher(None, a, b).ratio()
    return ratio if ratio >= 0.75 else 0.0


def relevance(query_words: list[str], track: Track) -> float:
    """Share of the query found in the title and artist, tolerant to spelling and alphabet."""
    if not query_words:
        return 0.0
    candidate = words(f"{track.title} {track.artist}")
    if not candidate:
        return 0.0
    found = sum(max(similar(q, c) for c in candidate) for q in query_words)
    score = found / len(query_words)
    # The whole query appearing as one phrase ("дико например") is a strong sign.
    query = "".join(query_words)
    if len(query) >= 4 and (query in squash(f"{track.artist} {track.title}") or query in squash(f"{track.title} {track.artist}")):
        score += 0.3
    return score


def clean_video(title: str, channel: str) -> tuple[str, str, bool]:
    """"PHARAOH - Дико, например (Official Video)" -> ("Дико, например", "PHARAOH", is_reupload)."""
    title = _JUNK.sub("", title).strip() or title
    channel = re.sub(r"\s*-\s*Topic$|VEVO$", "", channel or "").strip()
    parts = _DASH.split(title, maxsplit=1)
    if len(parts) != 2:
        # "Кровосток-Биография": a dash without spaces, used by quick reuploads.
        parts = _TIGHT_DASH.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        artist, name = parts[0].strip(), _JUNK.sub("", parts[1]).strip() or parts[1].strip()
        if _is(name, channel) and not _is(artist, channel):
            artist, name = name, artist  # "Believer - Imagine Dragons" by Imagine Dragons
        # "Artist - Song" posted by a channel that is not the artist: somebody's reupload.
        return name, artist, bool(channel) and not _is(artist, channel)
    return title, channel, False


def _is(name: str, channel: str) -> bool:
    """Whether a channel is this artist's: same name, or the name inside the channel's ("PHARAOH" / "PHARAOH Official")."""
    a, b = squash(name), squash(channel)
    return bool(a and b) and (similar(a, b) >= 0.8 or a in b or b in a)


def views(text: str | None) -> float:
    """"411M" -> 411e6."""
    match = re.match(r"([\d.,]+)\s*([KMB]?)", (text or "").replace("\xa0", ""), re.I)
    if not match:
        return 0
    return float(match.group(1).replace(",", ".")) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[match.group(2).upper()]


@dataclass
class Candidate:
    track: Track
    views: float = 0
    is_song: bool = True     # an official audio track rather than a video upload
    top: bool = False        # YT Music's own "top result"
    artist_hit: bool = False  # one of the artist's top songs, for queries that name an artist
    reupload: bool = False   # a video posted by someone other than the artist
    raw_title: str = ""      # the video title before cleaning, where "(speed up)" and the like live
    position: int = 0


def score(candidate: Candidate, query_words: list[str]) -> float:
    track = candidate.track
    raw = f"{candidate.raw_title} {track.title} {track.artist}"
    title_words = set(words(raw))
    asked = set(query_words)
    unwanted = {w for w in title_words if w in _VARIANTS and w not in asked}
    unwanted |= {p for p in _VARIANT_PHRASES if p in raw.lower() and p not in " ".join(query_words)}
    soft = {w for w in title_words if w in _SOFT_VARIANTS and w not in asked}
    video = not candidate.is_song
    # "#баста#сансара#rap": shorts and fan uploads.
    hashtags = video and raw.count("#") >= 2
    # Uploaded as a "song" too: "Баста Сансара 2026", an hour long.
    long_mix = track.duration > _LONG_VIDEO and not (asked & _LONG)
    return (
        relevance(query_words, track) * 4
        + (1.0 if candidate.top else 0)
        # The artist's hits come in order of popularity: keep it.
        + (max(3.0 - candidate.position * 0.12, 1.0) if candidate.artist_hit else 0)
        + (0.4 if candidate.is_song else 0)
        - (2.0 if candidate.reupload else 0)
        + math.log10(candidate.views + 10) * 0.35
        - len(unwanted) * 1.5
        # "lyrics", "HD" on a song are just labels; on a video they mark somebody's reupload.
        - len(soft) * (1.0 if video else 0.2)
        - (2.5 if hashtags else 0)
        - (4.0 if long_mix else 0)
        - candidate.position * 0.02
    )


def _artists(track: Track) -> set[str]:
    return {squash(a) for a in re.split(r",|&|\bfeat\.?|\bft\.?|\bx\b", track.artist, flags=re.I) if squash(a)}


def rank(query: str, candidates: list[Candidate]) -> list[Track]:
    query_words = [w for w in words(query) if w]
    # Artists with official songs in the results; a video by anyone else is a reupload.
    song_artists = Counter(a for c in candidates if c.is_song for a in _artists(c.track))
    official = set(song_artists)

    def known(name: str, own: set[str] = frozenset()) -> bool:
        """An artist of the official songs here; `own` artists don't count themselves."""
        name = squash(name)
        return bool(name) and any(
            (name == o or SequenceMatcher(None, name, o).ratio() >= 0.85) and song_artists[o] - (o in own) >= 2
            for o in official
        )

    for candidate in candidates:
        track = candidate.track
        own = _artists(track) if candidate.is_song else set()
        if official and known(track.title, own) and not any(known(a, own) for a in _artists(track)):
            track.title, track.artist = track.artist, track.title  # "Believer - Imagine Dragons"
        if not candidate.is_song and official and not any(known(a) for a in _artists(track)):
            candidate.reupload = True

    scored = sorted(((score(c, query_words), c.track) for c in candidates), key=lambda item: -item[0])
    kept: list[tuple[str, set[str], Track]] = []
    for _, track in scored:
        title = squash(re.sub(r"\(.*?\)|\[.*?\]", "", track.title)) or squash(track.title)
        artists = _artists(track)
        # The same song again (any artist order, any upload): fill in what the better copy lacks.
        same = next((k for k in kept if k[0] == title and (k[1] & artists or not artists or not k[1])), None)
        if same:
            same[2].duration = same[2].duration or track.duration
            same[2].album = same[2].album or track.album
            continue
        kept.append((title, artists, track))
    return [track for _, _, track in kept]
