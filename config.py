from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

app_env = os.getenv("APP_ENV", "local")

load_dotenv(".env")
if app_env == "docker":
    load_dotenv(".env.docker", override=True)
else:
    load_dotenv(".env.local", override=True)


@dataclass(slots=True)
class BotConfig:
    token: str
    api_key: str
    admin_ids: list[int]

    logging_level: str
    max_message_len: int
    min_message_len: int

    redis_host: str
    redis_port: int
    redis_db: int
    redis_password: str | None

    cache_ttl: int
    cache_prefix: str
    llm_timeout: int

    proxy_url: str | None

    limits_enabled: bool

    @classmethod
    def from_env(cls):
        token = os.getenv("BOT_TOKEN")
        if not token:
            raise ValueError("BOT_TOKEN не найден в переменных окружения")

        api_key = os.getenv("API_TOKEN")
        if not api_key:
            raise ValueError("API_TOKEN не найден в переменных окружения")

        admin_ids_raw = os.getenv("ADMIN_IDS", "")
        admin_ids: list[int] = []

        if admin_ids_raw.strip():
            for raw_id in admin_ids_raw.split(","):
                raw_id = raw_id.strip()
                if not raw_id:
                    continue
                try:
                    admin_ids.append(int(raw_id))
                except ValueError as exc:
                    raise ValueError(
                        f"Некорректный ADMIN_IDS: '{raw_id}' не является числом"
                    ) from exc

        return cls(
            token=token,
            api_key=api_key,
            admin_ids=admin_ids,
            logging_level=os.getenv("LOGGING_LEVEL", "INFO"),
            max_message_len=int(os.getenv("MAX_MESSAGE_LEN", "4000")),
            min_message_len=int(os.getenv("MIN_MESSAGE_LEN", "20")),
            redis_host=os.getenv("REDIS_HOST", "localhost"),
            redis_port=int(os.getenv("REDIS_PORT", "6379")),
            redis_db=int(os.getenv("REDIS_DB", "0")),
            redis_password=os.getenv("REDIS_PASSWORD") or None,
            cache_ttl=int(os.getenv("CACHE_TTL", "86400")),
            cache_prefix=os.getenv("CACHE_PREFIX", "llm_cache"),
            llm_timeout=int(os.getenv("LLM_TIMEOUT", "300")),
            proxy_url=os.getenv("PROXY_URL") or None,
            limits_enabled = os.getenv("LIMITS_ENABLED", "true").lower() == "true"
        )


@lru_cache(maxsize=1)
def get_config() -> BotConfig:
    return BotConfig.from_env()


def reset_config_cache() -> None:
    get_config.cache_clear()


class _LazyConfigProxy:
    def __getattr__(self, item):
        return getattr(get_config(), item)

    def __repr__(self) -> str:
        try:
            cfg = get_config()
            return f"<LazyConfigProxy loaded token={bool(cfg.token)} api_key={bool(cfg.api_key)}>"
        except Exception:
            return "<LazyConfigProxy unloaded>"


config = _LazyConfigProxy()
