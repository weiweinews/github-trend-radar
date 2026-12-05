"""本地 JSON 持久化：config.json / repos.json / rules.json 放在程序同目录。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, List


def app_dir() -> Path:
    """exe 或脚本所在目录（打包后即 exe 同目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_path(name: str) -> Path:
    return app_dir() / name


def load_json(name: str, default: Any):
    p = data_path(name)
    if not p.exists():
        return default
    try:
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name: str, value: Any) -> None:
    """原子写入：先写 .tmp 再替换，避免并发/中断导致文件损坏。"""
    p = data_path(name)
    tmp = p.with_name(name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except OSError:
        # 极端情况（只读目录等）退化到直接写
        try:
            with p.open("w", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
