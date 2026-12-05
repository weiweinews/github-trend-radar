"""后台全站搜索：调用 GitHub Search API，结果通过事件队列推给 UI。

与 trend 抓取完全独立：搜索结果只进入界面上的「全站搜索」页签，
不写入 repos.json，也不影响已关注/已忽略等本地标记。
"""
from __future__ import annotations

import queue
import threading
from typing import Any, Dict, List, Optional, Tuple

from .github_client import FatalAPIError, GitHubClient


class Searcher:
    def __init__(self, events: "queue.Queue[Tuple[str, Any]]"):
        self.events = events
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()

    def start(self, token: str, query: str, sort: str, limit: int) -> bool:
        if self.is_running():
            return False
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(token, query, sort, limit), daemon=True
        )
        self._thread.start()
        return True

    def _run(self, token: str, query: str, sort: str, limit: int) -> None:
        def notice(msg: str) -> None:
            self.events.put(("search_status", msg))

        client = GitHubClient(token, self._stop, notice)
        try:
            notice(f"正在全站搜索：{query}")
            items: List[Dict[str, Any]] = client.search_any(query, sort, limit)
            if self._stop.is_set():
                return
            self.events.put(("search_result", ([dict(i) for i in items], query)))
            self.events.put(("search_done", f"全站搜索完成：找到 {len(items)} 个仓库。"))
        except FatalAPIError as e:
            self.events.put(("search_done", f"搜索中止：{e}"))
        except RuntimeError as e:
            self.events.put(("search_done", f"搜索失败：{e}"))
        except Exception as e:  # noqa: BLE001 - UI 线程不能被后台异常拖垮
            self.events.put(("search_done", f"搜索异常：{type(e).__name__}: {e}"))
