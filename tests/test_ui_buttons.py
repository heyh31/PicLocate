from __future__ import annotations

import os
import unittest

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("当前 Python 缺少 Tk 支持") from exc

from geolocate.ui import SingleClickButton, enable_macos_click_through


class SingleClickButtonTests(unittest.TestCase):
    def setUp(self) -> None:
        if os.environ.get("LOCATE_RUN_GUI_TESTS") != "1":
            self.skipTest("设置 LOCATE_RUN_GUI_TESTS=1 后运行 GUI 交互测试")
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("运行环境无法创建 Tk 窗口")
        self.root.geometry("240x100")
        self.root.update_idletasks()

    def tearDown(self) -> None:
        root = getattr(self, "root", None)
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_press_and_release_invokes_exactly_once(self) -> None:
        calls: list[str] = []
        button = SingleClickButton(
            self.root,
            text="测试",
            command=lambda: calls.append("called"),
        )
        button.pack()
        self.root.update()

        button.event_generate("<ButtonPress-1>", x=5, y=5)
        self.root.update()
        button.event_generate("<ButtonRelease-1>", x=5, y=5)
        self.root.update()
        self.root.after(220, self.root.quit)
        self.root.mainloop()

        self.assertEqual(calls, ["called"])

    def test_lost_release_uses_fallback_once(self) -> None:
        calls: list[str] = []
        button = SingleClickButton(
            self.root,
            text="测试",
            command=lambda: calls.append("called"),
        )
        button.pack()
        self.root.update()

        button.event_generate("<ButtonPress-1>", x=5, y=5)
        self.root.after(220, self.root.quit)
        self.root.mainloop()

        self.assertEqual(calls, ["called"])

    def test_macos_content_view_accepts_first_mouse(self) -> None:
        if self.root.tk.call("tk", "windowingsystem") != "aqua":
            self.skipTest("仅适用于 macOS Aqua")
        try:
            from AppKit import NSApplication
        except ImportError:
            self.skipTest("未安装可选的 PyObjC")
        self.assertTrue(enable_macos_click_through(self.root))

        content_views = [
            window.contentView()
            for window in NSApplication.sharedApplication().windows()
            if window.className() == "TKWindow"
        ]
        self.assertTrue(content_views)
        self.assertTrue(
            all(bool(view.acceptsFirstMouse_(None)) for view in content_views)
        )


if __name__ == "__main__":
    unittest.main()
