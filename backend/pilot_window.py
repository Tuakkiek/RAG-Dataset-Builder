"""One fixed UTC accounting period, including when a one-day pilot crosses midnight."""
from datetime import datetime, timezone, timedelta
from pathlib import Path

from . import config
from .embedding_provider import RetrievalError


def bounds():
    if not config.PILOT_START_AT and not config.PILOT_END_AT:
        if config.APP_ENV == "production":
            raise ValueError("PILOT_WINDOW_REQUIRED")
        return None
    start, end = (datetime.fromisoformat(v.replace("Z", "+00:00"))
                  for v in (config.PILOT_START_AT, config.PILOT_END_AT))
    if start.tzinfo is None or end.tzinfo is None or not timedelta(0) < end-start <= timedelta(days=1):
        raise ValueError("PILOT_WINDOW_INVALID")
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def accounting_day(now):
    window = bounds()
    return window[0].date() if window else now.date()


def require_open(now):
    try:
        window = bounds()
    except ValueError:
        raise RetrievalError("PILOT_CONFIG_INVALID", "Cấu hình thời gian thử nghiệm chưa hợp lệ.") from None
    utc = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    if (not config.PILOT_CHAT_ENABLED or
            (config.PILOT_CLOSED_FILE and Path(config.PILOT_CLOSED_FILE).exists()) or
            (window and not window[0] <= utc < window[1])):
        raise RetrievalError("PILOT_CLOSED", "Thử nghiệm chưa mở hoặc đã kết thúc.", 503)
