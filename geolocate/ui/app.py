"""Coordinate file selection, background processing and map edits on the Tk thread."""

from __future__ import annotations

import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, TypeVar

from ..exif import ExifTool
from ..map_editor import MapEditorSession
from ..matching import TrackIndex
from ..models import (
    IMAGE_EXTENSIONS,
    TRACK_EXTENSIONS,
    FileVersion,
    GeotagError,
    PhotoResult,
)
from ..workflow import WriteReport, analyze_files, write_photos
from .view import MainWindow

T = TypeVar("T")
PHOTO_TYPES = (
    ("常见图片", " ".join(f"*{ext}" for ext in sorted(IMAGE_EXTENSIONS))),
    ("所有文件", "*"),
)


def _check_backend() -> tuple[ExifTool, str]:
    tool = ExifTool()
    return tool, tool.version()


def _backup_notice(create_backup: bool) -> str:
    notice = "首次修改前会备份原图。" if create_backup else "已关闭备份，本次不会创建备份。没有备份就无法恢复原图。"
    return notice + "已有的 .locate-backup 不会被改动，可能仍含有位置信息。"


class GeotagApp(MainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.photo_paths: tuple[Path, ...] = ()
        self.gpx_paths: tuple[Path, ...] = ()
        self.exiftool: ExifTool | None = None
        self.track_index: TrackIndex | None = None
        self.results: dict[str, PhotoResult] = {}
        # Keep original matches for reset, removing each one after a successful write.
        self._pending: dict[str, PhotoResult] = {}
        self.map_session: MapEditorSession | None = None
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="piclocate"
        )
        self._working = False

        self.photos_button.configure(command=self._choose_photos)
        self.clear_button.configure(command=self._clear_location)
        self.gpx_button.configure(command=self._choose_gpx)
        self.folder_button.configure(command=self._choose_gpx_folder)
        self.analyze_button.configure(command=self._start_analysis)
        self.map_button.configure(command=self._open_map_editor)
        self.reset_map_button.configure(command=self._reset_selected_location)
        self.write_selected_button.configure(
            command=partial(self._start_write, selected_only=True)
        )
        self.write_all_button.configure(
            command=partial(self._start_write, selected_only=False)
        )
        self.table.bind("<<TreeviewSelect>>", self._selection_changed)
        for variable in (
            self.timezone_var,
            self.offset_var,
            self.interpolation_var,
            self.nearest_var,
        ):
            variable.trace_add("write", self._invalidate_results)
        self.protocol("WM_DELETE_WINDOW", self._request_close)

        self._submit("正在检查运行环境…", _check_backend, self._backend_ready)
        self.after(180, self.activate_window)

    def _submit(
        self, status: str, job: Callable[[], T], complete: Callable[[T], None]
    ) -> None:
        """Only the Tk thread accesses widgets, including after an exception."""
        self.status_var.set(status)
        self._set_working(True)
        future = self._executor.submit(job)

        def poll() -> None:
            if not future.done():
                self.after(60, poll)
                return
            self._set_working(False)
            try:
                result = future.result()
            except Exception as exc:
                if not isinstance(exc, GeotagError):
                    traceback.print_exc()
                self.status_var.set("操作失败，请检查设置后重试。")
                messagebox.showerror("操作失败", str(exc))
                return
            complete(result)

        self.after(60, poll)

    def _backend_ready(self, backend: tuple[ExifTool, str]) -> None:
        self.exiftool, version = backend
        self.status_var.set(f"就绪 · ExifTool {version}")

    def _set_working(self, working: bool) -> None:
        self._working = working
        for widget in self.inputs:
            widget.configure(state=tk.DISABLED if working else tk.NORMAL)
        if working:
            self.progress.start(12)
        else:
            self.progress.stop()
        self._selection_changed()

    def _selection_changed(self, _event: object = None) -> None:
        keys = self.table.selection()
        selected = [self.results[key] for key in keys if key in self.results]
        self.show_detail(selected[0] if selected else None)
        editing = self.map_session is not None
        self.map_button.configure(text="结束校准" if editing else "地图校准（联网）")
        one = selected[0].match if len(keys) == 1 and keys[0] in self._pending else None
        actions = (
            (self.clear_button, not editing),
            (self.write_all_button, not editing and bool(self._pending)),
            (
                self.write_selected_button,
                not editing and any(key in self._pending for key in keys),
            ),
            (self.map_button, editing or one is not None),
            (
                self.reset_map_button,
                not editing and one is not None and one.method == "手动",
            ),
        )
        for button, available in actions:
            button.configure(
                state=tk.NORMAL if available and not self._working else tk.DISABLED
            )

    def _invalidate_results(self, *_: str) -> None:
        if not self.results:
            return
        self._close_map_session()
        self.track_index = None
        self.results.clear()
        self._pending.clear()
        self.table.delete(*self.table.get_children())
        self._selection_changed()
        self.status_var.set("文件或匹配规则已更改，请重新分析。")

    @staticmethod
    def _describe_paths(paths: tuple[Path, ...], kind: str) -> str:
        if len(paths) > 1:
            return f"已选择 {len(paths)} 个{kind}"
        name = paths[0].name
        return name if len(name) <= 32 else f"{name[:15]}…{name[-14:]}"

    def _choose_photos(self) -> None:
        paths = filedialog.askopenfilenames(title="选择需要定位的图片", filetypes=PHOTO_TYPES)
        if paths:
            self._invalidate_results()
            self.photo_paths = tuple(
                dict.fromkeys(Path(item).resolve() for item in paths)
            )
            self.photos_var.set(self._describe_paths(self.photo_paths, "图片"))
        self.after_idle(self.activate_window)

    def _choose_gpx(self) -> None:
        # Tk's Unix file picker uses case-sensitive glob patterns.
        patterns = tuple(
            "*." + "".join(f"[{c}{c.upper()}]" for c in ext[1:])
            for ext in sorted(TRACK_EXTENSIONS)
        )
        paths = filedialog.askopenfilenames(
            title="选择 GPX 或 CSV 轨迹文件",
            filetypes=(("轨迹文件（GPX、CSV）", patterns), ("所有文件", "*")),
        )
        if paths:
            if any(Path(item).suffix.lower() not in TRACK_EXTENSIONS for item in paths):
                messagebox.showwarning("不支持的轨迹格式", "请选择 GPX 或 CSV 轨迹文件。")
            else:
                self._set_tracks(tuple(Path(item).resolve() for item in paths))
        self.after_idle(self.activate_window)

    def _choose_gpx_folder(self) -> None:
        folder = filedialog.askdirectory(title="选择包含 GPX 或 CSV 轨迹的文件夹")
        if folder:
            try:
                paths = sorted(
                    item.resolve()
                    for item in Path(folder).iterdir()
                    if item.suffix.lower() in TRACK_EXTENSIONS and item.is_file()
                )
            except OSError as exc:
                messagebox.showerror("无法读取文件夹", str(exc))
            else:
                if paths:
                    self._set_tracks(tuple(paths))
                else:
                    messagebox.showwarning("没有轨迹", "这个文件夹中没有找到 GPX 或 CSV 轨迹文件。")
        self.after_idle(self.activate_window)

    def _set_tracks(self, paths: tuple[Path, ...]) -> None:
        self._invalidate_results()
        self.gpx_paths = tuple(dict.fromkeys(paths))
        self.gpx_var.set(self._describe_paths(self.gpx_paths, "轨迹文件"))

    def _start_analysis(self) -> None:
        if self._working:
            return
        if self.exiftool is None:
            self._submit("正在检查运行环境…", _check_backend, self._backend_ready)
            return
        try:
            settings = self.settings()
        except GeotagError as exc:
            messagebox.showerror("无法分析", str(exc))
            return
        self._invalidate_results()
        job = partial(
            analyze_files, self.photo_paths, self.gpx_paths, settings, self.exiftool
        )
        self._submit("正在读取图片和轨迹…", job, self._analysis_finished)

    def _analysis_finished(
        self, analysis: tuple[list[PhotoResult], TrackIndex]
    ) -> None:
        rows, self.track_index = analysis
        self.results = {f"photo-{i}": row for i, row in enumerate(rows)}
        self._pending = {key: row for key, row in self.results.items() if row.match}
        for item_id, row in self.results.items():
            self.show_row(item_id, row)
        matched = list(self._pending)
        if self.results:
            first = matched[0] if matched else next(iter(self.results))
            self.table.selection_set(first)
            self.table.focus(first)
        self._selection_changed()
        self.status_var.set(
            f"分析完成：读取 {len(self.track_index.points):,} 个轨迹点，"
            f"{len(rows)} 张图片中匹配成功 {len(matched)} 张。"
        )

    def _open_map_editor(self) -> None:
        if self.map_session is not None:
            # The next poll still consumes any edit accepted just before closing.
            self.map_session.stop()
            return
        selected = self.table.selection()
        if len(selected) != 1 or self.track_index is None:
            return
        key = selected[0]
        result = self.results[key]
        automatic = self._pending[key].match
        if not result.match or not result.corrected_utc or not automatic:
            return
        try:
            session = MapEditorSession(
                photo_name=result.metadata.path.name,
                current=result.match,
                automatic=automatic,
                track_segments=self.track_index.nearby_segments(result.corrected_utc),
            )
            session.start()
        except (OSError, GeotagError) as exc:
            messagebox.showerror("无法打开地图", str(exc))
            return
        self.map_session = session
        self._selection_changed()
        self.status_var.set("请在浏览器中应用位置，或点击“结束校准”放弃地图编辑。")
        self.after(250, self._poll_map_editor, session, key)

    def _poll_map_editor(self, session: MapEditorSession, key: str) -> None:
        if session is not self.map_session:
            return
        edited = session.poll_result()
        if edited is None:
            if session.is_stopped:
                self.map_session = None
                self._selection_changed()
                self.status_var.set("地图校准已结束，坐标未更改。")
            else:
                self.after(250, self._poll_map_editor, session, key)
            return
        self.map_session = None
        self._replace_result(
            key, self.results[key].with_location(edited.latitude, edited.longitude)
        )
        self.status_var.set(f"已应用手动位置：{edited.latitude:.7f}, {edited.longitude:.7f}")
        self.activate_window()

    def _reset_selected_location(self) -> None:
        selected = self.table.selection()
        if len(selected) == 1 and selected[0] in self._pending:
            self._replace_result(selected[0], self._pending[selected[0]])
            self.status_var.set("已恢复自动匹配位置。")

    def _replace_result(self, key: str, result: PhotoResult) -> None:
        self.results[key] = result
        self.show_row(key, result)
        self.table.selection_set(key)
        self.table.see(key)
        self._selection_changed()

    def _close_map_session(self) -> None:
        if self.map_session is not None:
            self.map_session.stop()
            self.map_session = None

    def _clear_location(self) -> None:
        if self._working or self.map_session is not None:
            return
        if self.exiftool is None:
            self._submit("正在检查运行环境…", _check_backend, self._backend_ready)
            return
        selected = filedialog.askopenfilename(title="选择要清除位置的照片", filetypes=PHOTO_TYPES)
        self.after_idle(self.activate_window)
        if not selected:
            return
        try:
            path = Path(selected).resolve(strict=True)
            if path.suffix.lower() not in IMAGE_EXTENSIONS:
                messagebox.showwarning("不支持的文件", "请选择一张支持的照片。")
                return
            version = FileVersion.from_stat(path.stat())
        except OSError as exc:
            messagebox.showerror("无法读取照片", str(exc))
            return
        backup = self.backup_var.get()
        if not messagebox.askyesno(
            "确认清除照片位置",
            f"{path}\n\n将清除这张照片的 EXIF GPS 信息和 XMP、IPTC、QuickTime 中的常见位置标签。"
            f"\n\n{_backup_notice(backup)}\n\n确定清除吗？",
            icon=messagebox.WARNING,
            default=messagebox.NO,
        ):
            return
        self._submit(
            "正在清除照片位置…",
            partial(
                self.exiftool.clear_location,
                path,
                create_backup=backup,
                expected_version=version,
            ),
            partial(self._clear_finished, path),
        )

    def _clear_finished(self, path: Path, _result: tuple[Path | None, str]) -> None:
        # A subsequent batch write must not restore the cleared location.
        for key, row in self.results.items():
            if row.metadata.path == path:
                self._pending.pop(key, None)
                clean = replace(
                    row.metadata,
                    gps_latitude=None,
                    gps_longitude=None,
                    gps_altitude=None,
                    has_location=False,
                )
                self.results[key] = replace(
                    row, metadata=clean, match=None, status="位置已清除"
                )
                self.show_row(key, self.results[key])
        self._selection_changed()
        self.status_var.set(f"已清除“{path.name}”的常见位置标签。")
        self.after_idle(self.activate_window)

    def _start_write(self, *, selected_only: bool) -> None:
        if self._working or self.exiftool is None or self.map_session is not None:
            return
        keys = self.table.selection() if selected_only else self._pending
        targets = [self.results[key] for key in keys if key in self._pending]
        if not targets:
            return
        names = "\n".join(
            f"• {row.metadata.path.name}   {row.match.latitude:.6f}, {row.match.longitude:.6f}"
            for row in targets[:8]
            if row.match
        )
        if len(targets) > 8:
            names += f"\n…以及另外 {len(targets) - 8} 张"
        backup = self.backup_var.get()
        if not messagebox.askyesno(
            "确认写入 GPS",
            f"将更新以下 {len(targets)} 张图片的 GPS 信息，覆盖已有位置。\n\n"
            f"{names}\n\n{_backup_notice(backup)}\n\n是否继续？",
            default=messagebox.NO,
        ):
            return
        self._submit(
            f"正在写入 {len(targets)} 张图片…",
            partial(write_photos, targets, self.exiftool, create_backup=backup),
            self._write_finished,
        )

    def _write_finished(self, report: WriteReport) -> None:
        written = set(report.succeeded)
        for key, row in self.results.items():
            if row.metadata.path in written:
                self._pending.pop(key, None)
                self.results[key] = replace(row, status="已写入")
                self.show_row(key, self.results[key])
        self._selection_changed()
        count = len(report.succeeded)
        self.status_var.set(f"写入完成：成功 {count} 张，失败 {len(report.failed)} 张。")
        if report.failed:
            errors = [f"{path.name}：{error}" for path, error in report.failed.items()]
            messagebox.showwarning("写入失败", "\n".join(errors[:12]))
        else:
            messagebox.showinfo("写入完成", f"已写入 {count} 张图片，并完成 GPS 回读校验。")
        self.after_idle(self.activate_window)

    def _request_close(self) -> None:
        if self._working:
            self.status_var.set("请等待当前操作完成后再关闭窗口。")
            return
        self.destroy()

    def destroy(self) -> None:
        self._close_map_session()
        self._executor.shutdown(wait=False)
        super().destroy()


def run() -> None:
    GeotagApp().mainloop()
