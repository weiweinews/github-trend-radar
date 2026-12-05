"""后台抓取调度：线程内抓取，通过 queue.Queue 推事件给 UI，UI 不卡顿。"""
from __future__ import annotations

import queue
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from . import classifier, storage
from .github_client import FatalAPIError, GitHubClient
from .model import Config, Repo, Rule


class Fetcher:
    """管理单次抓取线程与轮询线程。"""

    def __init__(self, events: "queue.Queue[Tuple[str, Any]]"):
        self.events = events
        self._thread: Optional[threading.Thread] = None
        self._poll_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._poll_stop = threading.Event()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()

    def start(self, cfg: Config, rules: List[Rule], old_repos: List[Repo]) -> bool:
        if self.is_running():
            return False
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(cfg, rules, old_repos), daemon=True
        )
        self._thread.start()
        return True

    def start_polling(self, cfg: Config, rules_provider, repos_provider) -> None:
        self.stop_polling()
        self._poll_stop = threading.Event()

        def loop() -> None:
            # 启动后先抓一次
            self.events.put(("request_fetch", None))
            while not self._poll_stop.wait(cfg.refresh_seconds):
                if not self.is_running():
                    self.events.put(("request_fetch", None))

        self._poll_thread = threading.Thread(target=loop, daemon=True)
        self._poll_thread.start()

    def stop_polling(self) -> None:
        self._poll_stop.set()

    def _run(self, cfg: Config, rules: List[Rule], old_repos: List[Repo]) -> None:
        def notice(msg: str) -> None:
            self.events.put(("status", msg))

        client = GitHubClient(cfg.token, self._stop, notice)
        try:
            notice("正在调用 GitHub Search API 搜索仓库…")
            found_data = client.search(cfg.search_query, cfg.search_sort, cfg.fetch_limit)
            if self._stop.is_set():
                return
            repos = [Repo.from_dict(d) for d in found_data]

            # 合并历史：保留关注/忽略/手动分类等标记
            old_map = {r.full_name: r for r in old_repos}
            for r in repos:
                old = old_map.get(r.full_name)
                if old:
                    r.watched = old.watched
                    r.ignored = old.ignored
                    r.manual_category = old.manual_category
                    if old.manual_category:
                        r.category = old.category
                    r.stars7d = old.stars7d
                    r.stars30d = old.stars30d
            for old in old_repos:
                if old.full_name in {r.full_name for r in repos}:
                    continue
                repos.append(old)  # 保留已从搜索结果消失但有标记的历史仓库

            classifier.classify_all(repos, rules)
            self.events.put(("snapshot", ([r.to_dict() for r in repos], "搜索完成，准备统计新增 star…")))
            storage.save_json("repos.json", [r.to_dict() for r in repos])

            scan_n = min(cfg.star_scan_limit, len(repos))
            failed = 0
            for i in range(scan_n):
                if self._stop.is_set():
                    break
                r = repos[i]
                if not r.readme_excerpt:
                    r.readme_excerpt = client.readme_excerpt(r.full_name)
                if not r.manual_category:
                    r.category = classifier.classify(r, rules)
                try:
                    n, partial = client.stars_in_window(
                        r.full_name, cfg.window_days, cfg.star_scan_pages
                    )
                    r.new_stars = n
                    r.new_stars_partial = partial
                    r.window_days = cfg.window_days
                    if cfg.window_days == 7:
                        r.stars7d = n
                    else:
                        r.stars30d = n
                    r.fetched_at = datetime.now(timezone.utc).isoformat()
                except FatalAPIError as e:
                    # 认证/权限失败是全局性的：立即中止，避免对每个仓库重复刷屏
                    self.events.put(("done", f"抓取中止：{e}"))
                    storage.save_json("repos.json", [x.to_dict() for x in repos])
                    return
                except RuntimeError as e:
                    failed += 1
                    notice(f"统计 {r.full_name} 失败：{e}（继续下一个）")

                status = f"正在统计新增 star（{i + 1}/{scan_n}）：{r.full_name}"
                if (i + 1) % 5 == 0 or i + 1 == scan_n:
                    storage.save_json("repos.json", [x.to_dict() for x in repos])
                self.events.put(("snapshot", ([x.to_dict() for x in repos], status)))

            storage.save_json("repos.json", [x.to_dict() for x in repos])
            done = (
                f"抓取完成：{len(repos)} 个仓库，统计 {scan_n} 个近 {cfg.window_days} 天新增 star"
                + (f"，{failed} 个失败。" if failed else "。")
            )
            self.events.put(("done", done))
        except RuntimeError as e:
            self.events.put(("done", f"抓取失败：{e}"))
        except Exception as e:  # noqa: BLE001 - UI 线程不能被后台异常拖垮
            self.events.put(("done", f"抓取异常：{type(e).__name__}: {e}"))
