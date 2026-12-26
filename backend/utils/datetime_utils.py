from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def now_bjt() -> datetime:
    return datetime.now(BEIJING_TZ)


def start_of_day_bjt(value: date | datetime) -> datetime:
    current_date = value.date() if isinstance(value, datetime) else value
    return datetime.combine(current_date, time.min, tzinfo=BEIJING_TZ)


def start_of_today_bjt() -> datetime:
    return start_of_day_bjt(now_bjt())


def parse_date_in_bjt(date_str: str) -> datetime:
    return start_of_day_bjt(date.fromisoformat(date_str))


def beijing_time_24h_ago_str() -> str:
    return (now_bjt() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
