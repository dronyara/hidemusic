import asyncio
import logging
import shutil

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, MenuButtonCommands, MenuButtonWebApp, WebAppInfo
from aiohttp import web

from .config import load_config
from .db import Database
from .handlers import router
from .ynison import Monitor
from .models import SOURCES
from .service import Music
from . import daily
from .middlewares import Users
from .recognize import Recognizer
from .sharing import Sharing
from .web.server import WebApp
from .web.tunnel import TunnelKeeper

log = logging.getLogger("musicbot")

COMMANDS = [
    BotCommand(command="start", description="🎧 Главное меню"),
    BotCommand(command="history", description="🕘 История загрузок"),
    BotCommand(command="favorites", description="❤️ Избранное"),
    BotCommand(command="settings", description="⚙️ Источник и качество"),
    BotCommand(command="wrapped", description="📊 Итоги месяца"),
    BotCommand(command="feedback", description="💬 Сообщить о баге или предложить идею"),
    BotCommand(command="help", description="❓ Помощь"),
]


async def set_menu_button(bot: Bot, webapp_url: str | None) -> None:
    if webapp_url:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🎧 Музыка", web_app=WebAppInfo(url=webapp_url)))
    else:
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = load_config()
    if not shutil.which(cfg.ffmpeg):
        raise SystemExit(f"ffmpeg не найден ({cfg.ffmpeg}). Установи его или укажи путь в FFMPEG_PATH")
    cfg.data_dir.mkdir(parents=True, exist_ok=True)

    db = Database(cfg.data_dir / "bot.db")
    await db.connect()
    music = Music(cfg, db)
    await music.start()
    log.info("Search sources: %s", ", ".join(SOURCES[c][0] for c in music.enabled_sources()))

    session = AiohttpSession(api=TelegramAPIServer.from_base(cfg.bot_api_url, is_local=True)) if cfg.bot_api_url else None
    bot = Bot(
        cfg.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )

    # Mini App: local web server + a public HTTPS address for Telegram.
    sharing = Sharing(bot, cfg, db, music)
    recognizer = Recognizer(cfg.ffmpeg, music)
    users = Users(db)
    await users.refresh_bans()
    runner = web.AppRunner(WebApp(bot, cfg, db, music, sharing, recognizer, users=users).build())
    await runner.setup()
    await web.TCPSite(runner, cfg.web_host, cfg.web_port).start()
    log.info("Mini App server on http://%s:%s", cfg.web_host, cfg.web_port)

    async def on_new_address(url: str) -> None:
        log.info("Mini App tunnel moved to %s", url)
        await set_menu_button(bot, url)

    keeper = None
    webapp_url = cfg.webapp_url or None
    if not webapp_url and cfg.tunnel != "none":
        keeper = TunnelKeeper(cfg.tunnel, cfg.web_port, on_new_address)
        if webapp_url := await keeper.start():
            log.info("Mini App tunnel (%s): %s", keeper.tunnel.name, webapp_url)
    if not webapp_url:
        log.warning("Mini App is off: set WEBAPP_URL or check the TUNNEL setting")

    sharing.ynison = Monitor(sharing, cfg.data_dir / "ynison")
    sharing.ynison.resume()
    dp = Dispatcher()
    dp.include_router(router)
    dp.update.outer_middleware(users)

    @dp.update.outer_middleware()
    async def current_webapp_url(handler, event, data):
        # A tunnel address can change while the bot runs; handlers always get the live one.
        data["webapp_url"] = keeper.url if keeper else webapp_url
        return await handler(event, data)

    daily_mix = asyncio.create_task(daily.run(bot, db, music, lambda: keeper.url if keeper else webapp_url))
    lb_watch = asyncio.create_task(sharing.watch_listenbrainz())
    try:
        await bot.set_my_commands(COMMANDS)
        await set_menu_button(bot, webapp_url)
        me = await bot.me()
        log.info("Bot @%s started", me.username)
        if not me.supports_inline_queries:
            log.warning("Inline mode is off: turn it on in @BotFather with /setinline (and /setinlinefeedback)")
        await dp.start_polling(
            bot, cfg=cfg, db=db, music=music, sharing=sharing, recognizer=recognizer,
            allowed_updates=dp.resolve_used_update_types(),
        )
    finally:
        daily_mix.cancel()
        lb_watch.cancel()
        if keeper:
            await keeper.stop()
        await runner.cleanup()
        await sharing.close()
        await recognizer.close()
        await music.close()
        await sharing.ynison.close()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
