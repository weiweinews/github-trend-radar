"""GitHub API 客户端（仅用标准库 urllib）。

- Search API 搜索仓库
- stargazers/history 统计时间窗口内新增 star（GitHub 2026-09 新端点）
  * 旧端点 /stargazers (star+json) 自 2026-07 起限制为仓库管理员/协作者，
    普通 PAT 访问返回 401/403，已不再适用。
  * 新端点返回按周分组的每日新增 star（week 时间戳 + days[7]），
    无需 stargazer 身份，普通 Token 即可访问。
- 403/429 读取 X-RateLimit-Reset 自动冷却；认证/权限错误给出明确提示并中止
- 支持停止信号，冷却期间也能立即中断
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

API_BASE = "https://api.github.com"
UA = "github-trend-radar-py/1.0"


class FatalAPIError(RuntimeError):
    """认证/权限类错误：全局性、重试无意义，应中止整批抓取而非逐个刷屏。"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_last_page(link: str) -> Optional[int]:
    """从 Link 头中解析 rel=\"last\" 的 page 值。"""
    idx = link.find('rel="last"')
    if idx < 0:
        return None
    before = link[:idx]
    lt = before.rfind("<")
    if lt < 0:
        return None
    gt = before.find(">", lt + 1)
    if gt < 0:
        return None
    url_part = before[lt + 1:gt]
    if "?" not in url_part:
        return None
    for pair in url_part.split("?", 1)[1].split("&"):
        if pair.startswith("page="):
            try:
                return int(pair.split("=", 1)[1])
            except ValueError:
                return None
    return None


def sum_weeks_in_window(weeks: List[Dict[str, Any]], cutoff_date: Any) -> Tuple[int, bool]:
    """把 stargazers/history 的周数据按窗口起点累加。

    weeks: 按周倒序的 [{"week": <unix秒>, "total": int, "days": [7个日增]}, ...]
    cutoff_date: datetime.date，早于该日期的 star 不计入。
    返回 (窗口内新增总数, 是否遇到早于窗口的数据 —— 用于提前停止翻页)。
    """
    added = 0
    reached_old = False
    for w in weeks:
        week_ts = w.get("week")
        if not isinstance(week_ts, (int, float)):
            continue
        try:
            week_start = datetime.fromtimestamp(week_ts, timezone.utc).date()
        except (ValueError, OSError, OverflowError):
            continue
        for idx, count in enumerate(w.get("days") or []):
            day = week_start + timedelta(days=idx)
            if day >= cutoff_date:
                if isinstance(count, (int, float)):
                    added += int(count)
            else:
                reached_old = True
    return added, reached_old


def retry_delay(headers: Any) -> Optional[int]:
    """返回需要冷却的秒数；非限流返回 None。"""
    if headers is None:
        return None
    ra = headers.get("Retry-After")
    if ra:
        try:
            s = int(str(ra))
            if s > 0:
                return s + 1
        except ValueError:
            pass
    if str(headers.get("X-RateLimit-Remaining", "")) != "0":
        return None
    try:
        reset = int(headers.get("X-RateLimit-Reset", ""))
    except (ValueError, TypeError):
        return None
    wait = reset - int(_utcnow().timestamp()) + 3
    return max(1, min(wait, 900))


