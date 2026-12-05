"""显示格式化工具。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def format_minute(value: Any) -> str:
    """把 GitHub ISO 时间戳格式化到本地时区的「年-月-日 时:分」。

    无法解析时返回去掉 T/秒的近似文本，避免界面空白或抛异常。
    """
    if not value:
        return "—"
    try:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value)[:16].replace("T", " ")
