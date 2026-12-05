# GitHub 趋势雷达（Python 版）

Windows 离线桌面工具：抓取 GitHub 热门仓库，按**近 7/30 天新增 star**排序，自动分类，本地持久化；另提供**全站搜索**页签，输入关键词搜索全 GitHub，双击结果直接打开项目页面。

- **依赖极少**：GUI/网络/存储全用 Python 3.11 标准库（tkinter + urllib + json + csv）；仅系统托盘用 `pystray` + `Pillow`（成熟稳定，打包后内嵌）。
- **单文件 exe**：PyInstaller 打包后内嵌 Python 运行时与依赖，最终用户无需安装 Python 或任何库。
- **本机已实测**：核心逻辑 67 项自测通过、GUI 真实启动与交互验证通过、真实 GitHub API 抓取/全站搜索与限流冷却验证通过。

## 直接下载使用（无需 Python）

仓库已附带打包好的单文件 exe，放在 [`dist/github-trend-radar.exe`](dist/github-trend-radar.exe)。

1. 点击上面的链接（或在仓库 `dist/` 目录里）下载 `github-trend-radar.exe`
2. 放到任意目录，双击运行（**无需安装 Python 或任何依赖**）
3. 首次运行会在 exe 同目录生成 `config.json` 等文件；到「配置」页填入你的 GitHub Token 即可使用升星统计功能

> 可执行文件约 19 MB，Windows 10/11 64 位。若被杀毒软件误报，属 PyInstaller 打包程序的常见问题，可加入白名单。想自己从源码打包见第 3 节。

其他语言：[English README](README_EN.md)

---

## 1. 目录结构

```
github-trend-radar-py/
├── main.py                 # 程序入口
├── app.py                  # tkinter 界面（结果/全站搜索/配置/分类规则 四页签）
├── selftest.py             # 核心逻辑自测（无需 Token/网络/GUI）
├── core/
│   ├── __init__.py
│   ├── model.py            # Config / Repo / Rule 数据模型
│   ├── storage.py          # JSON 原子持久化
│   ├── github_client.py    # GitHub API：Search、stargazers/history、限流冷却、401/403
│   ├── classifier.py       # 11 类内置规则 + 自动分类
│   ├── fetcher.py          # 后台抓取线程 + 事件队列
│   ├── searcher.py         # 全站搜索后台线程 + 事件队列
│   ├── i18n.py             # 中英文界面文案与状态栏翻译
│   ├── formatting.py       # 分钟级时间显示
│   └── tray.py             # 系统托盘（pystray）
├── config.json             # 运行后生成
├── repos.json              # 运行后生成
└── rules.json              # 运行后生成
```

## 2. 运行

```bash
# 首次安装依赖（只需一次）
pip install pystray pillow

# 开发运行（需 Python 3.11，自带 tkinter）
python main.py

# 自测（无需 Token、无需网络）
python selftest.py
```

## 3. 打包成独立 exe

```bash
pip install pyinstaller pystray pillow

pyinstaller --noconfirm --onefile --windowed ^
  --name github-trend-radar ^
  --hidden-import tkinter ^
  --collect-all pystray ^
  --collect-all PIL ^
  main.py
```

产物：`dist/github-trend-radar.exe`，单文件、无需 Python 运行时。
把 exe 单独拷到任意目录即可运行；`config.json` / `repos.json` / `rules.json` 会在 exe 同目录生成。

> 调试时去掉 `--windowed` 可看控制台错误输出。

## 4. 配置 Token（必需）

统计「新增 star」用的是 GitHub 的 `stargazers/history` 接口，需要认证，所以**必须配 Token**才能用核心的"升星最快"功能。

1. 打开 <https://github.com/settings/tokens>
2. 生成 Personal Access Token——**两种类型都可用**（均已实测）：
   - **Fine-grained（github_pat_ 开头）**：选 `Public Repositories (read-only)` 即可；
   - **Tokens classic（ghp_ 开头）**：读取公开仓库无需勾选任何 scope。
3. 在程序「配置」页粘贴 Token，点「保存配置」。Token 只写入本地 `config.json`，不上传任何服务器。

> **重要（2026 年 API 变更）**：旧的 `GET /repos/{o}/{r}/stargazers`（带 `star+json` 读 `starred_at`）自 2026 年 7 月起已限制为仓库管理员/协作者访问，普通 Token 会遇到 `401` 或 `403 Resource not accessible by personal access token`——这正是早期版本"每次抓取显示 60 个失败"的原因。本版本已改用官方替代端点 `/stargazers/history`（2026-09 发布），返回按周分组的每日新增 star，普通 Token 即可读取，无需仓库管理员权限。

`config.json` 示例：

```json
{
  "token": "在这里填你的 GitHub Token",
  "ui_language": "zh",
  "window_days": 7,
  "fetch_limit": 100,
  "star_scan_limit": 60,
  "star_scan_pages": 4,
  "refresh_seconds": 300,
  "auto_refresh": false,
  "search_sort": "stars",
  "burst_threshold": 50,
  "search_query": "stars:>1000 archived:false"
}
```

