"""tkinter 图形界面：结果列表 / 全站搜索 / 配置 / 分类规则 四页签。"""
from __future__ import annotations

import csv
import os
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional, Tuple

from core import classifier, i18n, storage
from core.fetcher import Fetcher
from core.formatting import format_minute
from core.model import Config, Repo, Repo as RepoModel, Rule
from core.searcher import Searcher
from core.tray import TrayIcon

COLUMNS = [
    ("category", "分类", 120),
    ("name", "仓库", 240),
    ("owner", "作者", 120),
    ("new_stars", "新增★", 90),
    ("stars", "总★", 90),
    ("forks", "Fork", 80),
    ("language", "开发语言", 100),
    ("license", "License", 100),
    ("updated_at", "更新时间", 150),
]

SORT_KEYS = {"new_stars", "stars", "forks", "updated_at"}

SEARCH_COLUMNS = [
    ("name", "仓库", 250),
    ("owner", "作者", 130),
    ("stars", "总★", 85),
    ("forks", "Fork", 75),
    ("language", "开发语言", 115),
    ("license", "License", 95),
    ("updated_at", "更新时间", 145),
    ("description", "简介", 320),
]


def _is_all(value: str) -> bool:
    """筛选下拉的“全部”在不同语言下显示不同文本。"""
    return not value or value in ("全部", "All")


def _lang_display(code: str) -> str:
    return "English" if code == "en" else "中文"


