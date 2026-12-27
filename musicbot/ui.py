"""Texts and inline keyboards. Everything the user sees lives here."""

from html import escape

from aiogram.types import InlineKeyboardButton as Button
from aiogram.types import InlineKeyboardMarkup, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .downloader import Progress
from . import VERSION
from .models import MATCHED_ON_YOUTUBE, SOURCES, Track, fmt_duration, plural, source_label
from .service import Session, PAGE_SIZE

QUALITIES = (128, 192, 320)
BATCH_LIMIT = 50
TRACKS = ("трек", "трека", "треков")


def bar(fraction: float, width: int = 10) -> str:
    filled = round(max(0.0, min(1.0, fraction)) * width)
    return "▰" * filled + "▱" * (width - filled)


# start / help
def welcome_text(name: str, user: dict, sources: list[str]) -> str:
    return (
        f"🎧 <b>Привет, {escape(name)}!</b>\n\n"
        "Найду и скачаю любой трек из\n"
        f"{'  ·  '.join(source_label(c) for c in sources)}\n\n"
        "🎧 Удобнее всего искать в приложении: кнопка ниже или «Музыка» слева от поля ввода\n"
        "✏️ А можно прямо тут: напиши название или кинь ссылку\n\n"
        f"<blockquote>Источник: {source_label(user['source'])}\n"
        f"Качество: <b>{user['quality']} kbps</b>\n"
        f"Скачано тобой: <b>{user['downloads']}</b></blockquote>"
    )


HELP_TEXT = (
    "❓ <b>Как это работает</b>\n\n"
    "<b>🔎 Поиск</b>\n"
    "Просто отправь название: <i>daft punk get lucky</i>. "
    "Под результатами переключай источник: YouTube, Deezer, SoundCloud.\n\n"
    "<b>🔗 Ссылки</b>\n"
    "YouTube, Spotify, Deezer, SoundCloud: трек, альбом или плейлист\n\n"
    "<b>💬 В любом чате</b>\n"
    "Напиши @бота и название: поиск сразу везде. С пустым запросом: карточка «сейчас слушаю», "
    "итоги месяца, топы и недавние треки (подключи stats.fm или ListenBrainz в приложении → Карточки)\n\n"
    "<b>💡 Фишки</b>\n"
    "• 🎤 отправь голосовое или видео, и я узнаю песню\n"
    "• ❤️ под треком добавляет его в избранное\n"
    "• 📥 альбом или плейлист можно скачать целиком\n"
    "• уже скачанные треки прилетают мгновенно\n\n"
    "<b>Команды</b>\n"
    "/start: главное меню\n"
    "/scrobbles: прослушивания и удаление скробблов\n"
    "/history: история загрузок\n"
    "/favorites: избранное\n"
    "/wrapped: итоги месяца\n"
    "/feedback — сообщить о баге или предложить идею\n"
    "/settings: источник и качество\n\n"
    f"<i>Версия {VERSION}</i>"
)


def menu_kb(webapp_url: str | None = None) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if webapp_url:
        b.button(text="🎧 Открыть приложение", web_app=WebAppInfo(url=webapp_url))
        b.button(text="🎁 Подарки от Дрона Мороза", web_app=WebAppInfo(url=f"{webapp_url.rstrip('/')}/?gifts=1"))
    b.button(text="🎧 Мои скробблы", callback_data="scb:p:0")
    b.button(text="🕘 История", callback_data="menu:history")
    b.button(text="❤️ Избранное", callback_data="menu:favorites")
    b.button(text="⚙️ Настройки", callback_data="menu:settings")
    b.button(text="❓ Помощь", callback_data="menu:help")
    if webapp_url:
        b.adjust(1, 1, 1, 2, 2)
    else:
        b.adjust(1, 2, 2)
    return b.as_markup()


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[Button(text="⬅️ В меню", callback_data="menu:home")]])


# track lists
def searching_text(query: str, source: str) -> str:
    return f"🔎 Ищу <b>{escape(query)}</b> в {source_label(source)}…"


_EMPTY = {
    "search": "Ничего не нашлось 😔\nПопробуй другой источник 👇",
    "collection": "Тут пусто 😔",
    "history": "Пока пусто: скачай что-нибудь, и оно появится тут 🎶",
    "favorites": "Пока пусто. Жми ❤️ под треком, чтобы сохранить его сюда",
}


def session_text(s: Session) -> str:
    if s.kind == "search":
        head = f"🔎 <b>{escape(s.title[:220])}</b>\n{source_label(s.source)}"
    else:
        head = f"<b>{escape(s.title[:220])}</b>"
    if s.failed:
        return f"{head}\n\n⚠️ Источник сейчас не отвечает. Попробуй другой 👇"
    if not s.tracks:
        return f"{head}\n\n{_EMPTY[s.kind]}"
    total = len(s.tracks)
    page = f"  ·  стр. {s.page + 1}/{s.pages}" if s.pages > 1 else ""
    lines = [f"{head}  ·  {total} {plural(total, TRACKS)}{page}", ""]
    for i, t in enumerate(s.page_tracks, s.page * PAGE_SIZE + 1):
        title = " ".join(t.title.split()) or "Без названия"
        artist = " ".join((t.artist or "").split())
        detail = artist
        if t.album and t.album != t.title:
            detail = " · ".join(filter(None, (artist, " ".join(t.album.split()))))
        lines.append(f"<b>{i}. {escape(title[:72] + ('…' if len(title)>72 else ''))}</b>  {fmt_duration(t.duration)}")
        if detail:
            lines.append(escape(detail[:84] + ('…' if len(detail)>84 else '')))
    return "\n".join(lines) + "\n\nВыбери номер трека ↓"