class GitHubClient:
    def __init__(
        self,
        token: str,
        stop: Optional[threading.Event] = None,
        notice: Optional[Callable[[str], None]] = None,
        timeout: int = 25,
    ):
        self.token = (token or "").strip()
        self.stop = stop or threading.Event()
        self.notice = notice or (lambda _m: None)
        self.timeout = timeout

    def _sleep_stoppable(self, seconds: int) -> bool:
        """返回 True 表示被要求停止。"""
        end = time.monotonic() + seconds
        while True:
            if self.stop.is_set():
                return True
            remain = end - time.monotonic()
            if remain <= 0:
                return False
            time.sleep(min(0.5, remain))

    def _request(
        self,
        path: str,
        params: Optional[Dict[str, str]] = None,
        accept: str = "application/vnd.github+json",
        resource: str = "core",
    ) -> Tuple[int, Any, bytes]:
        """发请求。返回 (status, headers, body)。403/429 自动冷却重试。"""
        params = params or {}
        url = API_BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        for _ in range(4):
            if self.stop.is_set():
                raise RuntimeError("抓取已停止")
            req = urllib.request.Request(url)
            req.add_header("User-Agent", UA)
            req.add_header("Accept", accept)
            if self.token:
                req.add_header("Authorization", "Bearer " + self.token)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.status, resp.headers, resp.read()
            except urllib.error.HTTPError as e:
                status = e.code
                body = e.read()
                headers = e.headers
                if status == 401:
                    raise FatalAPIError(
                        "GitHub API 认证失败（401）：Token 无效或已过期，请在「配置」页更新。"
                    )
                if status in (403, 429):
                    wait = retry_delay(headers)
                    if wait is not None:
                        self.notice(
                            f"GitHub API 限流（{resource} 配额），冷却 {wait} 秒后自动继续…"
                        )
                        if self._sleep_stoppable(wait):
                            raise RuntimeError("抓取已停止")
                        continue
                    # 403 且未触发明流冷却 → 多为权限不足（如 Token 类型/权限不匹配）
                    if status == 403:
                        try:
                            detail = json.loads(body.decode("utf-8", "replace")).get(
                                "message", ""
                            )
                        except Exception:
                            detail = ""
                        raise FatalAPIError(
                            f"GitHub API 权限不足（403）：{detail or 'Token 无权访问该接口'}。"
                            "请到「配置」页检查 Token。"
                        )
                return status, headers, body
            except (urllib.error.URLError, TimeoutError) as e:
                raise RuntimeError(f"网络请求失败：{e}")
        raise RuntimeError("GitHub API 连续多次触发限流，已停止本次抓取")

    # ---------- 搜索 ----------
    def search(self, query: str, sort: str, limit: int) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        page = 1
        now = _utcnow().isoformat()
        while len(result) < limit:
            if self.stop.is_set():
                break
            per_page = min(100, limit - len(result))
            status, _headers, body = self._request(
                "/search/repositories",
                {
                    "q": query,
                    "sort": sort,
                    "order": "desc",
                    "per_page": str(per_page),
                    "page": str(page),
                },
                "application/vnd.github+json",
                "search",
            )
            if status != 200:
                raise RuntimeError(f"搜索失败：HTTP {status}")
            data = json.loads(body.decode("utf-8", "replace"))
            items = data.get("items", [])
            if not items:
                break
            for it in items:
                lic = it.get("license") or {}
                spdx = lic.get("spdx_id", "") if isinstance(lic, dict) else ""
                if spdx in ("NOASSERTION", None):
                    spdx = ""
                result.append(
                    {
                        "id": it.get("id", 0),
                        "name": it.get("name", ""),
                        "owner": (it.get("owner") or {}).get("login", ""),
                        "full_name": it.get("full_name", ""),
                        "html_url": it.get("html_url", ""),
                        "description": it.get("description") or "",
                        "stars": it.get("stargazers_count", 0),
                        "forks": it.get("forks_count", 0),
                        "language": it.get("language") or "",
                        "license": spdx or "",
                        "created_at": it.get("created_at", ""),
                        "updated_at": it.get("updated_at", ""),
                        "topics": it.get("topics") or [],
                        "fetched_at": now,
                    }
                )
            if len(items) < per_page:
                break
            page += 1
        return result

    # ---------- 搜索（仓库名 + 作者名） ----------
    def search_any(self, query: str, sort: str, limit: int) -> List[Dict[str, Any]]:
        """搜索仓库；单个关键词时同时匹配仓库名/描述与作者（组织）名。

        GitHub /search/repositories 默认不搜索 owner 登录名，所以单关键词场景
        额外发一次 user:<keyword> 查询，把两批结果按 full_name 去重后重新排序。
        含空格或 `key:value` 限定符的查询视为高级语法，不再追加作者查询。
        """
        q = (query or "").strip()
        rows = self.search(q, sort, limit)
        if not q or " " in q or ":" in q or self.stop.is_set():
            return rows
        try:
            owner_rows = self.search("user:" + q, sort, limit)
        except RuntimeError:
            return rows  # 作者查询失败不影响主搜索结果

        merged: Dict[str, Dict[str, Any]] = {}
        for r in rows + owner_rows:
            key = r.get("full_name") or r.get("html_url") or str(r.get("id", ""))
            if key:
                merged.setdefault(key, r)
        sort_field = {"stars": "stars", "forks": "forks", "updated": "updated_at"}.get(
            sort, "stars"
        )
        ordered = sorted(
            merged.values(),
            key=lambda r: (
                (r.get(sort_field) or "")
                if sort_field == "updated_at"
                else (r.get(sort_field) or 0)
            ),
            reverse=True,
        )
        return ordered[:limit]

    # ---------- 新增 star ----------
    def stars_in_window(
        self, full_name: str, days: int, max_pages: int
    ) -> Tuple[int, bool]:
        """用 /stargazers/history 统计窗口内新增 star。

        返回 (新增 star, 是否因翻页上限被截断)。新端点每页最多 30 周，
        按周倒序（最新在前），每周 days[0..6] 为周日到周六的每日新增数。
        统计时从最新往前累加，遇到早于窗口起点的日期即可停止。
        """
        days = days if days > 0 else 7
        max_pages = max(1, min(max_pages, 100))
        cutoff_date = (_utcnow() - timedelta(days=days)).date()
        added = 0
        partial = False

        for page in range(1, max_pages + 1):
            if self.stop.is_set():
                raise RuntimeError("抓取已停止")
            status, _headers, body = self._request(
                f"/repos/{full_name}/stargazers/history",
                {"per_page": "30", "page": str(page)},
                "application/vnd.github+json",
                "core",
            )
            if status != 200:
                raise RuntimeError(f"读取 star 历史失败：HTTP {status}")
            weeks = json.loads(body.decode("utf-8", "replace"))
            if not weeks:
                break
            page_added, reached_old = sum_weeks_in_window(weeks, cutoff_date)
            added += page_added
            if reached_old:
                break
            # 一整页都在窗口内且还有下一页 → 数据被 max_pages 截断
            if page == max_pages:
                partial = True
        return added, partial

    # ---------- README 摘要 ----------
    def readme_excerpt(self, full_name: str) -> str:
        try:
            status, _headers, body = self._request(
                f"/repos/{full_name}/readme",
                {},
                "application/vnd.github.raw",
                "core",
            )
            if status != 200:
                return ""
            return body.decode("utf-8", "replace")[:2000].strip()
        except RuntimeError:
            return ""
