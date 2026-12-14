from dataclasses import dataclass, field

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
MATCHED_ON_YOUTUBE = {"sp", "dz"}


def source_label(code: str) -> str:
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
        if self.source == "yt" and self.id:
            return f"https://music.youtube.com/watch?v={self.id}"
        if self.source == "dz" and self.id:
            return f"https://www.deezer.com/track/{self.id}"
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
