"""yt-dlp helpers shared by every source that downloads through it (YouTube, SoundCloud, Bandcamp)."""

from pathlib import Path
from typing import Callable

from yt_dlp import YoutubeDL

YDL_BASE = {
    "quiet": True,
    "no_warnings": True,
    "noprogress": True,
    # Lets yt-dlp solve YouTube's JS challenges with deno, if it is installed.
    "remote_components": ["ejs:github"],
}


def extract(url: str, *, flat: bool = False, **opts) -> dict:
    """Blocking metadata extraction."""
    params = {**YDL_BASE, **opts}
    if flat:
        params["extract_flat"] = "in_playlist"
    with YoutubeDL(params) as ydl:
        return ydl.extract_info(url, download=False)


def download(url: str, dest: Path, on_progress: Callable[[float], None]) -> Path:
    """Blocking: downloads the best audio stream as-is into `dest`."""

    def hook(status: dict) -> None:
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        if status["status"] == "downloading" and total:
            on_progress(min(status.get("downloaded_bytes", 0) / total, 1.0))

    opts = {
        **YDL_BASE,
        "format": "bestaudio/best",
        "outtmpl": str(dest / "source.%(ext)s"),
        "noplaylist": True,
        "progress_hooks": [hook],
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return Path(ydl.prepare_filename(info))
