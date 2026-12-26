"""Desktop layout. Event handlers and background work live in app.py."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..models import GeotagError, MatchSettings, PhotoResult
from .widgets import (
    COLORS,
    SingleClickButton,
    configure_theme,
    enable_macos_click_through,
)


class MainWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        enable_macos_click_through(self)
        self.title("PicLocate — 照片定位")
        self.geometry("1320x820")
        self.minsize(1080, 680)

        defaults = MatchSettings()
        self.timezone_var = tk.StringVar(value=defaults.timezone_name)
        self.offset_var = tk.StringVar(value=f"{defaults.camera_offset_seconds:g}")
        self.interpolation_var = tk.StringVar(
            value=f"{defaults.max_interpolation_gap_seconds / 60:g}"
        )
        self.nearest_var = tk.StringVar(
            value=f"{defaults.max_nearest_delta_seconds / 60:g}"
        )
        self.photos_var = tk.StringVar(value="尚未选择图片")
        self.gpx_var = tk.StringVar(value="尚未选择轨迹（GPX、CSV）")
        self.backup_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="正在检查运行环境…")
        self.detail_var = tk.StringVar(value="选择分析结果可查看匹配细节。")

        configure_theme(self)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, style="App.TFrame", padding=(18, 14, 18, 12))
        outer.grid(row=0, column=0, sticky=tk.NSEW)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)

        self._build_header(outer)
        content = ttk.Frame(outer, style="App.TFrame")
        content.grid(row=1, column=0, sticky=tk.NSEW)
        content.rowconfigure(0, weight=1)
        content.columnconfigure(1, weight=1)
        self._build_sidebar(content)
        self._build_results(content)
        self._build_footer(outer)

    def _build_header(self, outer: ttk.Frame) -> None:
        header = ttk.Frame(outer, style="App.TFrame")
        header.grid(row=0, column=0, sticky=tk.EW, pady=(0, 16))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="PicLocate", style="Title.TLabel").grid(
            row=0, column=0, sticky=tk.W
        )
        ttk.Label(
            header,
            text="让每一张照片回到它被拍摄的地方",
            style="Muted.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))
        self.backup_check = ttk.Checkbutton(
            header,
            text="修改前备份原图（仅首次）",
            variable=self.backup_var,
        )
        self.backup_check.grid(row=0, column=1, rowspan=2, padx=(0, 16))
        self.clear_button = SingleClickButton(header, text="清除单张照片位置…")
        self.clear_button.grid(row=0, column=2, rowspan=2, sticky=tk.E)

    def _build_sidebar(self, content: ttk.Frame) -> None:
        sidebar = ttk.Frame(
            content,
            style="Card.TFrame",
            padding=(16, 14),
            width=330,
        )
        sidebar.grid(row=0, column=0, sticky=tk.NS, padx=(0, 14))
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)

        ttk.Label(sidebar, text="01   照片与轨迹", style="Section.TLabel").grid(
            row=0, column=0, sticky=tk.W
        )
        ttk.Label(
            sidebar, textvariable=self.photos_var, style="CardMuted.TLabel", width=1
        ).grid(row=1, column=0, sticky=tk.EW, pady=(12, 6))
        self.photos_button = SingleClickButton(sidebar, text="选择图片…")
        self.photos_button.grid(row=2, column=0, sticky=tk.EW)

        ttk.Label(
            sidebar, textvariable=self.gpx_var, style="CardMuted.TLabel", width=1
        ).grid(row=3, column=0, sticky=tk.EW, pady=(12, 6))
        gpx_buttons = ttk.Frame(sidebar, style="Card.TFrame")
        gpx_buttons.grid(row=4, column=0, sticky=tk.EW)
        gpx_buttons.columnconfigure((0, 1), weight=1)
        self.gpx_button = SingleClickButton(gpx_buttons, text="选择轨迹…")
        self.gpx_button.grid(row=0, column=0, sticky=tk.EW, padx=(0, 4))
        self.folder_button = SingleClickButton(gpx_buttons, text="选择文件夹…")
        self.folder_button.grid(row=0, column=1, sticky=tk.EW, padx=(4, 0))

        ttk.Separator(sidebar).grid(row=5, column=0, sticky=tk.EW, pady=(12, 10))
        ttk.Label(sidebar, text="02   时间与匹配", style="Section.TLabel").grid(
            row=6, column=0, sticky=tk.W
        )

        ttk.Label(sidebar, text="相机时区", style="CardMuted.TLabel").grid(
            row=7, column=0, sticky=tk.W, pady=(10, 0)
        )
        timezone_box = ttk.Combobox(
            sidebar,
            textvariable=self.timezone_var,
            values=(
                "Asia/Shanghai",
                "Asia/Tokyo",
                "Asia/Hong_Kong",
                "Europe/London",
                "Europe/Paris",
                "America/New_York",
                "UTC",
            ),
        )
        timezone_box.grid(row=8, column=0, sticky=tk.EW, pady=(4, 8))

        numeric_grid = ttk.Frame(sidebar, style="Card.TFrame")
        numeric_grid.grid(row=9, column=0, sticky=tk.EW)
        numeric_grid.columnconfigure((0, 1), weight=1)
        ttk.Label(numeric_grid, text="相机校正（秒）", style="CardMuted.TLabel").grid(
            row=0, column=0, sticky=tk.W
        )
        ttk.Label(numeric_grid, text="最近点容差（分）", style="CardMuted.TLabel").grid(
            row=0, column=1, sticky=tk.W, padx=(8, 0)
        )
        offset_entry = ttk.Entry(numeric_grid, textvariable=self.offset_var)
        offset_entry.grid(row=1, column=0, sticky=tk.EW, pady=(4, 0), padx=(0, 4))
        nearest_entry = ttk.Entry(numeric_grid, textvariable=self.nearest_var)
        nearest_entry.grid(row=1, column=1, sticky=tk.EW, pady=(4, 0), padx=(4, 0))
        ttk.Label(
            sidebar,
            text="最大插值间隔（分钟）",
            style="CardMuted.TLabel",
        ).grid(row=10, column=0, sticky=tk.W, pady=(8, 0))
        interpolation_entry = ttk.Entry(sidebar, textvariable=self.interpolation_var)
        interpolation_entry.grid(row=11, column=0, sticky=tk.EW, pady=(4, 0))
        ttk.Label(
            sidebar,
            text="相机慢填正数，快填负数。",
            style="CardMuted.TLabel",
            wraplength=292,
            justify=tk.LEFT,
        ).grid(row=12, column=0, sticky=tk.EW, pady=(6, 8))

        self.analyze_button = SingleClickButton(
            sidebar,
            text="分析照片与轨迹",
            style="Primary.TButton",
        )
        sidebar.rowconfigure(13, weight=1)
        self.analyze_button.grid(row=13, column=0, sticky=tk.S + tk.EW)

        self.inputs = (
            self.backup_check,
            self.photos_button,
            self.gpx_button,
            self.folder_button,
            timezone_box,
            offset_entry,
            nearest_entry,
            interpolation_entry,
            self.analyze_button,
        )

    def _build_results(self, content: ttk.Frame) -> None:
        main = ttk.Frame(content, style="App.TFrame")
        main.grid(row=0, column=1, sticky=tk.NSEW)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        results_header = ttk.Frame(
            main,
            style="Card.TFrame",
            padding=(18, 14),
        )
        results_header.grid(row=0, column=0, sticky=tk.EW)
        results_header.columnconfigure(0, weight=1)
        ttk.Label(
            results_header,
            text="匹配结果",
            style="Section.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            results_header,
            text="选择一行查看详情或校准位置",
            style="CardMuted.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))

        actions = ttk.Frame(results_header, style="Card.TFrame")
        actions.grid(row=0, column=1, rowspan=2, sticky=tk.E)
        self.map_button = SingleClickButton(
            actions,
            text="地图校准（联网）",
            state=tk.DISABLED,
        )
        self.map_button.pack(side=tk.LEFT)
        self.reset_map_button = SingleClickButton(
            actions,
            text="恢复自动",
            state=tk.DISABLED,
        )
        self.reset_map_button.pack(side=tk.LEFT, padx=(7, 0))
        self.write_selected_button = SingleClickButton(
            actions,
            text="写入选中",
            state=tk.DISABLED,
        )
        self.write_selected_button.pack(side=tk.LEFT, padx=(7, 0))
        self.write_all_button = SingleClickButton(
            actions,
            text="写入全部",
            state=tk.DISABLED,
            style="Success.TButton",
        )
        self.write_all_button.pack(side=tk.LEFT, padx=(7, 0))

        table_card = ttk.Frame(main, style="Card.TFrame")
        table_card.grid(row=1, column=0, sticky=tk.NSEW, pady=(1, 0))
        table_card.rowconfigure(0, weight=1)
        table_card.columnconfigure(0, weight=1)
        columns = (
            ("file", "文件", 165),
            ("capture", "拍摄时间", 150),
            ("utc", "校正后 UTC", 150),
            ("status", "匹配状态", 130),
            ("distance", "轨迹间隔", 105),
            ("latitude", "纬度", 110),
            ("longitude", "经度", 110),
            ("altitude", "海拔", 75),
        )
        self.table = ttk.Treeview(
            table_card,
            columns=[key for key, _, _ in columns],
            show="headings",
            selectmode="extended",
        )
        for key, heading, width in columns:
            self.table.heading(key, text=heading)
            self.table.column(key, width=width, minwidth=width - 10)
        self.table.grid(row=0, column=0, sticky=tk.NSEW)
        self.table.tag_configure("manual", background=COLORS["warning_soft"])
        self.table.tag_configure("unmatched", foreground=COLORS["muted"])

        vertical = ttk.Scrollbar(
            table_card, orient=tk.VERTICAL, command=self.table.yview
        )
        vertical.grid(row=0, column=1, sticky=tk.NS)
        horizontal = ttk.Scrollbar(
            table_card, orient=tk.HORIZONTAL, command=self.table.xview
        )
        horizontal.grid(row=1, column=0, sticky=tk.EW)
        self.table.configure(
            yscrollcommand=vertical.set,
            xscrollcommand=horizontal.set,
        )

        detail_card = ttk.Frame(
            main,
            style="Card.TFrame",
            padding=(16, 12),
        )
        detail_card.grid(row=2, column=0, sticky=tk.EW, pady=(12, 0))
        detail_card.columnconfigure(1, weight=1)
        ttk.Label(
            detail_card,
            text="位置详情",
            style="Eyebrow.TLabel",
        ).grid(row=0, column=0, sticky=tk.W, padx=(0, 14))
        detail = ttk.Label(
            detail_card,
            textvariable=self.detail_var,
            style="CardMuted.TLabel",
            wraplength=820,
            justify=tk.LEFT,
        )
        detail.grid(row=0, column=1, sticky=tk.EW)
        detail.bind(
            "<Configure>",
            lambda event: detail.configure(wraplength=max(1, event.width)),
        )

    def _build_footer(self, outer: ttk.Frame) -> None:
        footer = ttk.Frame(outer, style="App.TFrame")
        footer.grid(row=2, column=0, sticky=tk.EW, pady=(12, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(
            footer,
            textvariable=self.status_var,
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        self.progress = ttk.Progressbar(
            footer,
            mode="indeterminate",
            length=170,
        )
        self.progress.grid(row=0, column=1, sticky=tk.E)

    def settings(self) -> MatchSettings:
        try:
            return MatchSettings(
                timezone_name=self.timezone_var.get().strip(),
                camera_offset_seconds=float(self.offset_var.get()),
                max_interpolation_gap_seconds=float(self.interpolation_var.get()) * 60,
                max_nearest_delta_seconds=float(self.nearest_var.get()) * 60,
            )
        except ValueError as exc:
            raise GeotagError("时间校正和匹配阈值必须填写数字。") from exc

    def show_row(self, item_id: str, result: PhotoResult) -> None:
        match = result.match
        distance = "—"
        tag = "unmatched"
        if match:
            tag = "manual" if match.method == "手动" else "matched"
            if match.track_gap_seconds is None:
                distance = f"相差 {match.time_distance_seconds:.1f}s"
            else:
                distance = f"间隔 {match.track_gap_seconds:.1f}s"
        captured = result.metadata.captured_at
        values = (
            result.metadata.path.name,
            captured.strftime("%Y-%m-%d %H:%M:%S") if captured else "—",
            result.corrected_utc.strftime("%Y-%m-%d %H:%M:%S")
            if result.corrected_utc
            else "—",
            result.status,
            distance,
            f"{match.latitude:.7f}" if match else "—",
            f"{match.longitude:.7f}" if match else "—",
            f"{match.altitude:.1f}m" if match and match.altitude is not None else "—",
        )
        if self.table.exists(item_id):
            self.table.item(item_id, values=values, tags=(tag,))
        else:
            self.table.insert("", tk.END, iid=item_id, values=values, tags=(tag,))

    def show_detail(self, result: PhotoResult | None) -> None:
        if result is None:
            self.detail_var.set("选择分析结果可查看匹配细节。")
            return
        photo = result.metadata
        existing = "分析时无 GPS"
        if photo.gps_latitude is not None and photo.gps_longitude is not None:
            existing = f"分析时 GPS：{photo.gps_latitude:.7f}, {photo.gps_longitude:.7f}"
        match = result.match
        detail = (
            f"{match.detail} · 结果：{match.latitude:.7f}, {match.longitude:.7f}"
            if match
            else result.status
        )
        self.detail_var.set(
            f"{photo.path.name} · 时间来源：{photo.time_tag or '无'} · {existing} · {detail}"
        )

    def activate_window(self) -> None:
        """Bring the app back after native dialogs or the browser took focus."""

        try:
            if self.tk.call("tk", "windowingsystem") == "aqua":
                try:
                    from AppKit import NSApplication

                    NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
                except (ImportError, AttributeError):
                    pass
            self.deiconify()
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass
