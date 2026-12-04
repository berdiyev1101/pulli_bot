"""Botni ishga tushirish nuqtasi.

Ishga tushirish:
    python main.py
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand
from aiohttp import web

from config import BASE_DIR, Config, config
from database import Database
from handlers import (
    admin,
    admin_channels,
    admin_settings,
    errors,
    payments,
    subscription,
    user,
)
from middlewares.subscription import SubscriptionMiddleware
from middlewares.user import UserMiddleware
from services import backup_service, channel_service

logger = logging.getLogger("kino_bot")


def setup_logging(level: str) -> None:
    """Loglarni konsolga va logs/bot.log fayliga yozadi."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    file = RotatingFileHandler(
        log_dir / "bot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file.setFormatter(formatter)

    logging.basicConfig(level=level, handlers=[console, file], force=True)
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def on_startup(bot: Bot, db: Database, config: Config) -> None:
    await channel_service.seed_default_channels(bot, db, config.default_channels)
    await bot.set_my_commands([BotCommand(command="start", description="Botni ishga tushirish")])

    me = await bot.get_me()
    logger.info("Bot ishga tushdi: @%s (id=%s)", me.username, me.id)

    for admin_id in sorted(config.admin_ids):
        try:
            await bot.send_message(admin_id, "✅ Bot ishga tushdi.")
        except TelegramAPIError as exc:
            logger.warning(
                "Admin %s ga xabar yuborib bo'lmadi (%s). U botga /start yuborishi kerak.",
                admin_id,
                exc.message,
            )


def build_dispatcher(db: Database, config: Config) -> Dispatcher:
    """Dispatcher yaratadi: middleware va routerlarni ulaydi."""
    dp = Dispatcher(storage=MemoryStorage(), db=db, config=config)

    # Tartib muhim: avval foydalanuvchi bazaga yoziladi, keyin obuna tekshiriladi.
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(UserMiddleware())
        observer.outer_middleware(SubscriptionMiddleware())

    # Tartib muhim:
    #   1. admin.router — admin menyusining barcha tugmalari shu yerda, shuning
    #      uchun u qolgan admin routerlaridan oldin turadi.
    #   2. user.router — menyu tugmalari va kod qidirish.
    #   3. payments.user_router — chek kutish holati; user.router dan keyin turadi,
    #      aks holda «Bekor qilish» tugmasi ham chek o'rnida qabul qilinardi.
    dp.include_routers(
        errors.router,
        admin.router,
        admin_settings.router,
        admin_channels.router,
        payments.admin_router,
        subscription.router,
        user.router,
        payments.user_router,
    )
    dp.startup.register(on_startup)
    return dp


SEED_DB = BASE_DIR / "migrate" / "kino_bot.seed"


def restore_seed_database(config: Config) -> None:
    """Serverga birinchi marta ko'chirishda eski bazani joyiga qo'yadi.

    Baza hali yo'q bo'lsa va migrate/kino_bot.seed fayli bor bo'lsa, u baza
    o'rniga nusxalanadi. Baza allaqachon bo'lsa, hech narsa qilinmaydi —
    shuning uchun mavjud ma'lumotlar hech qachon ustidan yozilmaydi.
    """
    if config.db_path.exists() or not SEED_DB.exists():
        return
    config.db_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SEED_DB, config.db_path)
    logger.warning("Eski baza ko'chirildi: %s -> %s", SEED_DB, config.db_path)


async def start_web_server(port: int) -> web.AppRunner:
    """Render va UptimeRobot uchun oddiy tekshiruv sahifasi: GET / -> "OK".

    Render bepul tarifida 15 daqiqa davomida sahifaga hech kim kirmasa, server
    uxlab qoladi. UptimeRobot har 5 daqiqada shu sahifani ochib turadi.
    """

    async def health(_: web.Request) -> web.Response:
        return web.Response(text="OK")

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    logger.info("Tekshiruv sahifasi ishga tushdi: port %s", port)
    return runner


async def main() -> None:
    setup_logging(config.log_level)

    if not config.admin_ids:
        logger.critical("ADMIN_IDS bo'sh. Admin Telegram ID raqamini sozlamalarga yozing.")
        sys.exit(1)

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    web_runner = await start_web_server(config.web_port) if config.web_port else None

    if config.backup_chat_id is not None:
        # Tiklashda xato bo'lsa, bot bo'sh baza bilan ISHGA TUSHMAYDI — aks holda
        # bo'sh baza kanaldagi haqiqiy zaxiraning o'rniga yozilib qolardi.
        try:
            await backup_service.restore(bot, config.backup_chat_id, config.db_path)
        except Exception:
            logger.critical(
                "Bazani Telegram zaxirasidan tiklab bo'lmadi. Bot kanalda admin ekanini "
                "va BACKUP_CHAT_ID to'g'riligini tekshiring.",
                exc_info=True,
            )
            await bot.session.close()
            sys.exit(1)

    restore_seed_database(config)
    db = Database(config.db_path)
    await db.connect()

    backup: backup_service.TelegramBackup | None = None
    backup_task: asyncio.Task[None] | None = None
    if config.backup_chat_id is not None:
        backup = backup_service.TelegramBackup(bot, db, config.backup_chat_id)
        await backup.start()
        backup_task = asyncio.create_task(backup.run())

    dp = build_dispatcher(db, config)

    try:
        await bot.delete_webhook()
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
            close_bot_session=False,
        )
    finally:
        if backup_task is not None:
            backup_task.cancel()
        if backup is not None:
            # Server to'xtatilayotganda oxirgi o'zgarishlar ham saqlanib qolsin.
            try:
                await backup.backup()
            except Exception:
                logger.exception("Oxirgi zaxira nusxani yuklab bo'lmadi.")
        await db.close()
        await bot.session.close()
        if web_runner is not None:
            await web_runner.cleanup()
        logger.info("Bot to'xtatildi.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
