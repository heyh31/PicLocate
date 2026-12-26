"use strict";

function degreesMinutesSeconds(value, index) {
  const direction = index === 0 ? (value < 0 ? "S" : "N") : (value < 0 ? "W" : "E");
  // Round before splitting so a coordinate near a whole degree never ends in 60″.
  const units = Math.round(Math.abs(value) * 360000);
  const degrees = Math.floor(units / 360000);
  const minutes = Math.floor(units / 6000) % 60;
  const seconds = (units % 6000 / 100).toFixed(2);
  return degrees + "°" + minutes + "′" + seconds + "″" + direction;
}

class Preferences {
  constructor(request, onChange) {
    this.request = request;
    this.onChange = onChange;
    this.box = $("preferences");
    this.values = {backup: true, online: false, coordinateFormat: "decimal", language: "zh-CN"};
    this.tabs = [...this.box.querySelectorAll('[role="tab"]')];
    this.tabs.forEach((tab, index) => {
      tab.onclick = () => this.show(tab.getAttribute("aria-controls"));
      tab.onkeydown = event => {
        const count = this.tabs.length;
        const next = {ArrowLeft: (index + count - 1) % count, ArrowRight: (index + 1) % count,
          Home: 0, End: count - 1}[event.key];
        if (next === undefined) return;
        event.preventDefault();
        this.tabs[next].click();
      };
    });
    this.controls = this.box.querySelectorAll("select, input");
    for (const control of this.controls) control.onchange = () => this.save();
    $("close-settings").onclick = () => this.box.close();
    this.update();
    this.lock(true);
  }

  show(pane) {
    const selected = this.tabs.find(tab => tab.getAttribute("aria-controls") === pane);
    if (!selected) return;
    for (const tab of this.tabs) {
      const active = tab === selected;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      $(tab.getAttribute("aria-controls")).hidden = !active;
    }
    if (!this.box.open) this.box.showModal();
    $(pane).scrollTop = 0;
    selected.focus();
  }

  lock(locked) {
    for (const control of this.controls) control.disabled = locked;
  }

  update() {
    const {backup, online, coordinateFormat, language} = this.values;
    if (document.documentElement.lang !== language) translatePage(language);
    $("pref-language").value = language;
    $("pref-backup").checked = backup;
    $("pref-format").value = coordinateFormat;
    $("pref-map").value = online ? "online" : "offline";
    $("pref-backup-note").classList.toggle("warning", !backup);
    $("pref-backup-note").textContent = backup
      ? t("备份与原图保存在同一文件夹。写入或清除定位前可以单独更改此选项。",
          "Backups are saved next to the originals. You can change this option each time you confirm an edit.")
      : t("关闭后默认不创建备份，修改无法撤销。确认写入或清除定位时仍可勾选备份。",
          "Edits without a backup cannot be undone. You can still enable backups when confirming an edit.");
  }

  async load() {
    const previous = this.values;
    try {
      this.values = await this.request("preferences");
      this.update();
      this.onChange(this.values, previous);
    } finally {
      this.lock(false);
    }
  }

  async save() {
    const previous = this.values;
    this.lock(true);
    $("pref-error").hidden = true;
    try {
      this.values = await this.request("save_preferences", {
        language: $("pref-language").value,
        backup: $("pref-backup").checked,
        online: $("pref-map").value === "online",
        coordinateFormat: $("pref-format").value,
      });
    } catch (error) {
      $("pref-error").textContent = localizeMessage(error.message || String(error));
      $("pref-error").hidden = false;
    } finally {
      this.update();
      this.lock(false);
    }
    if (this.values !== previous) this.onChange(this.values, previous);
  }
}
