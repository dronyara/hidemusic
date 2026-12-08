import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    spotify_client_id: str
    spotify_client_secret: str
    vk_token: str
    bot_api_url: str
    webapp_url: str
    web_host: str
    web_port: int
    tunnel: str
    storage_chat_id: int | None
    admin_ids: frozenset[int]
    lastfm_api_key: str
    discord_app_id: str
    ffmpeg: str
    data_dir: Path
    max_parallel: int
    max_per_user: int
    max_duration: int

    @property
    def spotify_enabled(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_client_secret)

    @property
    def vk_enabled(self) -> bool:
        return bool(self.vk_token)

    @property
    def max_file_mb(self) -> int:
        # The public Bot API caps uploads at 50 MB, a local Bot API server at 2 GB.
        return 2000 if self.bot_api_url else 50


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN не задан: скопируй .env.example в .env и впиши токен от @BotFather")
    return Config(
        bot_token=token,
        spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID", "").strip(),
        spotify_client_secret=os.getenv("SPOTIFY_CLIENT_SECRET", "").strip(),
        vk_token=os.getenv("VK_TOKEN", "").strip(),
        bot_api_url=os.getenv("BOT_API_URL", "").strip(),
        webapp_url=os.getenv("WEBAPP_URL", "").strip().rstrip("/"),
        web_host=os.getenv("WEB_HOST", "127.0.0.1").strip(),
        web_port=int(os.getenv("WEB_PORT", "8080")),
        tunnel=os.getenv("TUNNEL", "auto").strip().lower() or "auto",
        storage_chat_id=int(os.getenv("STORAGE_CHAT_ID")) if os.getenv("STORAGE_CHAT_ID", "").strip() else None,
        admin_ids=frozenset(int(i) for i in os.getenv("ADMIN_IDS", "").replace(",", " ").split() if i.strip()),
        lastfm_api_key=os.getenv("LASTFM_API_KEY", "").strip(),
        discord_app_id=os.getenv("DISCORD_APP_ID", "").strip(),
        ffmpeg=os.getenv("FFMPEG_PATH", "ffmpeg").strip() or "ffmpeg",
        data_dir=Path(os.getenv("DATA_DIR", "data")),
        max_parallel=int(os.getenv("MAX_PARALLEL_DOWNLOADS", "3")),
        max_per_user=int(os.getenv("MAX_DOWNLOADS_PER_USER", "2")),
        max_duration=int(os.getenv("MAX_TRACK_MINUTES", "30")) * 60,
    )