| 参数 | 说明 |
| --- | --- |
| `ui_language` | 界面语言：`zh`（中文）/ `en`（英文），在配置页切换 |
| `window_days` | 新增 star 统计窗口：7 或 30 天 |
| `fetch_limit` | 搜索结果抓取总数 |
| `star_scan_limit` | 前 N 个仓库统计新增 star（控制 API 消耗） |
| `star_scan_pages` | 每仓库最多翻几页（每页 30 周），7/30 天窗通常 1 页足够；超上限数字带 `+` |
| `refresh_seconds` | 轮询间隔（秒） |
| `search_sort` | `stars` / `forks` / `updated` |
| `burst_threshold` | 新增 star ≥ 该值红色加粗高亮 |
| `search_query` | GitHub search 的 `q` 语法 |

**API 配额**

| 场景 | 无 Token | 有 Token |
| --- | --- | --- |
| Search API | 10 次/分钟 | 30 次/分钟 |
| Core API（stargazers/history/README） | 不可用（401） | 5000 次/小时 |

程序捕获 403 限流后读取 `X-RateLimit-Reset`，状态栏提示冷却秒数并自动等待重试；捕获 401/403 权限错误（认证/权限类，非限流）时**立即中止整批抓取并给出明确提示**，不再对每个仓库重复刷"失败"。**本次实测已验证：无 Token 触发 403 后自动冷却 8 秒并成功恢复抓取。**

## 5. 功能

- **数据源**：GitHub 官方 `GET /search/repositories`，按 star/fork/更新时间排序。
- **全站搜索**：「全站搜索」页签输入关键词即可搜索整个 GitHub；**输入单个关键词时同时匹配仓库名/描述和作者（组织）名**（GitHub 默认不搜 owner，因此额外查一次 `user:<关键词>` 后合并去重并按所选字段重新排序）；支持 GitHub 搜索语法（如 `language:python stars:>1000`，此时按高级语法单查询）；可指定排序与结果数量（1~1000），后台线程执行不卡界面；**选中结果行即在下方显示详情**（简介、链接、star/fork、开发语言、License、作者、创建/更新时间，中英文同步）；**双击结果行直接用系统默认浏览器打开项目页**，也支持右键打开/复制链接，结果不写入本地数据文件。
- **升星最快（重点）**：`GET /repos/{o}/{r}/stargazers/history`，返回按周分组的每日新增 star（`week` 为周日时间戳，`days[0..6]` 为周日至周六的日增数），按窗口起点精确累加，遇到早于窗口的日期即停止翻页；默认列表按新增 star 倒序。超过翻页上限的数字带 `+`，CSV 中 `数据是否估算=true`。
- **字段**：名称、作者、链接、简介、总 star、fork、新增 star、**开发语言**（仓库编程语言）、license、创建/更新时间；更新时间按**分钟级**（`YYYY-MM-DD HH:MM`）显示。
- **自动分类**：内置 11 类，按名称/topic/简介/README 加权打分（4/3/2/1）；支持手动改类、自定义关键词规则、本地 `rules.json`。
- **界面语言**：配置页可切换「中文 / English」，页签、表头、按钮、状态栏、托盘菜单、内置分类名同步切换，设置写入 `config.json` 的 `ui_language`。分类数据仍以中文规范值存储，英文界面只在显示层转换。
- **界面**：配置页、可点表头排序（总 star/新增 star/fork/更新时间）、分类/开发语言/关键词筛选、右键菜单（打开浏览器/复制链接/关注/忽略/改分类）、暴涨红色加粗高亮、CSV 导出（UTF-8 BOM）、实时轮询启停。
- **分类联动**：在「分类」下拉框选中分类后立即刷新列表，无需再点「筛选」；右键「修改分类」选完指定分类后也会自动切到该分类。开发语言下拉框同样即时生效。
- **持久化**：`config.json` / `repos.json` / `rules.json` 存 exe 同目录，重启不丢历史与标记。
- **系统托盘**：点窗口关闭按钮（X）不退出，而是最小化到右下角托盘图标：
  - **左键双击**托盘图标 → 恢复主窗口
  - **右键**托盘图标 → 菜单：显示主窗口 / 开始抓取 / 退出
  - 托盘会随状态变化显示提示文字（如"抓取中…"）
  - 隐藏到托盘后抓取与轮询继续运行
  - 想完全退出：用托盘右键菜单的"退出"，或「文件 → 退出（完全关闭）」

> GitHub 官方没有"近 7 天新增 star"现成字段，需用 `/stargazers/history` 按周累加。为控制 API 消耗，只统计前 `star_scan_limit` 个仓库，每仓库最多读 `star_scan_pages` 页（每页 30 周，7/30 天窗通常 1 页足够）。

