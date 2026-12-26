"use strict";
const $ = id => document.getElementById(id);
const native = window.webkit?.messageHandlers?.locate;
document.body.classList.toggle("mac", !!native);

const state = {
  photos: [], tracks: [], rows: [], selected: new Set(), generation: 0,
  current: null, filter: "all", busy: false, editing: false, inspecting: false,
};
const map = new LocateMap($("map"), { onChange: (lat, lon) => edit([lat, lon]), onOnlineChange: showMode });
const pending = row => row.position && !row.written;
const fmt = (point, decimals = 6) => preferences.values.coordinateFormat === "dms"
  ? point.map(degreesMinutesSeconds).join(" ") : point.map(n => n.toFixed(decimals)).join(", ");
const visible = row => state.filter === "all" || (state.filter === "matched") === !!row.position;
const photo = new PhotoPreview(request, moveRow);
const preferences = new Preferences(request, (next, previous) => {
  const languageChanged = next.language !== previous.language;
  if (languageChanged) {
    refreshHome();
    map.localize();
    photo.localize();
    updateMapButton();
    renderStatus();
    renderVersion();
  }
  if (next.online !== previous.online) map.setOnline(next.online);
  if ((languageChanged || next.coordinateFormat !== previous.coordinateFormat) && state.rows.length) {
    drawRows();
    details(state.rows[state.current]);
  }
});
window.showSettings = (pane = "general") => {
  if (state.busy || state.editing || $("dialog").open || $("viewer").open) return;
  preferences.show(pane);
};
$("settings-button").onclick = () => window.showSettings();

async function request(action, payload = {}) {
  if (native) return await native.postMessage({action, payload});
  const {result, error} = await window.pywebview.api.request(action, payload);
  if (error) throw new Error(error);
  return result;
}

function status(chinese, english, error = false) {
  state.status = {chinese, english};
  $("status").classList.toggle("error", error);
  renderStatus();
}

function renderStatus() {
  if (!state.status) return;
  const {chinese, english} = state.status;
  $("status").hidden = false;
  $("status").textContent = english ? t(chinese, english) : localizeMessage(chinese);
}

function photoCount(n) {
  return t(n + " 张照片", n + (n === 1 ? " photo" : " photos"));
}

