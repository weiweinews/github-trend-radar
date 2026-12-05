# GitHub Trend Radar (Python Edition)

An offline Windows desktop tool that fetches trending GitHub repositories, ranks them by **new stars in the last 7/30 days**, auto-classifies them, and persists data locally. It also includes a **Global Search** tab: enter a keyword to search all of GitHub, and double-click a result to open the project page directly.

- **Minimal dependencies**: GUI, network, and storage use only the Python 3.11 standard library (tkinter + urllib + json + csv); only the system tray uses `pystray` + `Pillow` (mature and stable, embedded in the packaged exe).
- **Single-file exe**: packaged with PyInstaller, embedding the Python runtime and all dependencies — end users need to install neither Python nor any library.
- **Tested on this machine**: 67 core self-tests pass, real GUI startup and interaction verified, real GitHub API fetching/global search and rate-limit cooldown verified.

## Download and run (no Python required)

A ready-to-use single-file exe is included in the repo at [`dist/github-trend-radar.exe`](dist/github-trend-radar.exe).

1. Download `github-trend-radar.exe` from the link above (or from the repo's `dist/` folder).
2. Put it in any folder and double-click to run (**no Python or dependencies needed**).
3. On first run it creates `config.json` and other files next to the exe; open the **Settings** tab and paste your GitHub Token to enable new-star statistics.

> The executable is about 19 MB, for Windows 10/11 64-bit. If your antivirus flags it, that is common for PyInstaller-packaged programs — add it to the whitelist. To build from source, see section 3.

Other language: [中文 README](README.md)

---

## 1. Directory structure

```
github-trend-radar-py/
├── main.py                 # Program entry point
├── app.py                  # tkinter UI (Results / Global Search / Settings / Classification Rules tabs)
├── selftest.py             # Core self-tests (no Token / network / GUI needed)
├── core/
│   ├── __init__.py
│   ├── model.py            # Config / Repo / Rule data models
│   ├── storage.py          # Atomic JSON persistence
│   ├── github_client.py    # GitHub API: Search, stargazers/history, rate-limit cooldown, 401/403
│   ├── classifier.py       # 11 built-in rules + auto classification
│   ├── fetcher.py          # Background fetch thread + event queue
│   ├── searcher.py         # Global search background thread + event queue
│   ├── i18n.py             # Chinese/English UI text and status bar translation
│   ├── formatting.py       # Minute-level time display
│   └── tray.py             # System tray (pystray)
├── config.json             # Generated at runtime
├── repos.json              # Generated at runtime
└── rules.json              # Generated at runtime
```

## 2. Run from source

```bash
# First-time dependency install (once only)
pip install pystray pillow

# Development run (requires Python 3.11, includes tkinter)
python main.py

# Self-test (no Token, no network)
python selftest.py
```

## 3. Build a standalone exe

```bash
pip install pyinstaller pystray pillow

pyinstaller --noconfirm --onefile --windowed ^
  --name github-trend-radar ^
  --hidden-import tkinter ^
  --collect-all pystray ^
  --collect-all PIL ^
  main.py
```

Output: `dist/github-trend-radar.exe` — a single file with no Python runtime dependency.
Copy the exe to any folder to run it; `config.json` / `repos.json` / `rules.json` are created next to the exe.

> Remove `--windowed` while debugging to see console error output.

## 4. Configure Token (required)

Counting "new stars" uses GitHub's `stargazers/history` endpoint, which requires authentication, so a **Token is required** for the core "fastest rising" feature.

1. Open <https://github.com/settings/tokens>
2. Generate a Personal Access Token — **both types work** (both tested):
   - **Fine-grained** (starts with `github_pat_`): select `Public Repositories (read-only)`;
   - **Tokens classic** (starts with `ghp_`): no scope needed to read public repositories.
3. Paste the Token in the app's **Settings** tab and click **Save Config**. The Token is only written to the local `config.json` and is never uploaded to any server.

> **Important (2026 API change)**: The old `GET /repos/{o}/{r}/stargazers` with `star+json` (reading `starred_at`) has been restricted since July 2026 to repository admins/collaborators. Regular Tokens get `401` or `403 Resource not accessible by personal access token` — this was the cause of the early version's "60 failures on every fetch". This version uses the official replacement endpoint `/stargazers/history` (released 2026-09), which returns daily new-star counts grouped by week and is readable with a regular Token — no admin permission needed.

Example `config.json`:

```json
{
  "token": "paste your GitHub Token here",
  "ui_language": "en",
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

| Parameter | Description |
| --- | --- |
| `ui_language` | UI language: `zh` (Chinese) / `en` (English), switched in Settings |
| `window_days` | New-star window: 7 or 30 days |
| `fetch_limit` | Total number of search results to fetch |
| `star_scan_limit` | Count new stars for the first N repositories (controls API usage) |
| `star_scan_pages` | Max pages per repository (30 weeks each); 1 page is usually enough for 7/30 days; numbers over the limit get a `+` |
| `refresh_seconds` | Polling interval (seconds) |
| `search_sort` | `stars` / `forks` / `updated` |
| `burst_threshold` | Highlight in bold red when new stars ≥ this value |
| `search_query` | GitHub search `q` syntax |

**API quotas**

| Scenario | No Token | With Token |
| --- | --- | --- |
| Search API | 10/min | 30/min |
| Core API (stargazers/history / README) | unavailable (401) | 5000/hour |

On a rate-limit 403 the app reads `X-RateLimit-Reset`, shows the cooldown in the status bar, and waits to retry automatically. On auth/permission errors (401/non-rate-limit 403) it **aborts the whole batch immediately with a clear message**, instead of repeating "failed" for every repository.

## 5. Features

- **Data source**: GitHub's official `GET /search/repositories`, sortable by stars/forks/update time.
- **Global Search**: type a keyword in the **Global Search** tab to search all of GitHub. **A single keyword matches both repository name/description and the owner (organization) name** (GitHub does not search owners by default, so an extra `user:<keyword>` query is merged and de-duplicated, then re-sorted by the chosen field). GitHub search syntax is supported (e.g. `language:python stars:>1000`, handled as a single advanced query). Choose sort order and result count (1–1000); runs in a background thread so the UI stays responsive. **Selecting a result row shows its details below** (description, link, stars/forks, programming language, license, owner, created/updated time, synced with UI language). **Double-click a row to open the project page in the default browser**; right-click to open or copy the link. Search results are not written to local data files.
- **Fastest rising (key feature)**: `GET /repos/{o}/{r}/stargazers/history` returns daily new-star counts grouped by week (`week` is a Sunday timestamp, `days[0..6]` are daily counts Sunday–Saturday). Counts are accumulated precisely from the window start, stopping when dates precede the window. The list sorts by new stars descending by default. Numbers over the page limit get a `+`, and CSV marks `data estimated = true`.
- **Fields**: name, owner, link, description, total stars, forks, new stars, **programming language**, license, created/updated time. Times are shown at **minute precision** (`YYYY-MM-DD HH:MM`).
- **Auto classification**: 11 built-in categories, weighted scoring over name/topics/description/README (4/3/2/1). Supports manual category changes, custom keyword rules, and local `rules.json`.
- **UI language**: switch between **Chinese / English** in Settings. Tabs, headers, buttons, status bar, tray menu, and built-in category names switch together; the setting is saved as `ui_language` in `config.json`. Category data is still stored with canonical Chinese values — English only transforms at the display layer.
- **Interface**: Settings tab, sortable column headers (total stars/new stars/forks/updated time), filters for category/programming language/keyword, right-click menu (open in browser/copy link/watch/ignore/change category), bold red highlight for surging repos, CSV export (UTF-8 BOM), and start/stop live polling.
- **Category linkage**: selecting a category in the **Category** dropdown refreshes the list immediately — no need to click **Filter**. Right-click **Change Category** also auto-switches to the chosen category. The programming language dropdown works the same way.
- **Persistence**: `config.json` / `repos.json` / `rules.json` are stored next to the exe, so history and marks survive restarts.
- **System tray**: clicking the window's close button (X) does not exit — it minimizes to a tray icon in the bottom-right corner:
  - **Left double-click** the tray icon → restore the main window
  - **Right-click** the tray icon → menu: Show Main Window / Start Fetch / Quit
  - The tray tooltip reflects status (e.g. "fetching…")
  - Fetching and polling continue while hidden in the tray
  - To exit fully: use **Quit** in the tray menu, or **File → Quit (fully close)**

> GitHub has no ready-made "new stars in the last 7 days" field, so `/stargazers/history` must be accumulated by week. To control API usage, only the first `star_scan_limit` repositories are counted, with at most `star_scan_pages` pages each (30 weeks per page; 1 page is usually enough for a 7/30-day window).

## 6. Verification record (tested locally 2026-12-04 ~ 12-05)

| Item | Result |
| --- | --- |
| `selftest.py` core logic | 67 passed / 0 failed |
| Real GUI startup (1280×780, 4 tabs, 9-column results table + 8-column search table) | passed |
| Global Search: event fill / double-click open / results preserved across language switch / empty keyword guard | passed |
| Global Search selected-row details (description/owner/stars/forks/time, preserved across language switch) | passed |
| Real global search (`language:python stars:>100000`) returned 3 correct results | passed |
| Owner-name search (`sindresorhus` returned 5 repos, all owned by him) | passed |
| Dual-query merge/de-dup / re-sort by stars or update time / single advanced query | passed |
| Chinese/English UI switching (tabs/headers/buttons/status bar/tray/Settings) | passed |
| "Language" renamed to "Programming Language", minute-level time display | passed |
| Auto-switch to category after right-click change | passed |
| Category/programming language dropdown refreshes immediately (no Filter click) | passed |
| English UI shows English category names while filtering uses canonical Chinese values | passed |
| Tab switching / header sorting / filtering / highlight / CSV / right-click watch | passed |
| Real Search API fetch (complete fields) | passed |
| Rate-limit 403 auto-cooldown (recovered after 8 seconds) | passed |
| stargazers without Token returns 401 with a message | passed |
| Link header last-page parsing (real response 301895) | passed |
| **stargazers/history new endpoint returns 200 with a real Token** (root cause of old 403) | passed |
| **Full fetch of 5 repos: 0 failures, new-star counts correct** (e.g. build-your-own-x +1734 in 7 days, matching manual count) | passed |
| history week accumulation (cross-week boundary / window clipping / malformed data) | passed |
| PyInstaller single-exe build (19 MB) and standalone startup | passed |
| exe window real rendering | passed |
| Close button → minimize to tray (window withdrawn, icon shown, process alive) | passed |
| Tray double-click restore / right-click menu / 3 rounds of hide-restore without crash | passed |
| Tray icon "opens then auto-closes" issue fixed (switched to pystray) | passed |
| Double-click list item "open in browser" shows no cmd window (switched to os.startfile) | passed |
| exe is GUI subsystem (PE subsystem=2), no console allocated on double-click | passed |

> **No cmd black window note**: early versions used `cmd /c start <url>` for "open in browser", which briefly flashed a console window on double-click. It now uses `os.startfile()` (native Windows ShellExecute), handing off to the default browser without creating a console; the exe is built with `--windowed` and its PE subsystem is GUI(2), so double-clicking the exe itself shows no black window.

> **Tray implementation note**: an earlier pure-ctypes `Shell_NotifyIcon` implementation crashed on tray double-click — when Win32 called back into the ctypes function from the message pump, the Python thread state was not bound, triggering `Fatal Python error: PyEval_RestoreThread ... GIL is released` (reproduced and diagnosed). It now uses `pystray`, which correctly manages the GIL and message loop in a separate thread, making double-click restore/right-click menu stable. The cost is two extra dependencies (`pystray` + `Pillow`), both embedded in the exe — end users need to install nothing.

> **"60 failures" note (fixed 2026-12-04)**: early versions counted new stars with the old `GET /stargazers` + `star+json` endpoint, restricted since July 2026 to admins/collaborators. Regular Tokens got `403 Resource not accessible by personal access token` even with quota available. The old code aborted only on 401 and continued on other errors, so all 60 repos returned 403 → "60 failures". It now uses the official `/stargazers/history` and aborts the whole batch on 401/403 permission errors. Verified: with a real Token, `stargazers/history` returns 200 and a full 5-repo fetch has 0 failures with correct new-star counts.

## 7. License

This project is licensed under the **Apache License 2.0** — see [LICENSE](LICENSE).

Copyright 2026 weiweinews

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this project except in compliance with the License. You may obtain a copy of the License at <http://www.apache.org/licenses/LICENSE-2.0>. Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the [LICENSE](LICENSE) for the specific language governing permissions and limitations.

Third-party dependencies: `pystray` (MIT) and `Pillow` (HPND), each under its own original license.
