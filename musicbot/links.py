import re

# (kind, pattern) — checked in order, the first match wins. The kind starts with the source code.
_PATTERNS = [
    ("yt_track", re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/)|youtu\.be/)([\w-]{11})")),
    ("yt_playlist", re.compile(r"youtube\.com/playlist\?(?:.*&)?list=([\w-]+)")),
    ("sp_track", re.compile(r"open\.spotify\.com/(?:intl-[\w-]+/)?track/(\w+)")),
    ("sp_album", re.compile(r"open\.spotify\.com/(?:intl-[\w-]+/)?album/(\w+)")),
    ("sp_playlist", re.compile(r"open\.spotify\.com/(?:intl-[\w-]+/)?playlist/(\w+)")),
    ("dz_track", re.compile(r"deezer\.com/(?:\w{2}/)?track/(\d+)")),
    ("dz_album", re.compile(r"deezer\.com/(?:\w{2}/)?album/(\d+)")),
    ("dz_playlist", re.compile(r"deezer\.com/(?:\w{2}/)?playlist/(\d+)")),
    # SoundCloud and Bandcamp pages are opened by their full URL.
    ("sc_page", re.compile(r"(https?://(?:www\.|m\.)?soundcloud\.com/[\w-]+/[\w/-]+)")),
    ("bc_page", re.compile(r"(https?://[\w-]+\.bandcamp\.com/(?:track|album)/[\w-]+)")),
    ("vk_track", re.compile(r"vk\.(?:com|ru)/\S*?audio(-?\d+_\d+)")),
]

# Short links that have to be followed to find out what they point to.
SHORT_LINK = re.compile(r"https?://(?:link\.deezer\.com|deezer\.page\.link|on\.soundcloud\.com|spotify\.link)/\S+")


# Apple Music: «.../album/name/123?i=456» (a song in an album) or «.../song/name/456». Country, song id.
APPLE_SONG = re.compile(r"music\.apple\.com/(\w{2})/(?:album/[^\s?]+\?(?:\S*&)?i=(\d+)|song/(?:[^\s/?]+/)?(\d+))")
APPLE_ANY = re.compile(r"music\.apple\.com/\S+")


def apple_song(text: str) -> tuple[str, str] | None:
    """(country, song id) of an Apple Music song link."""
    if match := APPLE_SONG.search(text):
        return match.group(1), match.group(2) or match.group(3)
    return None


def parse_link(text: str) -> tuple[str, str] | None:
    for kind, pattern in _PATTERNS:
        if match := pattern.search(text):
            return kind, match.group(1)
    return None
