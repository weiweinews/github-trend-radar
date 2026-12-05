"""核心逻辑自测（无需 GUI、无需 Token、无需网络）。

运行：python selftest.py
"""
from __future__ import annotations

import csv
import os
import re
import sys
import tempfile

from core import i18n
from core.classifier import classify, classify_all, default_rules, rules_from_dicts, rule_to_dicts
from core.formatting import format_minute
from core.github_client import parse_last_page, retry_delay, sum_weeks_in_window
from datetime import date
from core.model import Config, Repo, Rule

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {detail}")


def test_link_parse() -> None:
    print("\n[1] Link 头 rel=last 解析")
    link = '<https://api.github.com/repos/a/b/stargazers?per_page=100&page=24>; rel="last", <https://api.github.com/repos/a/b/stargazers?per_page=100&page=2>; rel="next"'
    check("解析末页 24", parse_last_page(link) == 24, str(parse_last_page(link)))
    check("无 Link 返回 None", parse_last_page("") is None)
    real = '<https://api.github.com/repositories/2325298/commits?per_page=5&page=2>; rel="next", <https://api.github.com/repositories/2325298/commits?per_page=5&page=301895>; rel="last"'
    check("真实 GitHub Link 解析 301895", parse_last_page(real) == 301895)


def test_history_sum() -> None:
    print("\n[2] stargazers/history 新增 star 累加")
    # week=1795910400 -> 2026-11-29(周日); days[0..6] = 周日至周六
    # 用 datetime 反推避免硬编码时区问题
    from datetime import datetime, timezone
    w_recent = int(datetime(2026, 11, 29, tzinfo=timezone.utc).timestamp())
    w_old = int(datetime(2026, 11, 15, tzinfo=timezone.utc).timestamp())
    weeks = [
        {"week": w_recent, "total": 1233, "days": [238, 230, 259, 264, 242, 0, 0]},
        {"week": w_old, "total": 2138, "days": [399, 310, 331, 242, 265, 218, 373]},
    ]
    # 窗口起点 2026-12-01：只算 12-01/02/03 -> 259+264+242 = 765
    added, reached_old = sum_weeks_in_window(weeks, date(2026, 12, 1))
    check("近窗口只累加窗口内日期", added == 765, f"实际={added}")
    check("遇到旧日期标记 reached_old", reached_old is True)
    # 窗口起点 2026-11-16：第一周全算(1233)，第二周算 11-16..11-21
    # = 310+331+242+265+218+373 = 1739 -> 合计 2972
    added2, _ = sum_weeks_in_window(weeks, date(2026, 11, 16))
    check("跨周累加正确", added2 == 1233 + 1739, f"实际={added2}")
    # 窗口起点极早：全部累加
    added3, reached3 = sum_weeks_in_window(weeks, date(2020, 1, 1))
    check("全量累加", added3 == 1233 + 2138, f"实际={added3}")
    check("全量时无 reached_old", reached3 is False)
    # 异常数据健壮性
    added4, _ = sum_weeks_in_window([{"week": "bad", "days": [1]}], date(2020, 1, 1))
    check("非法 week 被跳过", added4 == 0)


def test_retry_delay() -> None:
    print("\n[2] 限流冷却判定")

    class H:
        def __init__(self, d):
            self.d = d

        def get(self, k, default=None):
            return self.d.get(k, default)

    import time as _t
    now = int(_t.time()) + 100
    check("remaining=0 且 reset 给出等待", retry_delay(H({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(now)})) is not None)
    check("remaining 非0 不限流", retry_delay(H({"X-RateLimit-Remaining": "59"})) is None)
    check("Retry-After 优先", retry_delay(H({"Retry-After": "12", "X-RateLimit-Remaining": "59"})) == 13)
    check("无头返回 None", retry_delay(None) is None)


def test_classifier() -> None:
    print("\n[3] 自动分类")
    rules = default_rules()
    check("内置规则 >= 10 类", len(rules) >= 10, str(len(rules)))

    cases = [
        ("kubernetes-operator", "k8s operator for deploying apps", ["kubernetes", "devops"], "运维&基础设施"),
        ("awesome-security", "pentest and vulnerability scanner", ["security", "pentest"], "网络安全"),
        ("llama.cpp", "LLM inference in C/C++", ["llm", "inference"], "AI大模型/推理"),
        ("react-admin", "react admin dashboard ui", ["react", "frontend"], "前端"),
        ("postgres-proxy", "postgresql connection pool", ["database", "postgres"], "存储数据库"),
        ("prometheus-exporter", "metrics exporter for monitoring", ["monitoring", "prometheus"], "监控可观测"),
        ("quant-backtest", "backtest trading strategies", ["quant", "trading"], "金融量化"),
    ]
    for name, desc, topics, expected in cases:
        r = Repo(name=name, full_name="x/" + name, description=desc, topics=topics)
        got = classify(r, rules)
        check(f"{name} -> {expected}", got == expected, f"实际={got}")

    r = Repo(name="random-thing", full_name="x/random", description="nothing special", topics=[])
    check("无关键词 -> 其他", classify(r, rules) == "其他")

    # 手动分类不被覆盖
    r2 = Repo(name="react-app", full_name="x/react-app", description="react", topics=["react"], manual_category=True, category="金融量化")
    classify_all([r2], rules)
    check("手动分类不被自动覆盖", r2.category == "金融量化")

    # 规则 round-trip
    roundtrip = rules_from_dicts(rule_to_dicts(rules))
    check("规则 JSON 往返一致", [x.category for x in roundtrip] == [x.category for x in rules])