function element(tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function dialog(title, paragraphs, {items = [], confirm, backup = false} = {}) {
  const box = $("dialog");
  $("dialog-title").textContent = title;
  const content = $("dialog-body");
  content.replaceChildren(...paragraphs.map(text => element("p", text)));
  if (items.length) {
    const list = document.createElement("ul");
    for (const item of items) list.append(element("li", item));
    content.append(list);
  }
  $("cancel").hidden = !confirm;
  $("accept").textContent = confirm || t("好", "OK");
  $("backup-options").hidden = !backup;
  if (backup) {
    $("backup").checked = preferences.values.backup;
    $("backup").onchange = () => {
      const save = $("backup").checked;
      $("backup-note").classList.toggle("warning", !save);
      $("backup-note").textContent = save
        ? t("备份保存在原图旁。已有的 .locate-backup 不会更新，可能仍含旧位置。",
            "Backups are saved next to the originals. Existing .locate-backup files are unchanged and may contain old locations.")
        : t("本次不创建备份，无法撤销。已有备份不会被删除，可能仍含旧位置。",
            "This edit cannot be undone. Existing backups are kept and may still contain location data.");
      $("accept").textContent = save ? confirm : t("不备份，" + confirm, confirm + " Without Backup");
    };
    $("backup").onchange();
  }
  box.showModal();
  content.scrollTop = 0;
  (confirm ? $("cancel") : $("accept")).focus();
  return new Promise(resolve => {
    // Capture the choice synchronously. A queued close event can arrive after
    // the next confirmation has opened and must never decide that operation.
    const finish = accepted => {
      const choice = accepted ? {backup: $("backup").checked} : null;
      box.close();
      resolve(choice);
    };
    $("accept").onclick = () => finish(true);
    $("cancel").onclick = () => finish(false);
    box.oncancel = event => { event.preventDefault(); finish(false); };
  });
}

function fail(error) {
  const text = error.message || String(error);
  status(text, null, true);
  if (!$("dialog").open) dialog(t("操作未完成", "Couldn’t Complete the Action"), [localizeMessage(text)]);
}

async function task(message, job) {
  if (state.busy || state.editing || $("dialog").open) return;
  state.busy = true;
  $("working").querySelector("strong").textContent = message;
  $("working").hidden = false;
  document.querySelector("aside").inert = document.querySelector("main").inert = true;
  try {
    await job();
  } catch (error) {
    fail(error);
  } finally {
    document.querySelector("aside").inert = document.querySelector("main").inert = false;
    state.busy = false;
    $("working").hidden = true;
    buttons();
  }
}

function buttons() {
  const locked = state.busy || state.editing;
  $("analyze").disabled = locked || !state.photos.length || !state.tracks.length;
  $("start").disabled = $("analyze").disabled;
  $("inspect").disabled = locked || !state.photos.length;
  $("clear-location").disabled = locked || !state.rows[state.current]?.hasLocation;
  $("write-all").disabled = locked || !state.rows.some(pending);
  $("write-selection").disabled = locked || !state.selected.size;
  $("write-selection").textContent = t("写入选中", "Write Selected") + (state.selected.size ? " (" + state.selected.size + ")" : "");
  $("reset").disabled = locked;
  const candidates = state.rows.filter(row => visible(row) && pending(row));
  const count = candidates.filter(row => state.selected.has(row.id)).length;
  const select = $("select-all");
  select.disabled = !candidates.length;
  select.checked = count > 0 && count === candidates.length;
  select.indeterminate = count > 0 && count < candidates.length;
}

function refreshHome() {
  const photos = state.photos.length, tracks = state.tracks.length;
  for (const kind of ["photos", "tracks"]) {
    const names = state[kind], label = $(kind + "-name");
    if (!names.length) continue;
    label.textContent = names.length === 1 ? names[0] : kind === "photos" ? photoCount(names.length) : names.length + t(" 条轨迹", " tracks");
    label.title = names.slice(0, 15).join("\n");
    label.closest("button").classList.add("chosen");
  }
  $("home-title").textContent = photos && tracks ? t("可以开始匹配了", "Ready to match") :
    photos ? t("已选择 " + photoCount(photos), photoCount(photos) + " selected") :
    tracks ? t("添加照片", "Add photos") : t("添加照片与轨迹", "Add photos and tracks");
  const trackCount = tracks + t(" 个轨迹文件", tracks === 1 ? " track" : " tracks");
  $("home-description").textContent = photos && tracks ? photoCount(photos) + " · " + trackCount +
    t("，分析不会修改原图。", ". Matching leaves your files untouched.") :
    photos ? t("添加轨迹以匹配位置，或直接查看和清除照片定位。", "Add a track to match photos, or view and remove existing locations.") :
    tracks ? t("已选择 " + trackCount + "，继续选择需要定位的照片。", trackCount + " selected. Choose the photos to match.") :
    native ? t("拖入照片和轨迹文件，或从本机选择。支持 GPX 和 CSV。", "Drop photos and GPX or CSV tracks here, or choose files below.") :
      t("根据拍摄时间，在 GPX 或 CSV 轨迹中找到照片的位置。", "Match photos to GPX or CSV tracks by capture time.");
  document.querySelector('.cta [data-choose="photos"]').hidden = !!photos;
  document.querySelector('.cta [data-choose="tracks"]').hidden = !!tracks;
  $("start").hidden = !(photos && tracks);
  $("inspect").hidden = !photos;
  buttons();
}

function invalidate() {
  if (state.rows.length || state.generation) {
    state.generation = 0;
    state.rows = [];
    state.current = null;
    state.selected.clear();
    state.filter = "all";
    state.inspecting = false;
    photo.clear();
    map.setOnline(false);
    map.clear();
    if ($("review").classList.contains("expanded")) $("expand-map").click();
    $("rows").replaceChildren();
    $("clear-location").hidden = $("writes").hidden = $("review").hidden = true;
    $("home").hidden = false;
    status("输入已更改，请重新分析。", "Inputs changed. Match the photos again.");
  }
  refreshHome();
}

window.locateDrag = active => { $("drop").hidden = !active || state.busy; };
window.locateDrop = files => {
  window.locateDrag(false);
  if (preferences.box.open) preferences.box.close();
  if ($("dialog").open) $("cancel").click();
  for (const kind of ["photos", "tracks"]) {
    if (files[kind]?.length) state[kind] = files[kind];
  }
  invalidate();
};
for (const button of document.querySelectorAll("[data-choose]")) {
  button.onclick = async () => {
    if (state.busy || state.editing) return;
    const kind = button.dataset.choose;
    try {
      const {names} = await request("choose", {kind});
      if (names.length) window.locateDrop({[kind === "folder" ? "tracks" : kind]: names});
    } catch (error) { fail(error); }
  };
}
for (const input of document.querySelectorAll("aside input")) {
  input.oninput = invalidate;
  input.onfocus = () => input.select();
}
for (const bar of document.querySelectorAll(".drag")) {
  bar.onmousedown = event => {
    if (native && event.button === 0 && !event.target.closest("button")) request("drag").catch(fail);
  };
}

function analyze() {
  if ($("analyze").disabled) return;
  const params = {};
  for (const key of ["timezone", "offset", "gap", "nearest"]) {
    const input = $(key);
    if (!input.value.trim() || !input.checkValidity() || (key === "gap" && +input.value <= 0)) {
      input.focus();
      status("请检查相机时区、校正时间和匹配范围。", "Check your camera time zone, clock offset and matching limits.", true);
      return;
    }
    params[key] = input.value.trim();
  }
  reviewPhotos(false, params);
}

function reviewPhotos(inspecting, params = {}) {
  if (state.busy || state.editing || $("dialog").open || $("viewer").open) return;
  invalidate();
  task(inspecting ? t("正在读取照片定位…", "Reading locations…") : t("正在匹配照片与轨迹…", "Matching photos to tracks…"), async () => {
    const {rows, points, generation} = await request(inspecting ? "inspect" : "analyze", params);
    const first = inspecting ? rows[0] : rows.find(pending) || rows[0];
    if (!first) throw new Error(t("没有读取到照片，请重新选择。", "No photos found. Choose photos again."));
    state.generation = generation;
    state.rows = rows;
    state.inspecting = inspecting;
    $("home").hidden = true;
    $("review").classList.toggle("inspecting", inspecting);
    $("review").hidden = $("clear-location").hidden = false;
    $("writes").hidden = inspecting;
    state.current = first.id;
    map.setOnline(preferences.values.online);
    state.selected = new Set(first.position ? [first.id] : []);
    drawRows();
    const total = rows.filter(row => row.position).length + " / " + rows.length;
    if (inspecting) status("查看照片定位 · 仅清除当前预览的照片位置", "Viewing locations · Remove GPS affects only the previewed photo");
    else status("已匹配 " + total + " 张照片  ·  " + points.toLocaleString() + " 个轨迹点",
      "Matched " + total + "  ·  " + points.toLocaleString() + (points === 1 ? " track point" : " track points"));
    await focusRow(first.id);
  });
}
$("analyze").onclick = $("start").onclick = analyze;
$("inspect").onclick = () => reviewPhotos(true);
$("analyze").querySelector("kbd").textContent = native ? "⌘ ↩" : "Ctrl ↵";

function rowNode(row) {
  const line = element("div", "", "row");
  line.id = "row-" + row.id;
  line.setAttribute("role", "listitem");
  line.classList.toggle("active", row.id === state.current);
  const check = document.createElement("input");
  check.type = "checkbox";
  check.setAttribute("aria-label", t("选择 ", "Select ") + row.name);
  check.disabled = !pending(row);
  check.checked = state.selected.has(row.id);
  check.onclick = event => {
    event.stopPropagation();
    if (check.checked) state.selected.add(row.id);
    else state.selected.delete(row.id);
    buttons();
  };
  const name = element("span", row.name, "filename");
  name.title = row.name;
  const badge = row.cleared ? t("已清除定位", "GPS removed") :
    state.inspecting ? (row.hasLocation ? t("有定位", "Has location") : t("无定位", "No location")) :
    row.written ? t("已写入", "Written") : !row.position ? t("未匹配", "Unmatched") :
    row.method === "手动" ? t("手动校准", "Manual") :
    localizeMessage(row.method) + " · " + localizeMessage(row.confidence);
  const tone = row.cleared || state.inspecting ? "" : row.written || row.method === "精确" ? "ok" :
    !row.position || row.confidence === "低" ? "warn" : "";
  const point = row.position || row.original;
  const coordinate = element("span", point ? fmt(point, 5) : "—", "row-coordinate");
  coordinate.title = coordinate.textContent;
  line.append(check, name, element("span", row.capture || t("无拍摄时间", "No capture time")),
    coordinate, element("span", badge, "badge " + tone));
  line.onclick = () => selectRow(row.id);
  return line;
}

function moveRow(delta) {
  const rows = state.rows.filter(visible);
  const next = rows.findIndex(row => row.id === state.current) + delta;
  if (rows[next]) selectRow(rows[next].id);
}

function selectRow(id) {
  if (state.busy || state.editing) return;
  if (state.selected.size <= 1) {
    for (const previous of state.selected) {
      const checkbox = $("row-" + previous)?.querySelector("input");
      if (checkbox) checkbox.checked = false;
    }
    state.selected.clear();
    if (pending(state.rows[id])) {
      state.selected.add(id);
      $("row-" + id).querySelector("input").checked = true;
    }
    buttons();
  }
  focusRow(id);
}

function drawRows() {
  $("review").classList.toggle("dms", preferences.values.coordinateFormat === "dms");
  const fragment = document.createDocumentFragment();
  for (const row of state.rows) if (visible(row)) fragment.append(rowNode(row));
  if (!fragment.childElementCount) fragment.append(element("p", t("没有符合条件的照片", "No photos match this filter"), "nothing"));
  $("rows").replaceChildren(fragment);
  $("total").textContent = state.rows.length;
  for (const button of document.querySelectorAll("[data-filter]")) {
    const filter = button.dataset.filter;
    button.setAttribute("aria-pressed", String(filter === state.filter));
    button.disabled = filter !== "all" && !state.rows.some(row => !!row.position === (filter === "matched"));
  }
  buttons();
}

$("select-all").onchange = event => {
  for (const row of state.rows) {
    if (!pending(row) || !visible(row)) continue;
    if (event.target.checked) state.selected.add(row.id);
    else state.selected.delete(row.id);
  }
  drawRows();
};
for (const button of document.querySelectorAll("[data-filter]")) {
  button.onclick = () => {
    state.filter = button.dataset.filter;
    drawRows();
    const first = state.rows.find(visible);
    if (first && !visible(state.rows[state.current])) focusRow(first.id);
    else photo.navigation(state.current, state.rows.filter(visible));
  };
}

function details(row) {
  const point = row.position || row.original;
  $("clear-location").disabled = state.busy || state.editing || !row.hasLocation;
  $("clear-location").title = row.hasLocation ? t("仅清除 " + row.name + " 的定位", "Remove location from " + row.name + " only") :
    t("未检测到可清除的定位", "No location to remove");
  $("no-match").hidden = !!point;
  $("no-match").querySelector("strong").textContent = row.cleared ? t("已清除定位", "Location removed") :
    row.hasLocation ? t("没有完整坐标", "Incomplete coordinates") :
    state.inspecting ? t("未检测到定位", "No location found") : t("没有匹配位置", "No match");
  $("no-match").querySelector("span").textContent = row.cleared ? t("重新分析后可再次匹配", "Match again to add a location") :
    state.inspecting ? (row.hasLocation ? t("可以清除已有的地点标签", "Existing place tags can be removed") : "") : localizeMessage(row.status);
  $("map-tools").hidden = !point;
  $("coordinate").textContent = point ? fmt(point) + (row.altitude === null ? "" : "  ·  " + row.altitude.toFixed(1) + " m") :
    row.cleared ? t("已清除定位", "Location removed") : t("无坐标", "No coordinates");
  $("reset").hidden = row.method !== "手动" || row.written;
  $("tip").textContent = row.cleared ? "" : !row.position && row.original ? t("照片原有定位", "Original location") :
    state.inspecting ? "" : !row.position ? t("请检查相机时区和校正时间", "Check camera time") :
    row.written ? t("已写入，重新分析后可修改", "Saved. Match again to edit.") :
    row.method === "手动" ? t("已校准，尚未写入", "Unsaved adjustment") : t("拖动图钉或点按地图校准", "Drag pin or click map");
  const parts = [row.tag || t("无时间标签", "No time tag")];
  if (row.utc) parts.push("UTC " + row.utc);
  parts.push(localizeMessage(row.detail || row.status));
  if (!row.cleared && !state.inspecting && !row.written) {
    parts.push(row.original ? t("原位置 ", "Original ") + fmt(row.original, 5) :
      row.hasLocation ? t("原图含地点标签", "Original has place tags") : t("原图无 GPS", "No original GPS"));
  }
  $("detail").replaceChildren(...parts.map(text => element("span", text)));
}

let viewRequest = 0;
async function focusRow(id) {
  if (state.editing) return;
  $("row-" + state.current)?.classList.remove("active");
  state.current = id;
  const active = $("row-" + id);
  active?.classList.add("active");
  active?.scrollIntoView({block: "nearest"});
  const row = state.rows[id], generation = state.generation;
  const serial = ++viewRequest;
  photo.navigation(id, state.rows.filter(visible));
  photo.show(generation, row);
  if (!row.position && !row.original && $("review").classList.contains("expanded")) $("expand-map").click();
  details(row);
  map.clear();
  if (!row.position) {
    if (row.original) map.show({position: row.original, editable: false});
    return;
  }
  try {
    const {segments} = await request("nearby", {generation, id});
    if (serial === viewRequest && generation === state.generation) {
      map.show({...row, segments, editable: !row.written});
    }
  } catch (error) {
    if (generation === state.generation && serial === viewRequest) fail(error);
  }
}

function showMode(online) {
  $("offline").setAttribute("aria-pressed", String(!online));
  $("online").setAttribute("aria-pressed", String(online));
}
$("offline").onclick = () => map.setOnline(false);
$("online").onclick = () => map.setOnline(true);
function updateMapButton() {
  const expanded = $("review").classList.contains("expanded");
  $("expand-map").title = expanded ? t("收起地图", "Collapse map") : t("展开地图", "Expand map");
  $("expand-map").setAttribute("aria-label", $("expand-map").title);
  $("expand-map").querySelector("use").setAttribute("href", expanded ? "#close" : "#expand");
}
$("expand-map").onclick = () => {
  $("review").classList.toggle("expanded");
  updateMapButton();
  map.resize();
};

async function edit(position) {
  const id = state.current, generation = state.generation;
  if (state.busy || state.editing || !generation) return;
  state.editing = true;
  $("map").inert = true;
  buttons();
  try {
    const {row} = await request("edit", {generation, id, position});
    if (generation !== state.generation) return;
    state.rows[id] = row;
    $("row-" + id)?.replaceWith(rowNode(row));
    details(row);
    if (!position) {
      state.editing = false;
      await focusRow(id);
    }
  } catch (error) {
    state.editing = false;
    if (generation === state.generation) { await focusRow(id); fail(error); }
  } finally {
    $("map").inert = false;
    state.editing = false;
    buttons();
  }
}
$("reset").onclick = () => edit(null);

async function write(all) {
  if (state.busy || state.editing) return;
  const {generation} = state;
  const rows = state.rows.filter(row => pending(row) && (all || state.selected.has(row.id)));
  if (!rows.length) return;
  const ok = await dialog(t("写入 " + rows.length + " 张照片的 GPS 信息？", "Write GPS to " + photoCount(rows.length) + "?"), [
    t("将修改以下照片的原文件，已有 GPS 位置会被覆盖。", "This changes the original files and replaces any existing GPS coordinates.")
  ], {items: rows.map(row => row.name + "　" + fmt(row.position)), confirm: t("确认写入", "Write"), backup: true});
  if (!ok || generation !== state.generation) return;
  const {backup} = ok;
  task(t("正在写入并回读校验…", "Writing and verifying photos…"), async () => {
    const {succeeded, failed} = await request("write", {generation, ids: rows.map(row => row.id), backup});
    for (const id of succeeded) {
      state.rows[id].written = true;
      state.rows[id].hasLocation = true;
      state.rows[id].original = state.rows[id].position;
      state.selected.delete(id);
    }
    drawRows();
    await focusRow(state.current);
    status("已写入并校验 " + succeeded.length + " 张照片" + (failed.length ? "，失败 " + failed.length + " 张" : "。"),
      "Written and verified " + succeeded.length + (failed.length ? "  ·  Failed " + failed.length : ""));
    if (failed.length) dialog(t("部分照片未能写入", "Some Photos Couldn’t Be Updated"), [],
      {items: failed.map(f => state.rows[f.id].name + "　" + localizeMessage(f.error))});
  });
}
$("write-all").onclick = () => write(true);
$("write-selection").onclick = () => write(false);

$("clear-location").onclick = async () => {
  const {current: id, generation} = state;
  const row = state.rows[id];
  if (state.busy || state.editing || !row?.hasLocation) return;
  const ok = await dialog(t("清除这张照片的定位？", "Remove this photo’s location?"), [
    t("仅修改当前预览的照片。将移除 EXIF GPS 和 XMP、IPTC、QuickTime 中的常见坐标与地点标签。照片说明及外部文件保持不变。",
      "Only the previewed photo will change. This removes EXIF GPS and common location tags in XMP, IPTC and QuickTime. Captions and external files are unchanged.")
  ], {items: [row.name + (row.original ? "　" + fmt(row.original) : "")], confirm: t("确认清除", "Remove"), backup: true});
  if (!ok || generation !== state.generation || id !== state.current) return;
  const {backup} = ok;
  task(t("正在清除定位并校验照片…", "Removing location and verifying photo…"), async () => {
    const result = await request("clear_location", {generation, id, backup});
    state.rows[id] = result.row;
    state.selected.delete(id);
    state.filter = "all";
    map.setOnline(false);
    drawRows();
    await focusRow(id);
    status("已清除 " + row.name + " 的定位。", "Removed location from " + row.name + ".");
  });
};

document.addEventListener("keydown", event => {
  if (state.busy || $("dialog").open || $("viewer").open || preferences.box.open || event.defaultPrevented) return;
  if ((event.metaKey || event.ctrlKey) && event.key === ",") {
    event.preventDefault();
    window.showSettings();
    return;
  }
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
    event.preventDefault();
    analyze();
  } else if (event.key === "Escape" && $("review").classList.contains("expanded")) {
    $("expand-map").click();
  } else if (event.key === " " && state.rows.length && !event.target.closest("input, button, #map")) {
    event.preventDefault();
    if (!event.repeat) photo.open();
  } else if (state.rows.length && !event.target.closest("aside, #map") && ["ArrowUp", "ArrowDown"].includes(event.key)) {
    event.preventDefault();
    moveRow(event.key === "ArrowUp" ? -1 : 1);
  }
});

function renderVersion() {
  if (!state.info) return;
  const {appVersion, version} = state.info;
  $("versions").textContent = t("版本 ", "Version ") + appVersion + "   ·   ExifTool " + version;
}

async function initialize() {
  refreshHome();
  try {
    [state.info] = await Promise.all([request("info"), preferences.load()]);
    renderVersion();
  } catch (error) { fail(error); }
}
if (native || window.pywebview?.api) initialize();
else window.addEventListener("pywebviewready", initialize, {once: true});
