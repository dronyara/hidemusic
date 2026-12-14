"""Where a user listens to music: shown as a badge on their cards."""

from functools import lru_cache
from pathlib import Path

from .cards import Badge

ICONS = Path(__file__).with_name("assets") / "platforms"  # Simple Icons logos, see CREDITS.txt

# code -> (name, brand color). "custom": the user's own app with an uploaded icon and a name.
PLATFORMS: dict[str, tuple[str, tuple[int, int, int]]] = {
    "spotify": ("Spotify", (30, 215, 96)),
    "apple": ("Apple Music", (250, 45, 72)),
    "ytmusic": ("YouTube Music", (255, 0, 51)),
    "yandex": ("Яндекс Музыка", (255, 204, 0)),
    "soundcloud": ("SoundCloud", (255, 85, 0)),
    "vk": ("VK Музыка", (0, 119, 255)),
    "deezer": ("Deezer", (162, 56, 255)),
    "bandcamp": ("Bandcamp", (29, 160, 195)),
    "lane": ("Lane", (142, 142, 152)),
}
CUSTOM = "custom"
MAX_NAME = 24


@lru_cache(maxsize=16)
def icon(code: str) -> bytes | None:
    """The app's logo on a round badge; apps without one get their first letter on brand color."""
    path = ICONS / f"{code}.png"
    return path.read_bytes() if path.exists() else None


def has_icon(code: str) -> bool:
    return icon(code) is not None


def badge(db_user: dict, uploaded: bytes | None = None) -> Badge | None:
    code = db_user.get("platform")
    if code in PLATFORMS:
        name, color = PLATFORMS[code]
        return Badge(name, color, icon(code))
    if code == CUSTOM and (db_user.get("platform_name") or uploaded):
        return Badge(db_user.get("platform_name") or "Плеер", (142, 142, 152), uploaded)
    return None