def test_model() -> None:
    print("\n[4] 配置与仓库模型")
    c = Config.from_dict({"token": "t", "window_days": 30, "fetch_limit": 99999, "star_scan_pages": 0, "search_sort": "bad"})
    check("window_days=30 保留", c.window_days == 30)
    check("fetch_limit 夹到 1000", c.fetch_limit == 1000)
    check("star_scan_pages 夹到 1", c.star_scan_pages == 1)
    check("非法 sort 回退 stars", c.search_sort == "stars")

    r = Repo.from_dict({"full_name": "a/b", "stars": 10, "unknown_field": 1})
    check("Repo.from_dict 忽略未知字段", r.full_name == "a/b" and r.stars == 10)
    check("Repo 可序列化", Repo.from_dict(r.to_dict()).full_name == "a/b")

    check("默认界面语言为中文", Config().ui_language == "zh")
    check("en 合法保留", Config.from_dict({"ui_language": "en"}).ui_language == "en")
    check("非法语言回退中文", Config.from_dict({"ui_language": "fr"}).ui_language == "zh")


def test_language_and_time() -> None:
    print("\n[5] 界面语言与分钟级时间")
    got = format_minute("2026-12-04T06:59:12Z")
    check("ISO 时间转分钟格式", re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", got) is not None, got)
    check("分钟格式不含秒", ":" in got and got.count(":") == 1, got)
    check("空时间显示占位符", format_minute("") == "—")

    try:
        i18n.set_language("zh")
        check("中文原文不变", i18n.tr("结果列表") == "结果列表")
        i18n.set_language("en")
        check("英文界面切换", i18n.tr("结果列表") == "Results")
        check("开发语言列英文", i18n.tr("开发语言") == "Programming Language")
        check("状态栏英文翻译", i18n.status_tr("正在调用 GitHub Search API 搜索仓库…") == "Calling GitHub Search API…")
        check("动态状态栏翻译", i18n.status_tr("已复制链接: https://github.com/a/b") == "Link copied: https://github.com/a/b")
        done = i18n.status_tr("抓取完成：3 个仓库，统计 2 个近 7 天新增 star，1 个失败。")
        check("抓取完成含失败数", "1 failed" in done, done)
        check("全站搜索页签英文", i18n.tr("全站搜索") == "Global Search")
        check(
            "搜索详情英文（star/fork/语言）",
            i18n.tr(
                "总★ {stars}  Fork {forks}  开发语言 {lang}  License {license}",
                stars=1, forks=2, lang="Python", license="MIT",
            ) == "Stars 1  Forks 2  Programming Language Python  License MIT",
        )
        check(
            "搜索详情英文（作者/时间）",
            i18n.tr(
                "创建 {created}  更新 {updated}  作者 {owner}",
                created="a", updated="b", owner="c",
            ) == "Created a  Updated b  Owner c",
        )
        check("搜索中状态英文", i18n.status_tr("正在全站搜索：llm") == "Searching GitHub: llm")
        check(
            "搜索完成状态英文",
            i18n.status_tr("全站搜索完成：找到 12 个仓库。") == "Search complete: 12 repositories found.",
            i18n.status_tr("全站搜索完成：找到 12 个仓库。"),
        )
        check("分类英文显示", i18n.category_display("网络安全") == "Cybersecurity", i18n.category_display("网络安全"))
        check("分类英文还原", i18n.category_key("Cybersecurity") == "网络安全", i18n.category_key("Cybersecurity"))
    finally:
        i18n.set_language("zh")
    check("中文界面分类保持原文", i18n.category_display("网络安全") == "网络安全")


def test_storage() -> None:
    print("\n[6] JSON 持久化")
    from core import storage

    d = tempfile.mkdtemp(prefix="gtr-test-")
    orig = storage.app_dir
    storage.app_dir = lambda: __import__("pathlib").Path(d)  # type: ignore[assignment]
    try:
        storage.save_json("cfg.json", {"a": 1, "中文": "值"})
        check("保存后可读", storage.load_json("cfg.json", {}) == {"a": 1, "中文": "值"})
        check("不存在时返回默认", storage.load_json("nope.json", {"x": 2}) == {"x": 2})
        check("临时文件已清理", not (storage.app_dir() / "cfg.json.tmp").exists())
    finally:
        storage.app_dir = orig  # type: ignore[assignment]


def test_csv() -> None:
    print("\n[7] CSV 导出（不写用户目录）")
    path = os.path.join(tempfile.gettempdir(), "gtr_selftest.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["仓库", "新增star", "分类"])
        w.writerow(["a/b", 123, "网络安全"])
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    check("CSV BOM + 中文往返", rows[1] == ["a/b", "123", "网络安全"])
    os.remove(path)


def test_searcher() -> None:
    print("\n[8] 全站搜索后台事件")
    import queue as _q
    import core.searcher as searcher_mod
    from core.searcher import Searcher

    class FakeClient:
        def __init__(self, token, stop, notice):
            self.token = token
            self.notice = notice

        def search(self, query, sort, limit):
            self.notice(f"正在全站搜索：{query}")
            return [
                {
                    "full_name": "a/b", "name": "b", "owner": "a",
                    "html_url": "https://github.com/a/b", "stars": 7,
                }
            ]

        def search_any(self, query, sort, limit):
            return self.search(query, sort, limit)

    orig = searcher_mod.GitHubClient
    searcher_mod.GitHubClient = FakeClient  # type: ignore[assignment]
    try:
        ev: "_q.Queue[tuple]" = _q.Queue()
        s = Searcher(ev)
        check("搜索线程启动", s.start("tok", "hello", "stars", 5) is True)
        assert s._thread is not None
        s._thread.join(timeout=3)
        check("搜索线程已结束", s.is_running() is False)
        events = []
        while True:
            try:
                events.append(ev.get_nowait())
            except _q.Empty:
                break
        kinds = [e[0] for e in events]
        check(
            "搜索事件顺序",
            kinds == ["search_status", "search_status", "search_result", "search_done"],
            str(kinds),
        )
        payload = next(e[1] for e in events if e[0] == "search_result")
        rows, q = payload
        check("搜索结果带查询词", q == "hello")
        check("搜索结果可转 Repo", Repo.from_dict(rows[0]).html_url == "https://github.com/a/b")
        check("完成事件含结果数", "找到 1 个仓库" in next(e[1] for e in events if e[0] == "search_done"))
    finally:
        searcher_mod.GitHubClient = orig  # type: ignore[assignment]


def test_search_any() -> None:
    print("\n[9] 全站搜索同时匹配仓库名与作者名")
    from core.github_client import GitHubClient

    c = GitHubClient("")
    calls: list = []

    def fake_search(query, sort, limit):
        calls.append(query)
        if query.startswith("user:"):
            return [
                {"full_name": "sindresorhus/ora", "stars": 100, "forks": 5, "updated_at": "2026-12-01"},
                {"full_name": "torvalds/linux", "stars": 200, "forks": 50, "updated_at": "2026-12-03"},
            ]
        return [
            {"full_name": "torvalds/linux", "stars": 200, "forks": 50, "updated_at": "2026-12-03"},
            {"full_name": "react/react", "stars": 50, "forks": 10, "updated_at": "2026-12-02"},
        ]

    c.search = fake_search  # type: ignore[method-assign]
    got = c.search_any("linux", "stars", 10)
    check("单关键词触发主查询 + 作者查询", calls == ["linux", "user:linux"], str(calls))
    names = [r["full_name"] for r in got]
    check("两批结果去重", len(names) == 3, str(names))
    check("按 stars 降序", names == ["torvalds/linux", "sindresorhus/ora", "react/react"], str(names))
    check("结果数受 limit 限制", len(c.search_any("linux", "stars", 2)) == 2)

    calls.clear()
    c.search_any("language:python", "stars", 10)
    check("高级语法只查一次", calls == ["language:python"], str(calls))

    calls.clear()
    by_date = [r["full_name"] for r in c.search_any("linux", "updated", 10)]
    check(
        "按更新时间降序",
        by_date == ["torvalds/linux", "react/react", "sindresorhus/ora"],
        str(by_date),
    )

    def fail_search(query, sort, limit):
        if query.startswith("user:"):
            raise RuntimeError("boom")
        return [{"full_name": "a/b", "stars": 1}]

    c.search = fail_search  # type: ignore[method-assign]
    fallback = [r["full_name"] for r in c.search_any("abc", "stars", 10)]
    check("作者查询失败不影响主结果", fallback == ["a/b"], str(fallback))


def main() -> int:
    print("=" * 60)
    print("GitHub Trend Radar - 核心逻辑自测")
    print("=" * 60)
    test_link_parse()
    test_history_sum()
    test_retry_delay()
    test_classifier()
    test_model()
    test_language_and_time()
    test_storage()
    test_csv()
    test_searcher()
    test_search_any()
    print("\n" + "=" * 60)
    print(f"结果: {PASS} 通过, {FAIL} 失败")
    print("=" * 60)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
