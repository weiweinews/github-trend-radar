"""Windows 系统托盘图标（基于 pystray，稳定处理 GIL 与消息循环）。

点关闭按钮时把窗口隐藏到托盘：
- 左键双击托盘图标 / 菜单“显示主窗口” → 恢复窗口
- 右键托盘图标 → 菜单：显示主窗口 / 开始抓取 / 退出

为什么不用 ctypes 自己调 Shell_NotifyIcon：
Windows 从消息泵回调 ctypes WNDPROC 时，Python 线程状态未绑定，会触发
"Fatal Python error: PyEval_RestoreThread ... GIL is released" 进程崩溃（已实测复现）。
pystray 内部在独立线程正确管理 GIL 与消息循环，稳定可靠。

依赖：pystray + Pillow（打包时一起打进 exe，最终用户无需额外运行时）。
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

import pystray
from PIL import Image, ImageDraw

# 菜单动作常量，供上层 callback 判断
ACTION_SHOW = "show"
ACTION_FETCH = "fetch"
ACTION_QUIT = "quit"


def _make_image() -> Image.Image:
    """生成一个简单的雷达图标（不依赖外部图标文件）。"""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 外圈
    d.ellipse([6, 6, 58, 58], outline=(43, 108, 176, 255), width=5)
    d.ellipse([18, 18, 46, 46], outline=(43, 108, 176, 180), width=3)
    # 中心点 + 扫描线
    d.ellipse([28, 28, 36, 36], fill=(229, 62, 62, 255))
    d.line([32, 32, 52, 16], fill=(229, 62, 62, 255), width=4)
    return img


class TrayIcon:
    """系统托盘图标。callback(action, x, y)，action ∈ show / fetch / quit。"""

    def __init__(
        self,
        callback: Callable[[str, int, int], None],
        tip: str = "GitHub 趋势雷达",
        labels: Optional[dict] = None,
    ):
        self._callback = callback
        self._tip = tip
        self._labels = dict(labels or {})
        self._icon: Optional[pystray.Icon] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _on_show(self, _icon: pystray.Icon, _item) -> None:
        self._callback(ACTION_SHOW, 0, 0)

    def _on_fetch(self, _icon: pystray.Icon, _item) -> None:
        self._callback(ACTION_FETCH, 0, 0)

    def _on_quit(self, _icon: pystray.Icon, _item) -> None:
        self._callback(ACTION_QUIT, 0, 0)

    def set_labels(self, labels: dict) -> None:
        """切换界面语言时更新托盘菜单；图标存在则同步刷新。"""
        self._labels = dict(labels)
        with self._lock:
            icon = self._icon
        if icon is not None:
            try:
                icon.menu = self._build_menu()
            except Exception:  # noqa: BLE001 - 平台不支持动态菜单时忽略
                pass

    def _build_menu(self) -> pystray.Menu:
        labels = self._labels
        return pystray.Menu(
            pystray.MenuItem(labels.get("show", "显示主窗口"), self._on_show, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(labels.get("fetch", "开始抓取"), self._on_fetch),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(labels.get("quit", "退出（完全关闭）"), self._on_quit),
        )

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception:  # noqa: BLE001 - 托盘线程异常不影响主程序
            pass

    def show(self) -> None:
        """显示托盘图标（窗口隐藏到托盘时调用）。"""
        with self._lock:
            if self._icon is not None:
                self._icon.title = self._tip
                return
            icon = pystray.Icon("github-trend-radar", _make_image(), self._tip, self._build_menu())
            self._icon = icon
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def hide(self) -> None:
        """隐藏托盘图标（窗口恢复时调用）。"""
        with self._lock:
            icon = self._icon
        if icon is not None:
            icon.stop()
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=2)
        with self._lock:
            self._icon = None
            self._thread = None

    def update_tip(self, tip: str) -> None:
        self._tip = tip
        with self._lock:
            icon = self._icon
        if icon is not None:
            try:
                icon.title = tip
            except Exception:  # noqa: BLE001
                pass

    def pump(self) -> None:
        """兼容旧接口：pystray 自行管理消息循环，无需轮询。"""
        return

    def dispose(self) -> None:
        """真正退出时调用：停止托盘图标。"""
        self.hide()
