"""界面中英文文案。

中文字符串作为源文案；切到英文时按表映射。这样状态栏/弹窗可以先存中文源文本，
语言切换后再统一翻译，避免后台线程和 UI 语言状态耦合。
"""
from __future__ import annotations

import re
from typing import Any, Dict, Tuple

_LANG = "zh"

# 英文映射；未列出的条目保持中文原文。
TEXTS: Dict[str, str] = {
    # 主窗口 / 菜单
    "GitHub 趋势雷达 v1.0": "GitHub Trend Radar v1.0",
    " · 抓取中…": " · Fetching…",
    "GitHub 趋势雷达": "GitHub Trend Radar",
    "结果列表": "Results",
    "配置": "Settings",
    "分类规则": "Category Rules",
    "文件": "File",
    "导出 CSV": "Export CSV",
    "最小化到托盘": "Minimize to Tray",
    "退出（完全关闭）": "Exit (Quit)",
    "开始抓取": "Start Fetch",
    "停止抓取": "Stop Fetch",
    "启动轮询": "Start Polling",
    "停止轮询": "Stop Polling",
    "显示主窗口": "Show Main Window",
    "分类:": "Category:",
    "开发语言:": "Programming Language:",
    "搜索:": "Search:",
    "筛选": "Filter",
    "显示已忽略": "Show Ignored",
    "全部": "All",

    # 全站搜索页
    "全站搜索": "Global Search",
    "关键词:": "Keywords:",
    "搜索": "Search",
    "停止搜索": "Stop Search",
    "排序:": "Sort by:",
    "数量:": "Limit:",
    "清空结果": "Clear Results",
    "双击结果行直接打开 GitHub 项目页面；输入单个关键词会同时匹配仓库名和作者名，也支持 GitHub 搜索语法，如 language:python stars:>1000。": "Double-click a result to open its GitHub page; a single keyword matches both repository and owner names. GitHub syntax is also supported, e.g. language:python stars:>1000.",
    "搜索中…": "Searching…",
    "请输入搜索关键词": "Enter a search keyword",
    "正在停止全站搜索…": "Stopping global search…",
    "已清空全站搜索结果": "Global search results cleared",

    # 表格列
    "分类": "Category",
    "仓库": "Repository",
    "作者": "Owner",
    "新增★": "New ★",
    "总★": "Stars",
    "Fork": "Forks",
    "开发语言": "Programming Language",
    "语言": "Language",
    "License": "License",
    "更新时间": "Updated",

    # 详情 / 右键菜单
    "详情": "Details",
    "选中仓库后显示详情；双击打开浏览器；右键更多操作。": "Select a repository for details; double-click to open in browser; right-click for more actions.",
    "简介:": "Description:",
    "总★ {stars}  新增★ {new}（近{days}天）  Fork {forks}  开发语言 {lang}  License {license}": "Stars {stars}  New ★ {new} (last {days} days)  Forks {forks}  Language {lang}  License {license}",
    "创建 {created}  更新 {updated}  分类 {cat}": "Created {created}  Updated {updated}  Category {cat}",
    "总★ {stars}  Fork {forks}  开发语言 {lang}  License {license}": "Stars {stars}  Forks {forks}  Programming Language {lang}  License {license}",
    "创建 {created}  更新 {updated}  作者 {owner}": "Created {created}  Updated {updated}  Owner {owner}",
    "★已关注": "★ Watched",
    "[已忽略]": "[Ignored]",
    "在浏览器打开": "Open in Browser",
    "复制链接": "Copy Link",
    "标记 / 取消关注": "Toggle Watch",
    "忽略 / 恢复该仓库": "Ignore / Restore Repository",
    "修改分类": "Change Category",

    # 配置页
    "GitHub Token（必需）": "GitHub Token (Required)",
    "Token:": "Token:",
    "Settings → Developer settings → Tokens；只存本地": "Settings → Developer settings → Tokens; stored locally only",
    "提示：Fine-grained(github_pat_) / Classic(ghp_) 均可；需能读取公开仓库的 star 历史。": "Tip: Fine-grained (github_pat_) or Classic (ghp_) both work; must be able to read public repository star history.",
    "界面": "Interface",
    "界面语言:": "Interface Language:",
    "界面文字语言": "UI text language",
    "抓取参数": "Fetch Settings",
    "时间窗口:": "Time Window:",
    "新增 star 统计窗口": "New-star statistics window",
    "抓取数量:": "Fetch Limit:",
    "搜索结果总数": "Total search results",
    "统计仓库数:": "Repositories to Scan:",
    "前 N 个仓库统计新增 star": "Count new stars for the first N repositories",
    "历史周数上限:": "Max History Weeks:",
    "每页 30 周；7/30 天窗通常 1 页足够": "30 weeks per page; 1 page is usually enough for a 7/30-day window",
    "搜索排序:": "Search Sort:",
    "stars/forks/updated": "stars/forks/updated",
    "搜索条件:": "Search Query:",
    "GitHub search q 语法": "GitHub search q syntax",
    "暴涨阈值:": "Burst Threshold:",
    "新增 star ≥ 阈值红色加粗": "New stars ≥ threshold shown in bold red",
    "轮询": "Polling",
    "刷新间隔(秒):": "Refresh Interval (s):",
    "实时轮询间隔": "Live polling interval",
    "启动时自动轮询:": "Auto-start Polling:",
    "保存配置": "Save Settings",
    "重新载入": "Reload",
    "Token 仅保存在程序同目录 config.json，不上传任何服务器。": "Token is stored only in config.json next to the program; never uploaded.",

    # 分类规则页
    "分类名称:": "Category Name:",
    "关键词（英文逗号或换行分隔，匹配名称/topic/简介/README）": "Keywords (comma or newline separated; match name/topic/description/README)",
    "新增分类": "Add Category",
    "保存修改": "Save Changes",
    "删除分类": "Delete Category",
    "恢复内置规则": "Restore Built-in Rules",
    "对现有仓库重新分类": "Reclassify Existing Repositories",

    # 弹窗
    "提示": "Notice",
    "错误": "Error",
    "缺少 Token": "Missing Token",
    "统计新增 star 依赖 GitHub 的 stargazers/history 接口，需要 Token。请先到「配置」页填写（Fine-grained 或 Classic 均可）。": "Counting new stars requires the GitHub stargazers/history endpoint and a Token. Set it on the Settings page (Fine-grained or Classic).",
    "导出失败": "Export Failed",
    "CSV 文件": "CSV Files",
    "所有文件": "All Files",
    "保存失败：{err}": "Save failed: {err}",
    "请输入分类名称": "Enter a category name",
    "该分类已存在": "Category already exists",
    "请先选择一个分类": "Select a category first",
    "确认": "Confirm",
    "删除分类「{cat}」的规则？": "Delete rules for category \"{cat}\"?",
    "恢复内置 11 类规则？自定义规则将被覆盖。": "Restore 11 built-in categories? Custom rules will be overwritten.",

    # CSV 表头
    "仓库名称": "Repository",
    "链接": "URL",
    "简介": "Description",
    "总star": "Stars",
    "fork": "Forks",
    "近{days}日新增star": "New stars in last {days} days",
    "数据是否估算": "Estimated",
    "主要语言": "Programming Language",
    "license": "License",
    "创建时间": "Created At",
    "是否关注": "Watched",
    "是否忽略": "Ignored",

    # 状态栏 / 运行提示（源文本）
    "就绪。配置 Token 后点「开始抓取」。": "Ready. Set a Token, then click Start Fetch.",
    "正在调用 GitHub Search API 搜索仓库…": "Calling GitHub Search API…",
    "搜索完成，准备统计新增 star…": "Search complete; counting new stars…",
    "抓取已启动…": "Fetch started…",
    "正在停止抓取…": "Stopping fetch…",
    "轮询已停止": "Polling stopped",
    "配置已保存": "Settings saved",
    "配置已保存到 config.json": "Settings saved to config.json",
    "配置已重新载入": "Settings reloaded",
    "已复制链接: {url}": "Link copied: {url}",
    "轮询已启动，每 {seconds} 秒刷新": "Polling started; refresh every {seconds} seconds",
    "CSV 已导出：{path}（{count} 行）": "CSV exported: {path} ({count} rows)",
    "已按当前规则重新分类全部仓库": "All repositories reclassified with current rules",
    "已新增分类：{cat}": "Category added: {cat}",
    "分类规则已保存：{cat}": "Category rule saved: {cat}",
    "已恢复内置规则": "Built-in rules restored",
    "已最小化到系统托盘；双击托盘图标恢复，右键退出。": "Minimized to tray; double-click icon to restore, right-click to quit.",
    "托盘不可用（{err}），改为直接退出": "Tray unavailable ({err}); quitting instead",
    "已从托盘恢复。": "Restored from tray.",
    " · {count} 个仓库": " · {count} repositories",
    "抓取中止：{err}": "Fetch aborted: {err}",
    "抓取失败：{err}": "Fetch failed: {err}",
    "抓取异常：{kind}: {err}": "Fetch exception: {kind}: {err}",
    "统计 {repo} 失败：{err}（继续下一个）": "Failed to count {repo}: {err} (continuing)",
    "正在统计新增 star（{i}/{n}）：{repo}": "Counting new stars ({i}/{n}): {repo}",
    "抓取完成：{total} 个仓库，统计 {scan} 个近 {days} 天新增 star{failed}。": "Fetch complete: {total} repositories, counted new stars for {scan} repositories over the last {days} days{failed}.",
    "，{count} 个失败": ", {count} failed",
    "正在全站搜索：{query}": "Searching GitHub: {query}",
    "全站搜索完成：找到 {count} 个仓库。": "Search complete: {count} repositories found.",
    "搜索中止：{err}": "Search aborted: {err}",
    "搜索失败：{err}": "Search failed: {err}",
    "搜索异常：{kind}: {err}": "Search exception: {kind}: {err}",
}

