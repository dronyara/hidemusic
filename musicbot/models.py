from dataclasses import dataclass, field
from urllib.parse import quote_plus

# code -> (name, icon)
SOURCES: dict[str, tuple[str, str]] = {
    "yt": ("YouTube", "🔴"),
    "dz": ("Deezer", "🟣"),
    "sc": ("SoundCloud", "🟠"),
    "bc": ("Bandcamp", "🔷"),
    "sp": ("Spotify", "🟢"),
    "vk": ("VK", "🔵"),
}
# Catalogs without audio of their own: the sound is matched on YouTube.
MATCHED_ON_YOUTUBE = {"sp", "dz", "lf"}


def source_label(code: str) -> str:
    if code == "pod":
        return "Подкаст · YouTube"
    if code == "lf":
        return "🎧 Скробблер"
    name, icon = SOURCES[code]
    return f"{icon} {name}"


def fmt_duration(seconds: int | None) -> str:
    if not seconds:
        return "–:––"
    minutes, sec = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{sec:02}" if hours else f"{minutes}:{sec:02}"


def plural(n: int, forms: tuple[str, str, str]) -> str:
    """plural(5, ("трек", "трека", "треков")) -> "треков"."""
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


LINK_SOURCES: tuple[tuple[str, str], ...] = (
    ("auto", "Авто"),
    ("songlink", "Все площадки"),
    ("spotify", "Spotify"),
    ("ytmusic", "YT Music"),
    ("apple", "Apple Music"),
    ("yandex", "Яндекс"),
    ("soundcloud", "SoundCloud"),
    ("bandcamp", "Bandcamp"),
    ("vk", "VK"),
)
LINK_SOURCE_CODES = {code for code, _ in LINK_SOURCES}


@dataclass
class Track:
    source: str
    id: str
    title: str
    artist: str
    duration: int = 0
    cover: str | None = None
    album: str | None = None
    # Page to download from, for sources whose id alone is not enough (Bandcamp).
    url: str | None = None
    # Direct stream URL (VK only). Expires, so it is never persisted.
    stream_url: str | None = field(default=None, compare=False, repr=False)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    @property
    def full_title(self) -> str:
        return f"{self.artist} — {self.title}" if self.artist else self.title

    @property
    def web_url(self) -> str | None:
        if self.url:
            return self.url
        if self.source == "sp" and self.id:
            return f"https://open.spotify.com/track/{self.id}"
        if self.source in ("yt","pod") and self.id:
            return f"https://music.youtube.com/watch?v={self.id}"
        if self.source == "dz" and self.id:
            return f"https://www.deezer.com/track/{self.id}"
        return None

    def link_for(self, target: str | None = None) -> tuple[str, str] | None:
        """Returns (button_label, url) for the chosen link target, or None if unavailable."""
        target = target if target in LINK_SOURCE_CODES else "auto"
        q = quote_plus(f"{self.artist} {self.title}".strip() or self.title)
        if target == "auto":
            url = self.web_url
            return (self.link_label, url) if url else None
        if target == "songlink":
            if self.source == "sp" and self.id:
                return "🔗 Открыть трек", f"https://song.link/s/{self.id}"
            if self.source in ("yt","pod") and self.id:
                return "🔗 Открыть трек", f"https://song.link/y/{self.id}"
            if self.source == "dz" and self.id:
                return "🔗 Открыть трек", f"https://song.link/d/{self.id}"
            if self.url:
                return "🔗 Открыть трек", f"https://song.link/{self.url}"
            return "🔗 Открыть трек", f"https://song.link/search?q={q}"
        if target == "spotify":
            url = f"https://open.spotify.com/track/{self.id}" if self.source == "sp" and self.id else f"https://open.spotify.com/search/{q}"
            return "🔗 Открыть в Spotify", url
        if target == "ytmusic":
            url = f"https://music.youtube.com/watch?v={self.id}" if self.source == "yt" and self.id else f"https://music.youtube.com/search?q={q}"
            return "🔗 Открыть в YouTube Music", url
        if target == "apple":
            return "🔗 Открыть в Apple Music", f"https://music.apple.com/search?term={q}"
        if target == "yandex":
            return "🔗 Открыть в Яндекс Музыке", f"https://music.yandex.ru/search?text={q}"
        if target == "soundcloud":
            url = self.url if self.source == "sc" and self.url else f"https://soundcloud.com/search/sounds?q={q}"
            return "🔗 Открыть в SoundCloud", url
        if target == "bandcamp":
            url = self.url if self.source == "bc" and self.url else f"https://bandcamp.com/search?q={q}"
            return "🔗 Открыть в Bandcamp", url
        if target == "vk":
            return "🔗 Открыть в VK Музыке", f"https://vk.com/audio?q={q}"
        return None

    @property
    def link_label(self) -> str:
        names = {
            "sp": "Spotify",
            "yt": "YouTube Music",
            "dz": "Deezer",
            "sc": "SoundCloud",
            "bc": "Bandcamp",
            "vk": "VK",
        }
        name = names.get(self.source)
        return f"🔗 Открыть в {name}" if name else "🔗 Открыть трек"
