"""数据模型：仓库、配置、分类规则。均为纯 dict 友好的 dataclass，便于 JSON 持久化。"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


DEFAULT_CATEGORIES = [
    "运维&基础设施",
    "网络安全",
    "AI大模型/推理",
    "前端",
    "后端",
    "金融量化",
    "新闻资讯",
    "存储数据库",
    "监控可观测",
    "低代码",
    "其他",
]


@dataclass
class Repo:
    id: int = 0
    name: str = ""
    owner: str = ""
    full_name: str = ""
    html_url: str = ""
    description: str = ""
    stars: int = 0
    forks: int = 0
    new_stars: int = 0            # 当前窗口新增 star
    new_stars_partial: bool = False  # 是否受翻页上限截断（估算值）
    stars7d: int = 0
    stars30d: int = 0
    window_days: int = 7
    language: str = ""
    license: str = ""
    created_at: str = ""
    updated_at: str = ""
    topics: List[str] = field(default_factory=list)
    fetched_at: Optional[str] = ""
    readme_excerpt: str = ""
    category: str = "其他"
    manual_category: bool = False
    watched: bool = False
    ignored: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Repo":
        known = {f for f in Repo.__dataclass_fields__}  # type: ignore[attr-defined]
        return Repo(**{k: v for k, v in d.items() if k in known})


@dataclass
class Rule:
    category: str
    keywords: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Rule":
        return Rule(
            category=str(d.get("category", "其他")),
            keywords=[str(k) for k in d.get("keywords", [])],
        )


@dataclass
class Config:
    token: str = ""
    ui_language: str = "zh"          # zh | en，界面语言
    window_days: int = 7
    fetch_limit: int = 100
    star_scan_limit: int = 60
    star_scan_pages: int = 4
    refresh_seconds: int = 300
    auto_refresh: bool = False
    search_sort: str = "stars"       # stars | forks | updated
    burst_threshold: int = 50
    search_query: str = "stars:>1000 archived:false"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Config":
        c = Config()
        for k, v in d.items():
            if hasattr(c, k):
                setattr(c, k, v)
        # 规整枚举与数值范围
        c.ui_language = "en" if c.ui_language == "en" else "zh"
        c.window_days = 30 if c.window_days == 30 else 7
        c.fetch_limit = max(1, min(int(c.fetch_limit), 1000))
        c.star_scan_limit = max(1, min(int(c.star_scan_limit), 1000))
        c.star_scan_pages = max(1, min(int(c.star_scan_pages), 100))
        c.refresh_seconds = max(10, int(c.refresh_seconds))
        c.burst_threshold = max(1, int(c.burst_threshold))
        if c.search_sort not in ("stars", "forks", "updated"):
            c.search_sort = "stars"
        return c