## 6. 验证记录（2026-12-04 ~ 12-05 本机实测）

| 项目 | 结果 |
| --- | --- |
| `selftest.py` 核心逻辑 | 67 通过 / 0 失败 |
| GUI 真实启动（1280×780，4 页签，9 列结果表 + 8 列搜索表） | 通过 |
| 全站搜索：事件填充 / 双击打开 / 中英切换保留结果 / 空词拦截 | 通过 |
| 全站搜索选中行显示详情（简介/作者/star/fork/时间，中英切换保留） | 通过 |
| 真实全站搜索（`language:python stars:>100000`）返回 3 条正确结果 | 通过 |
| 作者名搜索（搜 `sindresorhus` 返回 5 条均为其名下仓库） | 通过 |
| 双查询合并去重 / 按 stars 或更新时间重排 / 高级语法单查询 | 通过 |
| 中英文界面切换（页签/表头/按钮/状态栏/托盘/配置页） | 通过 |
| 「语言」改名为「开发语言」、更新时间分钟级显示 | 通过 |
| 右键改分类后自动切到该分类 | 通过 |
| 分类/开发语言下拉选中即刷新（无需点筛选） | 通过 |
| 英文界面分类名显示英文、过滤仍按中文规范值 | 通过 |
| 页签切换 / 表头排序 / 筛选 / 高亮 / CSV / 右键关注 | 通过 |
| 真实 Search API 抓取（字段完整） | 通过 |
| 403 限流自动冷却（等待 8 秒后恢复） | 通过 |
| stargazers 无 Token 返回 401 并给出提示 | 通过 |
| Link 头末页解析（真实响应 301895） | 通过 |
| **stargazers/history 新端点用真实 Token 返回 200**（旧接口 403 的根因） | 通过 |
| **完整抓取 5 仓库：0 失败，新增 star 正常出数**（如 build-your-own-x 近7天 +1734，与手工核算一致） | 通过 |
| history 周数据累加（跨周边界 / 窗口裁剪 / 异常数据） | 通过 |
| PyInstaller 打包单 exe（12MB）并独立启动 | 通过 |
| exe 窗口真实渲染（1296×839） | 通过 |
| 关闭按钮 → 隐藏到托盘（窗口 withdrawn、图标显示、进程存活） | 通过 |
| 托盘双击恢复 / 右键菜单 / 反复隐藏恢复 3 轮不崩溃 | 通过 |
| 托盘图标点击后“打开即自动关闭”问题修复（改用 pystray，见下） | 通过 |
| 双击列表项“在浏览器打开”无 cmd 窗口闪现（改用 os.startfile） | 通过 |
| exe 为 GUI 子系统（PE subsystem=2），双击不分配控制台 | 通过 |

> **无 cmd 黑窗说明**：早期版本“在浏览器打开”用 `cmd /c start <url>`，双击列表项时会短暂闪出 cmd 控制台窗口。现改为 `os.startfile()`（Windows 原生 ShellExecute），直接交给系统默认浏览器，全程不创建控制台；exe 打包参数含 `--windowed`，PE 子系统为 GUI(2)，双击 exe 本身也不会弹出黑窗。

> **托盘实现说明**：曾用纯 ctypes 调 `Shell_NotifyIcon` 实现托盘，但 Win32 从消息泵回调 ctypes 函数时 Python 线程状态未绑定，双击托盘会触发 `Fatal Python error: PyEval_RestoreThread ... GIL is released` 导致进程崩溃（已实测复现并定位）。现改用 `pystray`，它在独立线程正确管理 GIL 与消息循环，双击恢复/右键菜单稳定可靠；代价是新增 `pystray` + `Pillow` 两个依赖，均已打进 exe，最终用户无需额外安装。

> **"60 个失败"问题说明（2026-12-04 修复）**：早期版本统计新增 star 用旧接口 `GET /stargazers` + `star+json`，该接口自 2026 年 7 月起被 GitHub 限制为仅仓库管理员/协作者可用，普通 Token 访问返回 `403 Resource not accessible by personal access token`（配额充足也会拒绝）。原代码只对 401 中断、其余错误继续，于是 60 个仓库全部 403 → 显示"60 个失败"。现改用官方替代端点 `/stargazers/history`（返回按周分组的每日新增 star，普通 Token 可读），并把 401/403 权限错误改为立即中止整批。实测：真实 Token 下 `stargazers/history` 返回 200，完整抓取 5 个仓库 0 失败、新增 star 数值正确。

## 7. 授权

本项目采用 **Apache License 2.0** 授权，详见 [LICENSE](LICENSE)。

Copyright 2026 weiweinews

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this project except in compliance with the License. You may obtain a copy of the License at <http://www.apache.org/licenses/LICENSE-2.0>. Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the [LICENSE](LICENSE) for the specific language governing permissions and limitations.

第三方依赖：`pystray`（MIT）、`Pillow`（HPND），各自遵循其原始许可证。
