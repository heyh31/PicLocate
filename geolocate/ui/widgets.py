"""Tk theme and platform-specific button behavior."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

COLORS = {
    "background": "#F3F5F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "text": "#182033",
    "muted": "#667085",
    "border": "#DDE3EC",
    "accent": "#2864DC",
    "accent_hover": "#1F52BD",
    "accent_soft": "#EAF1FF",
    "success": "#137A4A",
    "success_hover": "#0F633C",
    "warning_soft": "#FFF7DF",
    "disabled": "#A5ADBA",
}

_MACOS_CLICK_THROUGH_ENABLED = False
_MACOS_FIRST_MOUSE_METHOD: object | None = None


def enable_macos_click_through(root: tk.Misc) -> bool:
    """Allow the first click on an inactive Tk window to reach its widget."""

    global _MACOS_CLICK_THROUGH_ENABLED, _MACOS_FIRST_MOUSE_METHOD
    if root.tk.call("tk", "windowingsystem") != "aqua":
        return False
    if _MACOS_CLICK_THROUGH_ENABLED:
        return True
    try:
        import objc
    except ImportError:
        return False

    try:
        content_view_class = objc.lookUpClass("TKContentView")

        def acceptsFirstMouse_(_view: object, _event: object) -> bool:
            return True

        method = objc.selector(
            acceptsFirstMouse_,
            selector=b"acceptsFirstMouse:",
            signature=b"B@:@",
        )
        objc.classAddMethod(
            content_view_class,
            b"acceptsFirstMouse:",
            method,
        )
        _MACOS_FIRST_MOUSE_METHOD = method
        _MACOS_CLICK_THROUGH_ENABLED = True
        return True
    except Exception:
        return False


class SingleClickButton(ttk.Button):
    """A ttk button that survives lost release events without double invoking."""

    _FALLBACK_DELAY_MS = 160

    def __init__(self, master: tk.Misc | None = None, **kwargs: object) -> None:
        super().__init__(master, **kwargs)
        self._click_armed = False
        self._fallback_after_id: str | None = None
        self.bind("<ButtonPress-1>", self._on_button_press)
        self.bind("<ButtonRelease-1>", self._on_button_release)
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_button_press(self, _event: tk.Event) -> str:
        if self.instate(("disabled",)):
            return "break"
        self.focus_set()
        self.state(("pressed",))
        self._click_armed = True
        self._cancel_fallback()
        self._fallback_after_id = self.after(
            self._FALLBACK_DELAY_MS,
            self._invoke_armed_click,
        )
        return "break"

    def _on_button_release(self, _event: tk.Event) -> str:
        self._invoke_armed_click()
        return "break"

    def _invoke_armed_click(self) -> None:
        if not self._click_armed:
            return
        self._click_armed = False
        self._cancel_fallback()
        try:
            self.state(("!pressed",))
            if not self.instate(("disabled",)):
                self.invoke()
        except tk.TclError:
            pass

    def _cancel_fallback(self) -> None:
        if self._fallback_after_id is None:
            return
        try:
            self.after_cancel(self._fallback_after_id)
        except tk.TclError:
            pass
        self._fallback_after_id = None

    def _on_destroy(self, _event: tk.Event) -> None:
        self._click_armed = False
        self._cancel_fallback()


def configure_theme(root: tk.Tk) -> None:
    root.configure(background=COLORS["background"])
    style = ttk.Style(root)
    style.theme_use("clam")

    default_font = tkfont.nametofont("TkDefaultFont")
    default_font.configure(size=13)
    text_font = tkfont.nametofont("TkTextFont")
    text_font.configure(size=13)
    fixed_font = tkfont.nametofont("TkFixedFont")
    fixed_font.configure(size=12)
    family = default_font.actual("family")
    title_font = tkfont.Font(family=family, size=25, weight="bold")
    section_font = tkfont.Font(family=family, size=15, weight="bold")
    small_bold_font = tkfont.Font(family=family, size=12, weight="bold")

    # Keep references for the lifetime of the window (Tk names alone are not enough).
    root.locate_fonts = (title_font, section_font, small_bold_font)

    style.configure(
        ".",
        background=COLORS["background"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        focuscolor=COLORS["accent"],
    )
    style.configure("App.TFrame", background=COLORS["background"])
    style.configure("Card.TFrame", background=COLORS["surface"])
    style.configure(
        "Card.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["text"],
    )
    style.configure(
        "Muted.TLabel",
        background=COLORS["background"],
        foreground=COLORS["muted"],
    )
    style.configure(
        "CardMuted.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["muted"],
    )
    style.configure(
        "Title.TLabel",
        background=COLORS["background"],
        foreground=COLORS["text"],
        font=title_font,
    )
    style.configure(
        "Section.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        font=section_font,
    )
    style.configure(
        "Eyebrow.TLabel",
        background=COLORS["surface"],
        foreground=COLORS["accent"],
        font=small_bold_font,
    )
    style.configure(
        "Status.TLabel",
        background=COLORS["accent_soft"],
        foreground=COLORS["accent"],
        padding=(10, 6),
    )
    style.configure(
        "TButton",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["surface"],
        darkcolor=COLORS["surface"],
        padding=(12, 8),
        relief="flat",
    )
    style.map(
        "TButton",
        background=[
            ("pressed", COLORS["surface_alt"]),
            ("active", COLORS["surface_alt"]),
            ("disabled", COLORS["surface_alt"]),
        ],
        foreground=[("disabled", COLORS["disabled"])],
        bordercolor=[("active", "#B9C2D0")],
    )
    style.configure(
        "Primary.TButton",
        background=COLORS["accent"],
        foreground="#FFFFFF",
        bordercolor=COLORS["accent"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
        font=small_bold_font,
    )
    style.map(
        "Primary.TButton",
        background=[
            ("pressed", COLORS["accent_hover"]),
            ("active", COLORS["accent_hover"]),
            ("disabled", "#AFC3EA"),
        ],
        foreground=[("disabled", "#F7F9FD")],
        bordercolor=[("disabled", "#AFC3EA")],
    )
    style.configure(
        "Success.TButton",
        background=COLORS["success"],
        foreground="#FFFFFF",
        bordercolor=COLORS["success"],
        lightcolor=COLORS["success"],
        darkcolor=COLORS["success"],
        font=small_bold_font,
    )
    style.map(
        "Success.TButton",
        background=[
            ("pressed", COLORS["success_hover"]),
            ("active", COLORS["success_hover"]),
            ("disabled", "#A9C9BA"),
        ],
        foreground=[("disabled", "#F7F9FD")],
        bordercolor=[("disabled", "#A9C9BA")],
    )
    style.configure(
        "TEntry",
        fieldbackground=COLORS["surface"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        padding=(8, 7),
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["surface"],
        background=COLORS["surface"],
        bordercolor=COLORS["border"],
        arrowcolor=COLORS["muted"],
        padding=(8, 7),
    )
    style.configure(
        "Treeview",
        background=COLORS["surface"],
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        borderwidth=0,
        relief="flat",
        rowheight=36,
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["accent_soft"])],
        foreground=[("selected", COLORS["accent_hover"])],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["surface_alt"],
        foreground=COLORS["muted"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["surface_alt"],
        darkcolor=COLORS["surface_alt"],
        relief="flat",
        padding=(8, 10),
        font=small_bold_font,
    )
    style.map(
        "Treeview.Heading",
        background=[("active", COLORS["accent_soft"])],
    )
    style.configure(
        "Horizontal.TProgressbar",
        background=COLORS["accent"],
        troughcolor=COLORS["accent_soft"],
        borderwidth=0,
        thickness=5,
    )
