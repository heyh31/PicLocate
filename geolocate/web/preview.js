"use strict";

// At most one decode at a time. While the user moves through a burst, keep
// only the last request. Never show the previous photo beside new coordinates.
class PhotoPreview {
  constructor(request, move) {
    this.request = request;
    this.cache = new Map();
    this.viewer = $("viewer");
    this.canvas = $("viewer-canvas");
    this.small = $("preview");
    this.large = $("viewer-image");
    this.viewer.onclose = () => {
      this.large.removeAttribute("src");
      this.zoom(false);
      if (this.row) this.render(true);
    };
    $("photo-open").onclick = $("magnify-photo").onclick = () => this.open();
    $("close-viewer").onclick = () => this.viewer.close();
    $("previous-photo").onclick = () => move(-1);
    $("next-photo").onclick = () => move(1);
    $("zoom-photo").onclick = () => this.zoom(!this.zoomed);
    this.viewer.addEventListener("keydown", event => {
      if (event.key === " " || event.key === "Escape") {
        event.preventDefault();
        this.viewer.close();
      } else if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
        event.preventDefault();
        move(event.key === "ArrowLeft" ? -1 : 1);
      }
    });
    this.viewer.onclick = event => {
      if (event.target === this.viewer) this.viewer.close();
    };
    this.large.onpointerdown = event => {
      if (event.button !== 0) return;
      this.large.setPointerCapture(event.pointerId);
      this.drag = {
        x: event.clientX, y: event.clientY,
        left: this.canvas.scrollLeft, top: this.canvas.scrollTop,
      };
    };
    this.large.onpointermove = event => {
      if (!this.drag || !this.zoomed) return;
      const dx = this.drag.x - event.clientX, dy = this.drag.y - event.clientY;
      if (Math.hypot(dx, dy) > 4) this.drag.moved = true;
      this.canvas.scrollTo(this.drag.left + dx, this.drag.top + dy);
    };
    this.large.onpointerup = event => {
      if (!this.drag) return;
      if (!this.drag.moved) this.zoom(!this.zoomed, event.offsetX, event.offsetY);
      this.drag = null;
    };
    this.large.onpointercancel = () => { this.drag = null; };
    this.localize();
  }

  localize() {
    const label = (id, text, shortcut) => {
      $(id).title = text + shortcut;
      $(id).setAttribute("aria-label", text);
    };
    for (const id of ["photo-open", "magnify-photo"]) {
      label(id, t("放大照片", "Enlarge photo"), t("（空格）", " (Space)"));
    }
    label("previous-photo", t("上一张", "Previous photo"), t("（←）", " (←)"));
    label("next-photo", t("下一张", "Next photo"), t("（→）", " (→)"));
    label("close-viewer", t("关闭预览", "Close preview"), t("（Esc）", " (Esc)"));
    this._updateZoomLabel();
    this._setStatus(this.status);
  }

  _updateZoomLabel() {
    const button = $("zoom-photo");
    button.title = this.zoomed ? t("适应窗口", "Fit to window") : t("放大细节", "Zoom in");
    button.setAttribute("aria-label", button.title);
  }

  _setStatus(status = "") {
    this.status = status;
    let message = "";
    if (status === "loading") message = t("正在加载照片…", "Loading photo…");
    if (status === "unavailable") message = t("此照片暂时无法预览", "Preview unavailable for this photo.");
    $("preview-status").textContent = $("viewer-status").textContent = message;
  }

  zoom(on, x = this.canvas.clientWidth / 2, y = this.canvas.clientHeight / 2) {
    this.zoomed = on;
    this.canvas.classList.toggle("zoomed", on);
    $("zoom-photo").setAttribute("aria-pressed", String(on));
    this._updateZoomLabel();
    if (on) {
      const factor = this.large.clientWidth / this.canvas.clientWidth;
      this.canvas.scrollTo(x * factor - this.canvas.clientWidth / 2, y * factor - this.canvas.clientHeight / 2);
    } else this.canvas.scrollTo(0, 0);
  }

  open() {
    if (this.small.hidden || !this.row || this.viewer.open) return;
    this.viewer.showModal();
    this.render();
  }

  clear() {
    this.row = this.pending = null;
    clearTimeout(this.timer);
    this._setStatus();
    this.cache.clear();
    if (this.viewer.open) this.viewer.close();
    for (const img of [this.large, this.small]) {
      img.hidden = true;
      img.removeAttribute("src");
    }
    $("photo-name").textContent = $("viewer-name").textContent = "";
  }

  navigation(id, rows) {
    $("previous-photo").disabled = id === rows[0]?.id;
    $("next-photo").disabled = id === rows[rows.length - 1]?.id;
  }

  show(generation, row) {
    if (this.row?.id === row.id && this.generation === generation) return;
    this.row = row;
    this.generation = generation;
    $("photo-name").textContent = $("photo-name").title = $("viewer-name").textContent = row.name;
    this.small.alt = this.large.alt = row.name;
    this.zoom(false);
    this.render();
  }

  display(src, status = "") {
    $("photo-open").disabled = $("magnify-photo").disabled = $("zoom-photo").disabled = !src;
    this._setStatus(status);
    this.small.hidden = this.large.hidden = !src;
    if (!src) {
      this.small.removeAttribute("src");
      this.large.removeAttribute("src");
      return;
    }
    this.small.src = src;
    if (this.viewer.open) this.large.src = src;
  }

  render(reuseDisplayed = false) {
    const id = this.row.id, large = this.viewer.open;
    const cached = this.cache.get(id);
    clearTimeout(this.timer);
    this.pending = null;
    // Retain the decoded image briefly while switching back from the viewer.
    const placeholder = cached || (reuseDisplayed && this.small.getAttribute("src"));
    this.display(placeholder, placeholder ? "" : "loading");
    if (cached && !large) return;
    this.pending = {generation: this.generation, id, large};
    this.timer = setTimeout(() => this.load(), 65);
  }

  async load() {
    if (this.loading || !this.pending) return;
    const params = this.pending;
    this.pending = null;
    const current = () => params.generation === this.generation && params.id === this.row?.id &&
      params.large === this.viewer.open;
    this.loading = true;
    try {
      const {src} = await this.request("preview", params);
      if (!current()) return;
      const decoded = new Image();
      decoded.src = src;
      await decoded.decode();
      if (!current()) return;
      if (!params.large) {
        if (this.cache.size >= 6) this.cache.delete(this.cache.keys().next().value);
        this.cache.set(params.id, src);
      }
      this.display(src);
    } catch (error) {
      if (current() && !this.cache.has(params.id)) {
        this.display(null, "unavailable");
      }
    } finally {
      this.loading = false;
      if (this.pending) this.load();
    }
  }
}
