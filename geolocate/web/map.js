(() => {
  "use strict";

  const L = window.L;
  const blue = "#52738d";
  const tileURL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  const attribution = '© <a href="https://www.openstreetmap.org/copyright" ' +
    'target="_blank" rel="noopener">OpenStreetMap</a> <span class="lm-contributors">contributors</span>';
  const notices = {
    loading: () => t("正在加载街道地图…", "Loading street map…"),
    partial: () => t("部分街道地图未载入", "Some parts of the map could not load."),
    offline: () => t("底图暂时无法加载，仍可离线校准位置", "Map unavailable. You can still adjust the pin offline."),
  };
  const pinIcon = L.divIcon({
    className: "lm-pin",
    iconSize: [34, 42],
    iconAnchor: [17, 41],
    html: `<svg width="34" height="42" viewBox="0 0 34 42" aria-hidden="true">
      <path d="M17 40C15 40 2 23 2 16a15 15 0 1 1 30 0C32 23 19 40 17 40Z"
            fill="${blue}" stroke="white" stroke-width="2.3"/>
      <circle cx="17" cy="16" r="5.7" fill="white"/>
    </svg>`
  });

  // Choose evenly numbered degrees, then project each line through Leaflet
  // so that the grid stays aligned with the track at all latitudes.
  function ticks(start, end, pixels, draw) {
    const ideal = (end - start) * 130 / pixels;
    if (!Number.isFinite(ideal) || ideal < 1e-8) return;
    const unit = 10 ** Math.floor(Math.log10(ideal));
    const major = [1, 2, 5, 10].reduce((a, b) =>
      Math.abs(a * unit - ideal) < Math.abs(b * unit - ideal) ? a : b
    ) * unit;
    const step = major / 5;
    const digits = Math.max(0, -Math.floor(Math.log10(major)));
    for (let i = Math.ceil(start / step); i <= Math.floor(end / step); i++) {
      draw(i * step, i % 5 === 0, digits);
    }
  }

  function drawGrid(map, canvas) {
    const { x: width, y: height } = map.getSize();
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    const w = Math.round(width * ratio), h = Math.round(height * ratio);
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.font = '10px ui-monospace, "SFMono-Regular", Consolas, monospace';
    const style = getComputedStyle(canvas);
    const majorColor = style.getPropertyValue("--lm-major");
    const minorColor = style.getPropertyValue("--lm-minor");
    const labelColor = style.getPropertyValue("--lm-label");
    const bounds = map.getBounds();

    function line(pixel, vertical, major) {
      const p = Math.round(pixel);
      ctx.fillStyle = major ? majorColor : minorColor;
      if (vertical) ctx.fillRect(p, 0, 1, height);
      else ctx.fillRect(0, p, width, 1);
      ctx.fillStyle = labelColor;
    }

    ticks(bounds.getWest(), bounds.getEast(), width, (lng, major, digits) => {
      const x = map.latLngToContainerPoint([0, lng]).x;
      line(x, true, major);
      if (major && x > 90 && x < width - 75) {
        const lon = L.Util.wrapNum(lng, [-180, 180]);
        ctx.fillText(`${Math.abs(lon).toFixed(digits)}°${lon < 0 ? "W" : "E"}`, x + 5, height - 9);
      }
    });
    ticks(bounds.getSouth(), bounds.getNorth(), height, (lat, major, digits) => {
      const y = map.latLngToContainerPoint([lat, 0]).y;
      line(y, false, major);
      if (major && y > 48 && y < height - 30) {
        ctx.fillText(`${Math.abs(lat).toFixed(digits)}°${lat < 0 ? "S" : "N"}`, 9, y - 5);
      }
    });
  }

  function addControls(map, recenter) {
    L.control.attribution({ prefix: false }).addTo(map);
    L.control.scale({ imperial: false, maxWidth: 78 }).addTo(map);
    L.control.zoom({ position: "topright" }).addTo(map);

    const control = L.control({ position: "topright" });
    control.onAdd = () => {
      const button = L.DomUtil.create("button", "lm-recenter");
      button.type = "button";
      button.innerHTML = `<svg width="17" height="17" viewBox="0 0 20 20" fill="none"
          stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true">
        <circle cx="10" cy="10" r="6.2"/><circle cx="10" cy="10" r="1.6" fill="currentColor"/>
        <path d="M10 1v2M10 17v2M1 10h2M17 10h2"/>
      </svg>`;
      L.DomEvent.disableClickPropagation(button);
      button.addEventListener("click", recenter);
      return button;
    };
    control.addTo(map);
  }

  window.LocateMap = class LocateMap {
    constructor(element, { onChange, onOnlineChange } = {}) {
      this.element = element;
      this.onChange = onChange;
      this.onOnlineChange = onOnlineChange;
      this.online = false;
      element.classList.add("locate-map", "lm-empty");
      this.map = L.map(element, {
        zoomControl: false, attributionControl: false, zoomAnimation: false,
        minZoom: 2, maxZoom: 19, trackResize: false, doubleClickZoom: false
      }).setView([0, 0], 3);
      this.layers = L.layerGroup().addTo(this.map);
      addControls(this.map, () => this.recenter());
      this.map.on("click", event => {
        if (!this.pin?.options.draggable) return;
        this.pin.setLatLng(event.latlng);
        this._changed();
      });

      const grid = L.DomUtil.create("canvas", "lm-grid", element);
      grid.setAttribute("aria-hidden", "true");
      this.notice = L.DomUtil.create("div", "lm-notice", element);
      this.notice.setAttribute("role", "status");
      const draw = () => drawGrid(this.map, grid);
      this.map.on("move resize", draw);
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", draw);
      this.observer = new ResizeObserver(() => this.resize());
      this.observer.observe(element);
      this.localize();
      draw();
    }

    localize() {
      const label = (element, text) => {
        element.title = text;
        element.setAttribute("aria-label", text);
      };
      label(this.element.querySelector(".leaflet-control-zoom-in"), t("放大", "Zoom in"));
      label(this.element.querySelector(".leaflet-control-zoom-out"), t("缩小", "Zoom out"));
      label(this.element.querySelector(".lm-recenter"), t("回到当前位置", "Center on pin"));
      const credit = this.element.querySelector(".lm-contributors");
      if (credit) credit.textContent = t("贡献者", "contributors");
      if (this.pin) {
        const title = this.pin.options.draggable
          ? t("拖动修改位置", "Drag to adjust location")
          : t("已写入位置", "Saved location");
        this.pin.options.title = title;
        label(this.pin.getElement(), title);
      }
      this._setNotice(this.noticeKey);
    }

    _setNotice(key = "") {
      this.noticeKey = key;
      this.notice.textContent = notices[key]?.() || "";
    }

    show({ position, automatic, segments = [], editable = true }) {
      if (!position) return this.clear();
      this.layers.clearLayers();
      this.element.classList.remove("lm-empty");
      // Display points either side of the date line in the same world copy.
      const nearby = ([lat, lon]) => [lat, lon + 360 * Math.round((position[1] - lon) / 360)];
      const tracks = segments.map(points => points.map(nearby));
      const original = nearby(automatic || position);
      const bounds = L.latLngBounds([position, original]);
      for (const segment of tracks) {
        for (const point of segment) bounds.extend(point);
        if (segment.length === 1) {
          L.circleMarker(segment[0], {
            radius: 3, color: "white", weight: 2, fillColor: blue, fillOpacity: 1, interactive: false
          }).addTo(this.layers);
        }
      }
      const lines = tracks.filter(points => points.length > 1);
      if (lines.length) {
        L.polyline(lines, { color: "white", weight: 7, opacity: 0.92, interactive: false }).addTo(this.layers);
        L.polyline(lines, { color: blue, weight: 3.5, interactive: false }).addTo(this.layers);
      }
      L.circleMarker(original, {
        radius: 5, color: "#334155", weight: 2, fillColor: "white", fillOpacity: 1, interactive: false
      }).addTo(this.layers);
      this.pin = L.marker(position, {
        icon: pinIcon, draggable: editable, autoPan: true
      }).on("dragend", () => this._changed()).addTo(this.layers);
      this.localize();
      this.pendingBounds = bounds;
      this.resize();
    }

    _changed() {
      const point = this.pin.getLatLng().wrap();
      this.onChange?.(point.lat, point.lng);
    }

    clear() {
      this.layers.clearLayers();
      this.pin = null;
      this.pendingBounds = null;
      this._setNotice();
      this.element.classList.add("lm-empty");
      this._removeTiles();
      this.map.setView([0, 0], 3, { animate: false });
    }

    resize() {
      if (!this.element.clientWidth || !this.element.clientHeight) {
        this._removeTiles();
        return;
      }
      this.map.invalidateSize({ animate: false });
      if (this.pendingBounds) {
        this.map.fitBounds(this.pendingBounds, {
          paddingTopLeft: [42, 54], paddingBottomRight: [56, 34], maxZoom: 17, animate: false
        });
        this.pendingBounds = null;
      }
      if (this.online && this.pin && !this.tiles) this._addTiles();
    }

    recenter() {
      if (this.pin) this.map.panTo(this.pin.getLatLng(), { duration: 0.2 });
    }

    setOnline(online) {
      if (this.online === Boolean(online)) return;
      this.online = Boolean(online);
      this._setNotice();
      if (this.online) this.resize();
      else this._removeTiles();
      this.onOnlineChange?.(this.online);
    }

    _removeTiles() {
      clearTimeout(this.loadTimer);
      clearTimeout(this.noticeTimer);
      if (!this.tiles) return;
      this.tiles.remove().off();
      this.tiles = null;
    }

    _addTiles() {
      const tiles = L.tileLayer(tileURL, {
        attribution, maxZoom: 19, updateWhenIdle: true, referrerPolicy: "strict-origin"
      });
      this.tiles = tiles;
      const offline = () => {
        if (this.tiles !== tiles) return;
        this.setOnline(false);
        this._setNotice("offline");
        clearTimeout(this.noticeTimer);
        this.noticeTimer = setTimeout(() => this._setNotice(), 5000);
      };

      const finish = () => {
        if (this.tiles !== tiles) return;
        clearTimeout(this.loadTimer);
        clearTimeout(this.noticeTimer);
        const images = [...tiles.getContainer().querySelectorAll("img.leaflet-tile")];
        const loaded = images.filter(image => image.naturalWidth).length;
        if (images.length && !loaded) return offline();
        this._setNotice(loaded < images.length ? "partial" : "");
        this.noticeTimer = setTimeout(() => this._setNotice(), 4000);
      };
      tiles.on("loading", () => {
        clearTimeout(this.loadTimer);
        clearTimeout(this.noticeTimer);
        this.noticeTimer = setTimeout(() => this._setNotice("loading"), 500);
        this.loadTimer = setTimeout(finish, 25000);
      });
      // Allow Leaflet to finish the event before a failed layer is removed.
      tiles.on("load", () => queueMicrotask(finish));
      tiles.addTo(this.map);
      this.localize();
    }
  };
})();