def _lang_code(display: str) -> str:
    return "en" if display == "English" else "zh"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(i18n.tr("GitHub 趋势雷达 v1.0"))
        self.root.geometry("1280x780")
        self.root.minsize(900, 600)

        self.cfg = Config.from_dict(storage.load_json("config.json", Config().to_dict()))
        i18n.set_language(self.cfg.ui_language)
        rules_data = storage.load_json("rules.json", None)
        self.rules: List[Rule] = classifier.rules_from_dicts(rules_data) if rules_data else classifier.default_rules()
        repos_data = storage.load_json("repos.json", [])
        self.repos: List[Repo] = [Repo.from_dict(d) for d in repos_data if isinstance(d, dict)]

        self.events: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self.fetcher = Fetcher(self.events)
        self.searcher = Searcher(self.events)
        # 全站搜索结果单独存放，不写入 repos.json，不污染抓取列表
        self.search_results: List[Repo] = []
        self.search_keyword = tk.StringVar(value="")
        self.search_sort = tk.StringVar(value="stars")
        self.search_limit = tk.IntVar(value=50)
        self.search_selected_idx: Optional[int] = None
        self.status = "就绪。配置 Token 后点「开始抓取」。"  # 始终保存中文源文本，显示时翻译
        self.sort_key = "new_stars"
        self.sort_reverse = True
        self.filter_category = tk.StringVar(value=i18n.tr("全部"))
        self.filter_language = tk.StringVar(value=i18n.tr("全部"))
        self.keyword = tk.StringVar(value="")
        self.show_ignored = tk.BooleanVar(value=False)
        self.selected_id: Optional[int] = None
        self._policy_done = False
        self._ui_after: Optional[str] = None
        self._tray = TrayIcon(
            self._on_tray_event,
            tip=i18n.tr("GitHub 趋势雷达"),
            labels=self._tray_labels(),
        )
        self._tray_menu = None

        self._build_ui()
        self._apply_view()
        self._poll_events()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if self.cfg.auto_refresh:
            self._toggle_polling(force_on=True)

    # ---------------- UI 构建 ----------------
    def _build_ui(self) -> None:
        self._build_menu()
        nb = ttk.Notebook(self.root)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=(6, 0))
        self.tab_main = ttk.Frame(nb)
        self.tab_search = ttk.Frame(nb)
        self.tab_cfg = ttk.Frame(nb)
        self.tab_rules = ttk.Frame(nb)
        nb.add(self.tab_main, text=i18n.tr("结果列表"))
        nb.add(self.tab_search, text=i18n.tr("全站搜索"))
        nb.add(self.tab_cfg, text=i18n.tr("配置"))
        nb.add(self.tab_rules, text=i18n.tr("分类规则"))
        self.notebook = nb

        self._build_main_tab(self.tab_main)
        self._build_search_tab(self.tab_search)
        self._build_config_tab(self.tab_cfg)
        self._build_rules_tab(self.tab_rules)

        self.status_var = tk.StringVar(value=i18n.status_tr(self.status))
        bar = ttk.Frame(self.root)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Label(bar, textvariable=self.status_var, anchor=tk.W, padding=(8, 4)).pack(fill=tk.X, side=tk.LEFT)
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=140)
        self.progress.pack(side=tk.RIGHT, padx=8, pady=4)

    def _build_menu(self) -> None:
        m = tk.Menu(self.root)
        self.root.config(menu=m)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label=i18n.tr("导出 CSV"), command=self.export_csv)
        fm.add_separator()
        fm.add_command(label=i18n.tr("最小化到托盘"), command=self.hide_to_tray)
        fm.add_separator()
        fm.add_command(label=i18n.tr("退出（完全关闭）"), command=self.quit_app)
        m.add_cascade(label=i18n.tr("文件"), menu=fm)

    def _build_main_tab(self, parent: ttk.Frame) -> None:
        # 顶部工具栏
        bar = ttk.Frame(parent)
        bar.pack(fill=tk.X, padx=8, pady=8)

        ttk.Button(bar, text=i18n.tr("开始抓取"), command=self.start_fetch).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar, text=i18n.tr("停止抓取"), command=self.stop_fetch).pack(side=tk.LEFT, padx=4)
        self.poll_btn = ttk.Button(bar, text=i18n.tr("启动轮询"), command=self.toggle_polling)
        self.poll_btn.pack(side=tk.LEFT, padx=4)
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, padx=8, fill=tk.Y)
        ttk.Button(bar, text=i18n.tr("导出 CSV"), command=self.export_csv).pack(side=tk.LEFT, padx=4)

        ttk.Label(bar, text=i18n.tr("分类:")).pack(side=tk.LEFT, padx=(12, 2))
        self.cat_combo = ttk.Combobox(bar, textvariable=self.filter_category, width=16, state="readonly")
        self.cat_combo.pack(side=tk.LEFT, padx=2)
        # 选中分类后立即刷新列表，不必再点“筛选”
        self.cat_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_view())

        ttk.Label(bar, text=i18n.tr("开发语言:")).pack(side=tk.LEFT, padx=(10, 2))
        self.lang_combo = ttk.Combobox(bar, textvariable=self.filter_language, width=12, state="readonly")
        self.lang_combo.pack(side=tk.LEFT, padx=2)
        self.lang_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_view())

        ttk.Label(bar, text=i18n.tr("搜索:")).pack(side=tk.LEFT, padx=(10, 2))
        ent = ttk.Entry(bar, textvariable=self.keyword, width=18)
        ent.pack(side=tk.LEFT, padx=2)
        ent.bind("<Return>", lambda _e: self._apply_view())
        ttk.Button(bar, text=i18n.tr("筛选"), command=self._apply_view).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(bar, text=i18n.tr("显示已忽略"), variable=self.show_ignored, command=self._apply_view).pack(side=tk.LEFT, padx=(10, 2))

        # 表格
        wrap = ttk.Frame(parent)
        wrap.pack(fill=tk.BOTH, expand=True, padx=8)
        cols = [c[0] for c in COLUMNS]
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for key, label, width in COLUMNS:
            # 按列 key 排序，避免英文表头导致排序失效
            self.tree.heading(key, text=i18n.tr(label), command=lambda k=key: self._sort_by(k))
            self.tree.column(key, width=width, anchor=tk.W, stretch=(key == "name"))
        vsb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.tag_configure("burst", foreground="#c00000", font=("Microsoft YaHei UI", 9, "bold"))
        self.tree.tag_configure("growth", foreground="#1a7f37")
        self.tree.tag_configure("watched", background="#fff3cd")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Double-1>", self._on_double_click)

        # 详情
        detail = ttk.LabelFrame(parent, text=i18n.tr("详情"), padding=8)
        detail.pack(fill=tk.X, padx=8, pady=8)
        self.detail_var = tk.StringVar(value=i18n.tr("选中仓库后显示详情；双击打开浏览器；右键更多操作。"))
        self.detail_lbl = ttk.Label(detail, textvariable=self.detail_var, wraplength=1200, justify=tk.LEFT)
        self.detail_lbl.pack(fill=tk.X)

        self._menu = tk.Menu(self.root, tearoff=0)
        self._menu.add_command(label=i18n.tr("在浏览器打开"), command=lambda: self._selected_op("open"))
        self._menu.add_command(label=i18n.tr("复制链接"), command=lambda: self._selected_op("copy"))
        self._menu.add_separator()
        self._menu.add_command(label=i18n.tr("标记 / 取消关注"), command=lambda: self._selected_op("watch"))
        self._menu.add_command(label=i18n.tr("忽略 / 恢复该仓库"), command=lambda: self._selected_op("ignore"))
        self._menu.add_separator()
        self.cat_menu = tk.Menu(self._menu, tearoff=0)
        self._menu.add_cascade(label=i18n.tr("修改分类"), menu=self.cat_menu)

    def _build_search_tab(self, parent: ttk.Frame) -> None:
        bar = ttk.Frame(parent)
        bar.pack(fill=tk.X, padx=8, pady=8)

        ttk.Label(bar, text=i18n.tr("关键词:")).pack(side=tk.LEFT, padx=(0, 4))
        ent = ttk.Entry(bar, textvariable=self.search_keyword, width=32)
        ent.pack(side=tk.LEFT, padx=2)
        ent.bind("<Return>", lambda _e: self.start_search())

        self.search_btn = ttk.Button(bar, text=i18n.tr("搜索"), command=self.start_search)
        self.search_btn.pack(side=tk.LEFT, padx=(8, 2))
        self.search_stop_btn = ttk.Button(bar, text=i18n.tr("停止搜索"), command=self.stop_search)
        self.search_stop_btn.pack(side=tk.LEFT, padx=2)

        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, padx=10, fill=tk.Y)
        ttk.Label(bar, text=i18n.tr("排序:")).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(
            bar, textvariable=self.search_sort,
            values=("stars", "forks", "updated"), state="readonly", width=10,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Label(bar, text=i18n.tr("数量:")).pack(side=tk.LEFT, padx=(10, 4))
        ttk.Spinbox(bar, from_=1, to=1000, textvariable=self.search_limit, width=7).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar, text=i18n.tr("清空结果"), command=self.clear_search_results).pack(side=tk.LEFT, padx=(10, 2))

        wrap = ttk.Frame(parent)
        wrap.pack(fill=tk.BOTH, expand=True, padx=8)
        cols = [c[0] for c in SEARCH_COLUMNS]
        self.search_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for key, label, width in SEARCH_COLUMNS:
            self.search_tree.heading(key, text=i18n.tr(label))
            self.search_tree.column(
                key, width=width, anchor=tk.W, stretch=(key in ("name", "description"))
            )
        vsb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.search_tree.yview)
        self.search_tree.configure(yscrollcommand=vsb.set)
        self.search_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.search_tree.bind("<<TreeviewSelect>>", self._on_search_select)
        self.search_tree.bind("<Double-1>", self._on_search_double_click)
        self.search_tree.bind("<Button-3>", self._on_search_right_click)

        detail = ttk.LabelFrame(parent, text=i18n.tr("详情"), padding=8)
        detail.pack(fill=tk.X, padx=8, pady=8)
        self.search_detail_var = tk.StringVar(
            value=i18n.tr("选中仓库后显示详情；双击打开浏览器；右键更多操作。")
        )
        ttk.Label(
            detail, textvariable=self.search_detail_var, wraplength=1200, justify=tk.LEFT
        ).pack(fill=tk.X)

        ttk.Label(
            parent,
            text=i18n.tr("双击结果行直接打开 GitHub 项目页面；输入单个关键词会同时匹配仓库名和作者名，也支持 GitHub 搜索语法，如 language:python stars:>1000。"),
            foreground="#666", padding=(8, 4),
        ).pack(fill=tk.X)

        self._search_menu = tk.Menu(self.root, tearoff=0)
        self._search_menu.add_command(label=i18n.tr("在浏览器打开"), command=self._selected_search_op_open)
        self._search_menu.add_command(label=i18n.tr("复制链接"), command=self._selected_search_op_copy)

    def _build_config_tab(self, parent: ttk.Frame) -> None:
        f = ttk.Frame(parent, padding=16)
        f.pack(fill=tk.BOTH, expand=True)
        self.cfg_vars: Dict[str, Any] = {
            "token": tk.StringVar(value=self.cfg.token),
            "ui_language": tk.StringVar(value=_lang_display(self.cfg.ui_language)),
            "window_days": tk.IntVar(value=self.cfg.window_days),
            "fetch_limit": tk.IntVar(value=self.cfg.fetch_limit),
            "star_scan_limit": tk.IntVar(value=self.cfg.star_scan_limit),
            "star_scan_pages": tk.IntVar(value=self.cfg.star_scan_pages),
            "refresh_seconds": tk.IntVar(value=self.cfg.refresh_seconds),
            "auto_refresh": tk.BooleanVar(value=self.cfg.auto_refresh),
            "search_sort": tk.StringVar(value=self.cfg.search_sort),
            "burst_threshold": tk.IntVar(value=self.cfg.burst_threshold),
            "search_query": tk.StringVar(value=self.cfg.search_query),
        }

        r = 0
        def row(label: str, widget: tk.Widget, hint: str = "") -> None:
            nonlocal r
            ttk.Label(f, text=label).grid(row=r, column=0, sticky=tk.W, pady=6, padx=(0, 8))
            widget.grid(row=r, column=1, sticky=tk.W, pady=6)
            if hint:
                ttk.Label(f, text=hint, foreground="#666").grid(row=r, column=2, sticky=tk.W, padx=12)
            r += 1

        ttk.Label(f, text=i18n.tr("GitHub Token（必需）"), font=("Microsoft YaHei UI", 10, "bold")).grid(row=r, column=0, columnspan=3, sticky=tk.W, pady=(0, 4))
        r += 1
        tok = ttk.Entry(f, textvariable=self.cfg_vars["token"], width=54, show="•")
        row(i18n.tr("Token:"), tok, i18n.tr("Settings → Developer settings → Tokens；只存本地"))
        ttk.Label(
            f,
            text=i18n.tr("提示：Fine-grained(github_pat_) / Classic(ghp_) 均可；需能读取公开仓库的 star 历史。"),
            foreground="#666",
        ).grid(row=r, column=1, columnspan=2, sticky=tk.W)
        r += 1

        ttk.Label(f, text=i18n.tr("界面"), font=("Microsoft YaHei UI", 10, "bold")).grid(row=r, column=0, columnspan=3, sticky=tk.W, pady=(12, 4))
        r += 1
        row(
            i18n.tr("界面语言:"),
            ttk.Combobox(
                f, textvariable=self.cfg_vars["ui_language"],
                values=("中文", "English"), state="readonly", width=12,
            ),
            i18n.tr("界面文字语言"),
        )

        ttk.Label(f, text=i18n.tr("抓取参数"), font=("Microsoft YaHei UI", 10, "bold")).grid(row=r, column=0, columnspan=3, sticky=tk.W, pady=(12, 4))
        r += 1
        row(i18n.tr("时间窗口:"), ttk.Combobox(f, textvariable=self.cfg_vars["window_days"], values=(7, 30), state="readonly", width=10), i18n.tr("新增 star 统计窗口"))
        row(i18n.tr("抓取数量:"), ttk.Spinbox(f, from_=1, to=1000, textvariable=self.cfg_vars["fetch_limit"], width=10), i18n.tr("搜索结果总数"))
        row(i18n.tr("统计仓库数:"), ttk.Spinbox(f, from_=1, to=1000, textvariable=self.cfg_vars["star_scan_limit"], width=10), i18n.tr("前 N 个仓库统计新增 star"))
        row(i18n.tr("历史周数上限:"), ttk.Spinbox(f, from_=1, to=100, textvariable=self.cfg_vars["star_scan_pages"], width=10), i18n.tr("每页 30 周；7/30 天窗通常 1 页足够"))
        row(i18n.tr("搜索排序:"), ttk.Combobox(f, textvariable=self.cfg_vars["search_sort"], values=("stars", "forks", "updated"), state="readonly", width=10), i18n.tr("stars/forks/updated"))
        row(i18n.tr("搜索条件:"), ttk.Entry(f, textvariable=self.cfg_vars["search_query"], width=54), i18n.tr("GitHub search q 语法"))
        row(i18n.tr("暴涨阈值:"), ttk.Spinbox(f, from_=1, to=100000, textvariable=self.cfg_vars["burst_threshold"], width=10), i18n.tr("新增 star ≥ 阈值红色加粗"))

        ttk.Label(f, text=i18n.tr("轮询"), font=("Microsoft YaHei UI", 10, "bold")).grid(row=r, column=0, columnspan=3, sticky=tk.W, pady=(12, 4))
        r += 1
        row(i18n.tr("刷新间隔(秒):"), ttk.Spinbox(f, from_=10, to=86400, textvariable=self.cfg_vars["refresh_seconds"], width=10), i18n.tr("实时轮询间隔"))
        row(i18n.tr("启动时自动轮询:"), ttk.Checkbutton(f, variable=self.cfg_vars["auto_refresh"]), "")

        btnf = ttk.Frame(f)
        btnf.grid(row=r, column=0, columnspan=3, pady=18)
        ttk.Button(btnf, text=i18n.tr("保存配置"), command=self.save_config).pack(side=tk.LEFT, padx=4)
        ttk.Button(btnf, text=i18n.tr("重新载入"), command=self.reload_config).pack(side=tk.LEFT, padx=4)
        ttk.Label(f, text=i18n.tr("Token 仅保存在程序同目录 config.json，不上传任何服务器。"), foreground="#666").grid(row=r + 1, column=0, columnspan=3, sticky=tk.W)

    def _build_rules_tab(self, parent: ttk.Frame) -> None:
        f = ttk.Frame(parent, padding=12)
        f.pack(fill=tk.BOTH, expand=True)
        left = ttk.Frame(f)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        ttk.Label(left, text=i18n.tr("分类")).pack(anchor=tk.W)
        self.rule_list = tk.Listbox(left, width=18, height=18, exportselection=False)
        self.rule_list.pack(fill=tk.Y, pady=4)
        self.rule_list.bind("<<ListboxSelect>>", self._on_rule_select)

        right = ttk.Frame(f)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.rule_cat_var = tk.StringVar(value="")
        row1 = ttk.Frame(right)
        row1.pack(fill=tk.X, pady=4)
        ttk.Label(row1, text=i18n.tr("分类名称:")).pack(side=tk.LEFT)
        self.rule_cat_entry = ttk.Entry(row1, textvariable=self.rule_cat_var, width=24)
        self.rule_cat_entry.pack(side=tk.LEFT, padx=4)

        ttk.Label(right, text=i18n.tr("关键词（英文逗号或换行分隔，匹配名称/topic/简介/README）")).pack(anchor=tk.W, pady=(10, 2))
        self.rule_kw_text = tk.Text(right, width=70, height=14)
        self.rule_kw_text.pack(fill=tk.BOTH, expand=True)

        bf = ttk.Frame(right)
        bf.pack(fill=tk.X, pady=10)
        ttk.Button(bf, text=i18n.tr("新增分类"), command=self.add_rule).pack(side=tk.LEFT, padx=2)
        ttk.Button(bf, text=i18n.tr("保存修改"), command=self.save_rule).pack(side=tk.LEFT, padx=2)
        ttk.Button(bf, text=i18n.tr("删除分类"), command=self.delete_rule).pack(side=tk.LEFT, padx=2)
        ttk.Button(bf, text=i18n.tr("恢复内置规则"), command=self.reset_rules).pack(side=tk.LEFT, padx=2)
        ttk.Button(bf, text=i18n.tr("对现有仓库重新分类"), command=self.reclassify).pack(side=tk.LEFT, padx=2)
        self._refresh_rule_list()

    # ---------------- 事件与数据 ----------------
    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self._set_status(str(payload))
                elif kind == "snapshot":
                    repos_data, msg = payload
                    self.repos = [Repo.from_dict(d) for d in repos_data]
                    self._apply_view()
                    self._set_status(str(msg))
                elif kind == "done":
                    self._set_status(str(payload))
                    self.progress.stop()
                    self._sync_buttons()
                elif kind == "request_fetch":
                    self.start_fetch()
                elif kind == "search_status":
                    self._set_status(str(payload))
                elif kind == "search_result":
                    data, _q = payload
                    self.search_results = [Repo.from_dict(d) for d in data]
                    self._apply_search_view()
                elif kind == "search_done":
                    self._set_status(str(payload))
                    self._sync_buttons()
        except queue.Empty:
            pass
        # 托盘消息轮询（主线程），处理双击恢复/右键菜单
        try:
            self._tray.pump()
        except Exception:  # noqa: BLE001 - 托盘异常不影响主循环
            pass
        self._ui_after = self.root.after(120, self._poll_events)

    def _set_status(self, msg: str) -> None:
        # 始终保存中文源文本，语言切换后状态栏可重新翻译
        self.status = msg
        self.status_var.set(i18n.status_tr(msg))
        try:
            self._tray.update_tip(self._tray_tip())
        except Exception:  # noqa: BLE001 - 托盘未启动时忽略
            pass

    def _sync_buttons(self) -> None:
        running = self.fetcher.is_running()
        self.root.title(
            i18n.tr("GitHub 趋势雷达 v1.0")
            + (i18n.tr(" · 抓取中…") if running else "")
        )
        if running:
            self.progress.start(80)
        else:
            self.progress.stop()
        if hasattr(self, "search_btn"):
            self.search_btn.config(
                text=i18n.tr("搜索中…") if self.searcher.is_running() else i18n.tr("搜索")
            )

    def _apply_search_view(self) -> None:
        for item in self.search_tree.get_children():
            self.search_tree.delete(item)
        for idx, r in enumerate(self.search_results):
            self.search_tree.insert(
                "", tk.END, iid=str(idx),
                values=(
                    r.name, r.owner, r.stars, r.forks, r.language, r.license,
                    format_minute(r.updated_at), r.description,
                ),
            )
        # 语言切换重建控件后恢复选中项，详情不丢失
        keep = self.search_selected_idx
        if keep is not None and 0 <= keep < len(self.search_results):
            self.search_tree.selection_set(str(keep))
        else:
            self.search_selected_idx = None
        self._update_search_detail()

    def _on_search_select(self, _e: Any) -> None:
        sel = self.search_tree.selection()
        if not sel:
            self.search_selected_idx = None
        else:
            try:
                self.search_selected_idx = int(sel[0])
            except ValueError:
                self.search_selected_idx = None
        self._update_search_detail()

    def _update_search_detail(self) -> None:
        r = self._selected_search_repo()
        if not r:
            self.search_detail_var.set(
                i18n.tr("选中仓库后显示详情；双击打开浏览器；右键更多操作。")
            )
            return
        self.search_detail_var.set(
            f"{r.full_name}  |  {r.html_url}\n"
            + i18n.tr("简介:") + " " + (r.description or "—") + "\n"
            + i18n.tr(
                "总★ {stars}  Fork {forks}  开发语言 {lang}  License {license}",
                stars=r.stars, forks=r.forks, lang=r.language or "—",
                license=r.license or "—",
            ) + "\n"
            + i18n.tr(
                "创建 {created}  更新 {updated}  作者 {owner}",
                created=format_minute(r.created_at),
                updated=format_minute(r.updated_at),
                owner=r.owner or "—",
            )
        )

    def _selected_search_repo(self) -> Optional[Repo]:
        sel = self.search_tree.selection()
        if not sel:
            return None
        try:
            idx = int(sel[0])
        except ValueError:
            return None
        return self.search_results[idx] if 0 <= idx < len(self.search_results) else None

    @staticmethod
    def _open_external(url: str) -> None:
        """用 ShellExecute 打开外部链接，不会闪出 cmd 控制台窗口。"""
        if not url:
            return
        try:
            if hasattr(os, "startfile"):
                os.startfile(url)  # type: ignore[attr-defined]
            else:
                webbrowser.open(url)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(i18n.tr("错误"), str(e))

    def _on_search_double_click(self, e: Any) -> None:
        item = self.search_tree.identify_row(e.y)
        if not item:
            return
        try:
            idx = int(item)
        except ValueError:
            return
        if 0 <= idx < len(self.search_results):
            self._open_external(self.search_results[idx].html_url)

    def _on_search_right_click(self, e: Any) -> None:
        item = self.search_tree.identify_row(e.y)
        if not item:
            return
        self.search_tree.selection_set(item)
        try:
            self.search_selected_idx = int(item)
        except ValueError:
            self.search_selected_idx = None
        self._update_search_detail()
        self._search_menu.tk_popup(e.x_root, e.y_root)

    def _selected_search_op_open(self) -> None:
        r = self._selected_search_repo()
        if not r:
            messagebox.showinfo(i18n.tr("提示"), i18n.tr("请先选中一个仓库"))
            return
        self._open_external(r.html_url)

    def _selected_search_op_copy(self) -> None:
        r = self._selected_search_repo()
        if not r:
            messagebox.showinfo(i18n.tr("提示"), i18n.tr("请先选中一个仓库"))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(r.html_url)
        self._set_status("已复制链接: " + r.html_url)

    def _visible_repos(self) -> List[Repo]:
        cat = self.filter_category.get()
        lang = self.filter_language.get()
        kw = self.keyword.get().strip().lower()
        out = [r for r in self.repos if self.show_ignored.get() or not r.ignored]
        if not _is_all(cat):
            # 英文界面显示英文分类名，过滤时还原为数据里的中文规范值
            cat_key = i18n.category_key(cat)
            out = [r for r in out if r.category == cat_key]
        if not _is_all(lang):
            out = [r for r in out if r.language == lang]
        if kw:
            out = [r for r in out if kw in (r.full_name + " " + r.description + " " + " ".join(r.topics)).lower()]
        key = self.sort_key
        out.sort(key=lambda r: (
            getattr(r, key) if key != "updated_at" else r.updated_at or ""
        ) if not isinstance(getattr(r, key), str) else (getattr(r, key) or "").lower(),
        reverse=self.sort_reverse)
        return out

    def _apply_view(self) -> None:
        # 更新筛选选项；“全部”按当前界面语言显示
        all_label = i18n.tr("全部")
        cats = [all_label] + sorted({i18n.category_display(r.category) for r in self.repos if r.category})
        langs = [all_label] + sorted({r.language for r in self.repos if r.language})
        self.cat_combo["values"] = cats
        self.lang_combo["values"] = langs
        if self.filter_category.get() not in cats:
            self.filter_category.set(all_label)
        if self.filter_language.get() not in langs:
            self.filter_language.set(all_label)
        self.cat_menu.delete(0, tk.END)
        for c in [r.category for r in self.rules]:
            # 菜单显示按语言切换，command 仍传数据规范值
            self.cat_menu.add_command(
                label=i18n.category_display(c),
                command=lambda cc=c: self._selected_op("category", cc),
            )

        for item in self.tree.get_children():
            self.tree.delete(item)
        for r in self._visible_repos():
            tags = []
            if r.new_stars >= self.cfg.burst_threshold:
                tags.append("burst")
            elif r.new_stars > 0:
                tags.append("growth")
            if r.watched:
                tags.append("watched")
            star = f"{r.new_stars}{'+' if r.new_stars_partial else ''}"
            self.tree.insert(
                "", tk.END, iid=str(r.id), tags=tuple(tags),
                values=(
                    i18n.category_display(r.category), r.name, r.owner, star, r.stars, r.forks,
                    r.language, r.license, format_minute(r.updated_at),
                ),
            )
        self._update_detail()

    def _sort_by(self, key: str) -> None:
        if key not in SORT_KEYS:
            return
        if self.sort_key == key:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_key = key
            self.sort_reverse = True
        self._apply_view()

    def _selected_repo(self) -> Optional[Repo]:
        if self.selected_id is None:
            return None
        return next((r for r in self.repos if r.id == self.selected_id), None)

    def _on_select(self, _e: Any) -> None:
        sel = self.tree.selection()
        if sel:
            try:
                self.selected_id = int(sel[0])
            except ValueError:
                self.selected_id = None
        else:
            self.selected_id = None
        self._update_detail()

    def _update_detail(self) -> None:
        r = self._selected_repo()
        if not r:
            self.detail_var.set(i18n.tr("选中仓库后显示详情；双击打开浏览器；右键更多操作。"))
            return
        new_stars = f"{r.new_stars}{'+' if r.new_stars_partial else ''}"
        self.detail_var.set(
            f"{r.full_name}  |  {r.html_url}\n"
            f"{i18n.tr('简介:')} {r.description or '—'}\n"
            + i18n.tr(
                "总★ {stars}  新增★ {new}（近{days}天）  Fork {forks}  开发语言 {lang}  License {license}",
                stars=r.stars, new=new_stars, days=r.window_days, forks=r.forks,
                lang=r.language or "—", license=r.license or "—",
            ) + "\n"
            + i18n.tr(
                "创建 {created}  更新 {updated}  分类 {cat}",
                created=format_minute(r.created_at), updated=format_minute(r.updated_at),
                cat=i18n.category_display(r.category),
            )
            + ("  " + i18n.tr("★已关注") if r.watched else "")
            + ("  " + i18n.tr("[已忽略]") if r.ignored else "")
        )

    def _on_double_click(self, _e: Any) -> None:
        self._selected_op("open")

    def _on_right_click(self, e: Any) -> None:
        item = self.tree.identify_row(e.y)
        if item:
            self.tree.selection_set(item)
            try:
                self.selected_id = int(item)
            except ValueError:
                return
            self._update_detail()
            self._menu.tk_popup(e.x_root, e.y_root)

    def _selected_op(self, op: str, value: str = "") -> None:
        r = self._selected_repo()
        if not r:
            messagebox.showinfo(i18n.tr("提示"), i18n.tr("请先选中一个仓库"))
            return
        if op == "open":
            self._open_external(r.html_url)
        elif op == "copy":
            self.root.clipboard_clear()
            self.root.clipboard_append(r.html_url)
            self._set_status("已复制链接: " + r.html_url)
        elif op == "watch":
            r.watched = not r.watched
            self._persist_repos()
            self._apply_view()
        elif op == "ignore":
            r.ignored = not r.ignored
            self._persist_repos()
            self._apply_view()
        elif op == "category":
            r.category = value
            r.manual_category = True
            self._persist_repos()
            # 选完分类后直接切到该分类，用户不必再手动点筛选
            self.filter_category.set(i18n.category_display(value))
            self._apply_view()

    def _persist_repos(self) -> None:
        storage.save_json("repos.json", [r.to_dict() for r in self.repos])

    # ---------------- 操作 ----------------
    def start_fetch(self) -> None:
        if self.fetcher.is_running():
            return
        if not self.cfg.token.strip():
            messagebox.showwarning(
                i18n.tr("缺少 Token"),
                i18n.tr("统计新增 star 依赖 GitHub 的 stargazers/history 接口，需要 Token。请先到「配置」页填写（Fine-grained 或 Classic 均可）。"),
            )
            self.notebook.select(self.tab_cfg)
            return
        ok = self.fetcher.start(self.cfg, self.rules, self.repos)
        if ok:
            self._set_status("抓取已启动…")
            self._sync_buttons()

    def stop_fetch(self) -> None:
        self.fetcher.stop()
        self._set_status("正在停止抓取…")

    # ---------------- 全站搜索 ----------------
    def start_search(self) -> None:
        if self.searcher.is_running():
            return
        q = self.search_keyword.get().strip()
        if not q:
            messagebox.showwarning(i18n.tr("提示"), i18n.tr("请输入搜索关键词"))
            return
        try:
            limit = int(self.search_limit.get())
        except (ValueError, TypeError):
            limit = 50
        limit = max(1, min(limit, 1000))
        self.search_limit.set(limit)
        if self.searcher.start(self.cfg.token, q, self.search_sort.get(), limit):
            self._set_status("正在全站搜索：" + q)
            self._sync_buttons()

    def stop_search(self) -> None:
        self.searcher.stop()
        self._set_status("正在停止全站搜索…")
        self._sync_buttons()

    def clear_search_results(self) -> None:
        self.search_results = []
        self.search_selected_idx = None
        self._apply_search_view()
        self._set_status("已清空全站搜索结果")

    def toggle_polling(self) -> None:
        if getattr(self.fetcher, "_poll_thread", None) and self.fetcher._poll_thread.is_alive():
            self.fetcher.stop_polling()
            self.poll_btn.config(text=i18n.tr("启动轮询"))
            self._set_status("轮询已停止")
        else:
            self._toggle_polling(force_on=True)

    def _toggle_polling(self, force_on: bool = False) -> None:
        self.fetcher.start_polling(
            self.cfg,
            lambda: self.rules,
            lambda: self.repos,
        )
        self.poll_btn.config(text=i18n.tr("停止轮询"))
        self._set_status(f"轮询已启动，每 {self.cfg.refresh_seconds} 秒刷新")

    def save_config(self) -> None:
        try:
            old_lang = self.cfg.ui_language
            for k, v in self.cfg_vars.items():
                value = v.get()
                if k == "ui_language":
                    value = _lang_code(str(value))
                setattr(self.cfg, k, value)
            self.cfg = Config.from_dict(self.cfg.to_dict())
            storage.save_json("config.json", self.cfg.to_dict())
            if self.cfg.ui_language != old_lang:
                self._apply_language(self.cfg.ui_language)
            self._set_status("配置已保存")
            messagebox.showinfo(i18n.tr("配置"), i18n.tr("配置已保存到 config.json"))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(i18n.tr("错误"), i18n.tr("保存失败：{err}", err=str(e)))

    def reload_config(self) -> None:
        old_lang = self.cfg.ui_language
        self.cfg = Config.from_dict(storage.load_json("config.json", Config().to_dict()))
        for k, v in self.cfg_vars.items():
            value = getattr(self.cfg, k)
            if k == "ui_language":
                value = _lang_display(str(value))
            v.set(value)
        if self.cfg.ui_language != old_lang:
            self._apply_language(self.cfg.ui_language)
        # 重新载入后当前页的控件已是新语言，状态栏同步刷新
        self._set_status("配置已重新载入")

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            title=i18n.tr("导出 CSV"), defaultextension=".csv",
            filetypes=[(i18n.tr("CSV 文件"), "*.csv"), (i18n.tr("所有文件"), "*.*")],
            initialfile=f"github-trend-{datetime.now():%Y%m%d-%H%M}.csv",
        )
        if not path:
            return
        rows = self._visible_repos()
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow([
                    i18n.tr("分类"), i18n.tr("仓库名称"), i18n.tr("作者"), i18n.tr("链接"),
                    i18n.tr("简介"), i18n.tr("总star"), i18n.tr("fork"),
                    i18n.tr("近{days}日新增star", days=self.cfg.window_days),
                    i18n.tr("数据是否估算"), i18n.tr("主要语言"),
                    i18n.tr("license"), i18n.tr("创建时间"), i18n.tr("更新时间"),
                    i18n.tr("是否关注"), i18n.tr("是否忽略"),
                ])
                for r in rows:
                    w.writerow([
                        r.category, r.name, r.owner, r.html_url, r.description,
                        r.stars, r.forks, r.new_stars,
                        "true" if r.new_stars_partial else "false",
                        r.language, r.license,
                        format_minute(r.created_at), format_minute(r.updated_at),
                        "true" if r.watched else "false", "true" if r.ignored else "false",
                    ])
            self._set_status(f"CSV 已导出：{path}（{len(rows)} 行）")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(i18n.tr("导出失败"), str(e))

    # ---------------- 规则页 ----------------
    def _refresh_rule_list(self) -> None:
        self.rule_list.delete(0, tk.END)
        for r in self.rules:
            self.rule_list.insert(tk.END, i18n.category_display(r.category))

    def _on_rule_select(self, _e: Any) -> None:
        sel = self.rule_list.curselection()
        if not sel:
            return
        r = self.rules[sel[0]]
        self.rule_cat_var.set(i18n.category_display(r.category))
        self.rule_kw_text.delete("1.0", tk.END)
        self.rule_kw_text.insert("1.0", ", ".join(r.keywords))

    def _save_rules(self) -> None:
        storage.save_json("rules.json", classifier.rule_to_dicts(self.rules))

    def add_rule(self) -> None:
        cat = i18n.category_key(self.rule_cat_var.get().strip())
        if not cat:
            messagebox.showwarning(i18n.tr("提示"), i18n.tr("请输入分类名称"))
            return
        if any(r.category == cat for r in self.rules):
            messagebox.showwarning(i18n.tr("提示"), i18n.tr("该分类已存在"))
            return
        kws = [k.strip() for k in self.rule_kw_text.get("1.0", tk.END).replace("\n", ",").split(",") if k.strip()]
        self.rules.append(Rule(category=cat, keywords=kws))
        self._save_rules()
        self._refresh_rule_list()
        self._set_status(f"已新增分类：{i18n.category_display(cat)}")

    def save_rule(self) -> None:
        sel = self.rule_list.curselection()
        if not sel:
            messagebox.showwarning(i18n.tr("提示"), i18n.tr("请先选择一个分类"))
            return
        idx = sel[0]
        old = self.rules[idx].category
        new_cat = i18n.category_key(self.rule_cat_var.get().strip()) or old
        kws = [k.strip() for k in self.rule_kw_text.get("1.0", tk.END).replace("\n", ",").split(",") if k.strip()]
        self.rules[idx] = Rule(category=new_cat, keywords=kws)
        if new_cat != old:
            for r in self.repos:
                if r.category == old and not r.manual_category:
                    r.category = new_cat
            self._persist_repos()
        self._save_rules()
        self._refresh_rule_list()
        self._apply_view()
        self._set_status(f"分类规则已保存：{i18n.category_display(new_cat)}")

    def delete_rule(self) -> None:
        sel = self.rule_list.curselection()
        if not sel:
            return
        cat = self.rules[sel[0]].category
        if messagebox.askyesno(i18n.tr("确认"), i18n.tr("删除分类「{cat}」的规则？", cat=i18n.category_display(cat))):
            self.rules.pop(sel[0])
            self._save_rules()
            self._refresh_rule_list()
            self.rule_kw_text.delete("1.0", tk.END)

    def reset_rules(self) -> None:
        if messagebox.askyesno(i18n.tr("确认"), i18n.tr("恢复内置 11 类规则？自定义规则将被覆盖。")):
            self.rules = classifier.default_rules()
            self._save_rules()
            self._refresh_rule_list()
            self._set_status("已恢复内置规则")

    def reclassify(self) -> None:
        classifier.classify_all(self.repos, self.rules)
        self._persist_repos()
        self._apply_view()
        self._set_status("已按当前规则重新分类全部仓库")

    # ---------------- 语言切换 ----------------
    def _tray_labels(self) -> Dict[str, str]:
        return {
            "show": i18n.tr("显示主窗口"),
            "fetch": i18n.tr("开始抓取"),
            "quit": i18n.tr("退出（完全关闭）"),
        }

    def _apply_language(self, lang: str) -> None:
        self.cfg.ui_language = "en" if lang == "en" else "zh"
        i18n.set_language(self.cfg.ui_language)
        self._tray.set_labels(self._tray_labels())
        self._rebuild_ui()

    def _rebuild_ui(self) -> None:
        """切换语言后重建整棵控件树，所有静态文案立即生效。"""
        tab_index = 0
        try:
            tab_index = self.notebook.index(self.notebook.select())
        except Exception:  # noqa: BLE001 - 初次构建时可能还没有 notebook
            pass
        poll_running = bool(
            getattr(self.fetcher, "_poll_thread", None)
            and self.fetcher._poll_thread.is_alive()
        )
        for child in list(self.root.winfo_children()):
            child.destroy()
        self._build_ui()
        self._apply_view()
        self._apply_search_view()
        try:
            self.notebook.select(tab_index)
        except Exception:  # noqa: BLE001
            pass
        if poll_running:
            self.poll_btn.config(text=i18n.tr("停止轮询"))
        self._set_status(self.status)
        self._sync_buttons()

    # ---------------- 托盘 ----------------
    def hide_to_tray(self) -> None:
        """点关闭按钮：隐藏窗口到系统托盘，程序继续运行（轮询/抓取不受影响）。"""
        self._persist_repos()
        try:
            self._tray.show()
            self.root.withdraw()  # 隐藏窗口而非销毁
            self._set_status("已最小化到系统托盘；双击托盘图标恢复，右键退出。")
        except Exception as e:  # noqa: BLE001 - 托盘不可用时退化为普通关闭
            self._set_status(f"托盘不可用（{e}），改为直接退出")
            self.quit_app()

    def _tray_tip(self) -> str:
        base = i18n.tr("GitHub 趋势雷达")
        if self.fetcher.is_running():
            return base + i18n.tr(" · 抓取中…")
        if self.repos:
            return base + i18n.tr(" · {count} 个仓库", count=len(self.repos))
        return base

    def _on_tray_event(self, action: str, _x: int, _y: int) -> None:
        """pystray 回调在其自身线程，必须切回 tkinter 主线程处理 GUI。"""
        self.root.after(0, lambda: self._handle_tray(action))

    def _handle_tray(self, action: str, _x: int = 0, _y: int = 0) -> None:
        if action == "show":
            self.restore_from_tray()
        elif action == "fetch":
            self.restore_from_tray()
            self.start_fetch()
        elif action == "quit":
            self.quit_app()

    def restore_from_tray(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self._tray.hide()
        self._set_status("已从托盘恢复。")

    def quit_app(self) -> None:
        """真正退出：停止抓取与轮询、保存数据、移除托盘、销毁窗口。"""
        self.fetcher.stop()
        self.fetcher.stop_polling()
        self.searcher.stop()
        self._tray.dispose()
        if self._ui_after:
            try:
                self.root.after_cancel(self._ui_after)
            except tk.TclError:
                pass
        self._persist_repos()
        self.root.destroy()

    _on_close = hide_to_tray  # 窗口关闭按钮默认走“最小化到托盘”


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