def session_kb(s: Session, sources: list[str]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    buttons = []
    for i, track in enumerate(s.page_tracks, s.page * PAGE_SIZE + 1):
        data = f"dl:{track.key}"
        if len(data.encode()) > 64:
            data = f"pick:{i}:{s.token}"
        buttons.append(Button(text=str(i), callback_data=data))
    for start in range(0, len(buttons), 4):
        b.row(*buttons[start:start+4])
    if s.pages > 1:
        b.row(
            Button(text="‹ Назад", callback_data=f"pg:{(s.page - 1) % s.pages}:{s.token}"),
            Button(text=f"{s.page + 1} / {s.pages}", callback_data="noop"),
            Button(text="Далее ›", callback_data=f"pg:{(s.page + 1) % s.pages}:{s.token}"),
        )
    if s.kind == "search" and len(sources) > 1:
        tabs = [
            Button(text=f"✅ {SOURCES[c][0]}" if c == s.source else source_label(c), callback_data=f"src:{c}:{s.token}")
            for c in sources
        ]
        for i in range(0, len(tabs), 3):
            b.row(*tabs[i:i + 3])
    if s.kind == "collection" and s.tracks:
        count = min(len(s.tracks), BATCH_LIMIT)
        b.row(Button(text=f"📥 Скачать все ({count})", callback_data=f"all:{s.token}"))
    if s.kind in ("history", "favorites"):
        b.row(Button(text="⬅️ В меню", callback_data="menu:home"))
    else:
        b.row(Button(text="✖️ Закрыть", callback_data=f"close:{s.token}"))
    return b.as_markup()


# settings
def settings_text(user: dict) -> str:
    return (
        "⚙️ <b>Настройки</b>\n\n"
        f"🎛 Приоритетный источник: {source_label(user['source'])}\n"
        f"🎚 Качество MP3: <b>{user['quality']} kbps</b>\n\n"
        "<i>Инлайн-поиск (@бот в любом чате) ищет сразу везде, а результаты приоритетного источника идут первыми. "
        "В чате с ботом это источник по умолчанию.\n"
        "320 kbps звучит лучше всего, но файлы тяжелее</i>"
    )


def settings_kb(user: dict, sources: list[str]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(Button(text="— 🎛 Приоритетный источник —", callback_data="noop"))
    tabs = [
        Button(text=f"✅ {SOURCES[c][0]}" if c == user["source"] else source_label(c), callback_data=f"set:src:{c}")
        for c in sources
    ]
    for i in range(0, len(tabs), 3):
        b.row(*tabs[i:i + 3])
    b.row(Button(text="🎵 Яндекс Музыка · скробблинг", callback_data="yn:status"))
    b.row(Button(text="— 🎚 Качество —", callback_data="noop"))
    b.row(*[
        Button(text=f"✅ {q}" if q == user["quality"] else str(q), callback_data=f"set:q:{q}")
        for q in QUALITIES
    ])
    b.row(Button(text="⬅️ В меню", callback_data="menu:home"))
    return b.as_markup()


# downloads
_STAGES = [
    ("search", "🔎", "Подбираю аудио"),
    ("download", "⬇️", "Скачиваю"),
    ("convert", "🎚", "Конвертирую в MP3"),
    ("upload", "📤", "Отправляю"),
]


def track_header(track: Track) -> str:
    return (
        f"🎧 <b>{escape(track.full_title)}</b>\n"
        f"{source_label(track.source)}  ·  {fmt_duration(track.duration)}"
    )


def progress_text(track: Track, p: Progress) -> str:
    stages = _STAGES if track.source in MATCHED_ON_YOUTUBE else _STAGES[1:]
    codes = [code for code, *_ in stages]
    current = codes.index(p.stage) if p.stage in codes else -1
    lines = [track_header(track), ""]
    if p.stage == "queue":
        lines.append("⏳ Жду своей очереди…")
    for i, (code, icon, label) in enumerate(stages):
        if i < current:
            lines.append(f"✅ {label}")
        elif i == current:
            lines.append(f"{icon} <b>{label}…</b>")
            if code == "download" and p.percent:
                lines.append(f"<code>{bar(p.percent)}</code> {int(p.percent * 100)}%")
        else:
            lines.append(f"▫️ <i>{label}</i>")
    return "\n".join(lines)


def error_text(track: Track, error: str) -> str:
    return f"{track_header(track)}\n\n❌ {escape(error)}"


def audio_caption(track: Track, quality: int, bot_username: str | None) -> str:
    lines = []
    if track.album:
        lines.append(f"💿 {escape(track.album)}")
    lines.append(f"{source_label(track.source)}  ·  MP3" if track.source == "pod" else f"{source_label(track.source)}  ·  {quality} kbps")
    if bot_username:
        lines.append(f"🎧 @{bot_username}")
    return "\n".join(lines)


def audio_kb(key: str, favorite: bool) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        Button(text="💔 Убрать" if favorite else "❤️ В избранное", callback_data=f"fav:{key}"),
        Button(text="👤 Ещё от артиста", callback_data=f"art:{key}"),
    ]])


def batch_text(title: str, done: int, total: int, ok: int) -> str:
    failed = done - ok
    text = f"📥 <b>{escape(title)}</b>\n\n<code>{bar(done / total)}</code> {done}/{total}"
    if failed:
        text += f"\n⚠️ Не получилось: {failed}"
    if done == total:
        text = f"✅ <b>{escape(title)}</b>\n\nГотово: {ok} из {total} {plural(total, TRACKS)}"
        if failed:
            text += f"\n⚠️ Не получилось скачать: {failed}"
    return text