# 内置分类的英文显示名；分类数据本身仍以中文为规范值存 repos/rules。
CATEGORY_EN: Dict[str, str] = {
    "运维&基础设施": "DevOps & Infrastructure",
    "网络安全": "Cybersecurity",
    "AI大模型/推理": "AI / LLM Inference",
    "前端": "Frontend",
    "后端": "Backend",
    "金融量化": "Quant & Finance",
    "新闻资讯": "News & RSS",
    "存储数据库": "Storage & Databases",
    "监控可观测": "Monitoring & Observability",
    "低代码": "Low-Code",
    "其他": "Other",
}


def category_display(cat: str) -> str:
    """按当前界面语言返回分类显示名。"""
    return CATEGORY_EN.get(cat, cat) if _LANG == "en" and cat else cat


def category_key(text: str) -> str:
    """把界面上看到的分类名还原为数据里的规范中文值。"""
    if _LANG != "en" or not text:
        return text
    for key, en in CATEGORY_EN.items():
        if text == en:
            return key
    return text

# 状态栏动态文本的模式匹配：(正则, 中文模板, 正则组名顺序)
_STATUS_PATTERNS: Tuple[Tuple[re.Pattern[str], str, Tuple[str, ...]], ...] = (
    (re.compile(r"^抓取完成：(\d+) 个仓库，统计 (\d+) 个近 (\d+) 天新增 star(?:，(\d+) 个失败)?。$"),
     "抓取完成：{total} 个仓库，统计 {scan} 个近 {days} 天新增 star{failed}。",
     ("total", "scan", "days", "failed")),
    (re.compile(r"^已复制链接: (.+)$"), "已复制链接: {url}", ("url",)),
    (re.compile(r"^轮询已启动，每 (\d+) 秒刷新$"), "轮询已启动，每 {seconds} 秒刷新", ("seconds",)),
    (re.compile(r"^CSV 已导出：(.+)（(\d+) 行）$"), "CSV 已导出：{path}（{count} 行）", ("path", "count")),
    (re.compile(r"^已新增分类：(.+)$"), "已新增分类：{cat}", ("cat",)),
    (re.compile(r"^分类规则已保存：(.+)$"), "分类规则已保存：{cat}", ("cat",)),
    (re.compile(r"^托盘不可用（(.+)），改为直接退出$"), "托盘不可用（{err}），改为直接退出", ("err",)),
    (re.compile(r"^抓取中止：(.+)$"), "抓取中止：{err}", ("err",)),
    (re.compile(r"^抓取失败：(.+)$"), "抓取失败：{err}", ("err",)),
    (re.compile(r"^抓取异常：([^:]+): (.+)$"), "抓取异常：{kind}: {err}", ("kind", "err")),
    (re.compile(r"^统计 (.+) 失败：(.+)（继续下一个）$"), "统计 {repo} 失败：{err}（继续下一个）", ("repo", "err")),
    (re.compile(r"^正在统计新增 star（(\d+)/(\d+)）：(.+)$"), "正在统计新增 star（{i}/{n}）：{repo}", ("i", "n", "repo")),
    (re.compile(r"^正在全站搜索：(.+)$"), "正在全站搜索：{query}", ("query",)),
    (re.compile(r"^全站搜索完成：找到 (\d+) 个仓库。$"), "全站搜索完成：找到 {count} 个仓库。", ("count",)),
    (re.compile(r"^搜索中止：(.+)$"), "搜索中止：{err}", ("err",)),
    (re.compile(r"^搜索失败：(.+)$"), "搜索失败：{err}", ("err",)),
    (re.compile(r"^搜索异常：([^:]+): (.+)$"), "搜索异常：{kind}: {err}", ("kind", "err")),
)


def set_language(lang: str) -> None:
    """设置当前界面语言；仅接受 zh/en，其他值回退到中文。"""
    global _LANG
    _LANG = "en" if lang == "en" else "zh"


def get_language() -> str:
    return _LANG


def tr(text: str, **kwargs: Any) -> str:
    """翻译静态文案；kwargs 用于替换模板占位符。"""
    out = TEXTS.get(text, text) if _LANG == "en" else text
    if kwargs:
        try:
            out = out.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            pass
    return out


def status_tr(msg: str) -> str:
    """翻译状态栏中文源文本，包含后台线程发来的动态消息。"""
    if _LANG == "zh" or not msg:
        return msg
    out = TEXTS.get(msg)
    if out is not None:
        return out
    for pattern, template, groups in _STATUS_PATTERNS:
        m = pattern.match(msg)
        if not m:
            continue
        values = dict(zip(groups, m.groups()))
        if "failed" in values:
            failed = values.pop("failed")
            values["failed"] = tr("，{count} 个失败", count=failed) if failed else ""
        return tr(template, **values)
    return msg
