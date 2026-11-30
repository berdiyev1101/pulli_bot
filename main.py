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
from services import channel_service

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


async def main() -> None:
    setup_logging(config.log_level)

    if not config.admin_ids:
        logger.critical("ADMIN_IDS bo'sh. Admin Telegram ID raqamini sozlamalarga yozing.")
        sys.exit(1)

    restore_seed_database(config)
    db = Database(config.db_path)
    await db.connect()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(db, config)

    try:
        await bot.delete_webhook()
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await db.close()
        logger.info("Bot to'xtatildi.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
