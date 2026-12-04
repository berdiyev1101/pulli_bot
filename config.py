"""Bot konfiguratsiyasi.

Barcha maxfiy va o'zgaruvchan sozlamalar ``.env`` faylidan o'qiladi.
Kod ichida token yoki admin ID yozilmaydi.

Foydalanish:
    from config import config
    config.bot_token
    config.is_admin(user_id)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

_TOKEN_RE = re.compile(r"^\d+:[A-Za-z0-9_-]{30,}$")
_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigError(RuntimeError):
    """.env faylidagi sozlama noto'g'ri yoki yetishmayotganda chiqadi."""


def normalize_channel(value: str) -> str:
    """Kanal manzilini Telegram API tushunadigan ko'rinishga keltiradi.

    Qabul qilinadigan ko'rinishlar:
        https://t.me/kanal  |  t.me/kanal  |  @kanal  |  kanal  ->  "@kanal"
        -1001234567890                                          ->  "-1001234567890"

    Yopiq kanalning taklif havolasi (t.me/+xxxx) bu yerda qabul qilinmaydi:
    bot bunday havoladan kanalni aniqlay olmaydi, kanal ID raqami kerak.
    """
    raw = value.strip()
    if not raw:
        raise ValueError("Kanal manzili bo'sh.")

    if re.fullmatch(r"-100\d{5,}", raw):
        return raw

    cleaned = re.sub(r"^(?:https?://)?(?:t|telegram)\.me/", "", raw, flags=re.IGNORECASE)
    cleaned = cleaned.split("?", 1)[0].strip("/")

    if cleaned.startswith("+") or cleaned.lower().startswith("joinchat"):
        raise ValueError(
            "Yopiq kanal havolasi qabul qilinmaydi. Kanalning ID raqamini "
            "(-100 bilan boshlanadi) kiriting."
        )

    cleaned = cleaned.lstrip("@")
    if not _USERNAME_RE.fullmatch(cleaned):
        raise ValueError(f"Kanal manzili noto'g'ri: {value!r}")
    return f"@{cleaned}"


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]


def _parse_admin_ids(value: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in _split(value):
        if not part.isdigit():
            raise ConfigError(
                f"ADMIN_IDS ichida noto'g'ri qiymat: {part!r}. "
                "Faqat raqamli Telegram ID yozing (masalan: 123456789)."
            )
        ids.add(int(part))
    return frozenset(ids)


def _parse_channels(value: str) -> tuple[str, ...]:
    channels: list[str] = []
    for part in _split(value):
        try:
            channel = normalize_channel(part)
        except ValueError as exc:
            raise ConfigError(f"DEFAULT_CHANNELS: {exc}") from exc
        if channel not in channels:
            channels.append(channel)
    return tuple(channels)


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    admin_ids: frozenset[int]
    default_channels: tuple[str, ...]
    db_path: Path
    log_level: str
    # Render: bazaning zaxirasi saqlanadigan yopiq kanal ID raqami (-100...).
    backup_chat_id: int | None = None
    # Render: tekshiruv (health) sahifasi ochiladigan port. Kompyuterda kerak emas.
    web_port: int | None = None

    def is_admin(self, user_id: int | None) -> bool:
        """Foydalanuvchi admin ekanligini Telegram ID orqali tekshiradi."""
        return user_id is not None and user_id in self.admin_ids


def _default_db_path() -> str:
    """Railway'da Volume ulangan bo'lsa, baza o'sha diskda saqlanadi."""
    volume = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    return str(Path(volume) / "kino_bot.db") if volume else "kino_bot.db"


def _parse_optional_int(name: str, *, negative: bool = False) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    try:
        number = int(value)
    except ValueError:
        raise ConfigError(f"{name} faqat raqamdan iborat bo'lishi kerak: {value!r}") from None
    if negative and number >= 0:
        raise ConfigError(f"{name} kanal ID raqami bo'lishi kerak (-100 bilan boshlanadi).")
    if not negative and not 0 < number < 65536:
        raise ConfigError(f"{name} noto'g'ri port raqami: {value!r}")
    return number


def load_config() -> Config:
    """Sozlamalarni o'qib, tekshirib qaytaradi.

    Kompyuterda qiymatlar .env faylidan o'qiladi. Serverda (masalan Railway)
    .env fayli bo'lmaydi — qiymatlar o'sha yerdagi muhit o'zgaruvchilaridan
    (Variables) olinadi. Ikkalasi ham bo'lsa, muhit o'zgaruvchisi ustun turadi.
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ConfigError(
            "BOT_TOKEN topilmadi. Kompyuterda uni .env fayliga yozing "
            "(.env.example dan nusxa oling), serverda esa Variables bo'limiga qo'shing."
        )
    if not _TOKEN_RE.fullmatch(token):
        raise ConfigError(
            "BOT_TOKEN ko'rinishi noto'g'ri. U '123456789:AA...' shaklida bo'lishi kerak."
        )

    db_path = Path(os.getenv("DB_PATH", "").strip() or _default_db_path())
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    log_level = (os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper()
    if log_level not in _LOG_LEVELS:
        raise ConfigError(
            f"LOG_LEVEL noto'g'ri: {log_level!r}. Ruxsat etilgan: {', '.join(sorted(_LOG_LEVELS))}."
        )

    return Config(
        bot_token=token,
        admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
        default_channels=_parse_channels(os.getenv("DEFAULT_CHANNELS", "")),
        db_path=db_path,
        log_level=log_level,
        backup_chat_id=_parse_optional_int("BACKUP_CHAT_ID", negative=True),
        web_port=_parse_optional_int("PORT"),
    )


config = load_config()
