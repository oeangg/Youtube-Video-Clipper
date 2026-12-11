/* Player, timeline, dan daftar segmen. Segmen hanya disimpan di memori (per video). */
"use strict";

(() => {
  const { formatTime, formatShort, parseTime, roundMs } = window.TimeUtil;
  const { SegmentStore, assignLanes, dragRange, MIN_LEN } = window.Segments;

  const DEFAULT_LEN = 10; // detik, panjang segmen baru
  const LANE_H = 30;
  const LANE_PAD = 6;
  const DRAG_THRESHOLD = 3; // px

  const ICONS = {
    play: '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l13-7.5z"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><path d="M6 4h4.5v16H6zM13.5 4H18v16h-4.5z"/></svg>',
    stop: '<svg viewBox="0 0 24 24"><path d="M6 6h12v12H6z"/></svg>',
    vol: '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 5V4L8 9zm12.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/></svg>',
    mute: '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 5V4L8 9zm15.6 3 2.1-2.1-1.4-1.4-2.1 2.1-2.1-2.1-1.4 1.4 2.1 2.1-2.1 2.1 1.4 1.4 2.1-2.1 2.1 2.1 1.4-1.4z"/></svg>',
    del: '<svg viewBox="0 0 24 24"><path d="M9 3h6l1 2h4v2H4V5h4zm-3 6h12l-1 12H7z"/></svg>',
  };

  const video = $("#player");
  const track = $("#tl-track");
  const timelineEl = $("#timeline");

  const ed = {
    ready: false,
    duration: 0,
    videoId: null,
    store: null,
    stores: new Map(), // videoId -> SegmentStore (hanya di memori)
    selectedId: null,
    preview: null, // { id, end }
    drag: null,
    rowErrors: new Map(),
    pendingSeek: 0,
    raf: 0,
    seekRaf: 0,
    seekTarget: 0,
    // Mode tanpa preview: file lokal yang tidak bisa diputar WebView2 (mis. HEVC/AVI/WMV).
    // Timeline & segmen tetap jalan memakai durasi dari ffprobe dan playhead "virtual".
    fallbackDuration: 0,
    noPreview: false,
    virtualT: 0,
  };

  const EMPTY_HTML = $("#player-empty").innerHTML;

  /** Posisi playhead (detik): dari <video>, atau virtual kalau tidak ada preview. */
  function getT() {
    return ed.noPreview ? ed.virtualT : (video.currentTime || 0);
  }

  function setT(t) {
    if (ed.noPreview) ed.virtualT = t;
    else video.currentTime = t;
  }

  // ------------------------------------------------------------ media

  /**
   * Buka file media di player.
   * label: teks sumber (default "<quality>p" / "Audio"); duration: durasi dari ffprobe (file lokal),
   * dipakai untuk mode tanpa preview kalau WebView2 tidak bisa memutar filenya.
   */
  async function loadMedia({ path, videoId, title, quality, kind, thumbnail, label, duration }) {
    let res;
    try {
      res = await window.pywebview.api.get_media_url(path);
    } catch (err) {
      res = { ok: false, message: `Gagal menghubungi backend: ${err}` };
    }
    if (!res.ok) {
      showToast(res.message, "err");
      log(res.message, "err");
      return;
    }
    stopPreview();
    const sameVideo = ed.videoId === videoId && ed.ready;
    ed.pendingSeek = sameVideo ? getT() : 0;
    ed.ready = false;
    ed.videoId = videoId;
    ed.title = title || "";
    ed.fallbackDuration = duration || 0;
    setNoPreview(false);
    setControlsEnabled(false);

    video.poster = kind === "audio" ? (thumbnail || "") : "";
    video.src = res.url;
    video.load();
    $("#player-empty").classList.add("hidden");
    const sourceLabel = label || (kind === "audio" ? "Audio" : `${quality}p`);
    $("#player-source").textContent = `${sourceLabel} · ${title || ""}`;
    $("#player-source").title = path;
  }

  function setNoPreview(on) {
    ed.noPreview = on;
    timelineEl.classList.toggle("no-preview", on);
    const empty = $("#player-empty");
    empty.classList.toggle("no-preview", on);
    empty.innerHTML = on
      ? "<div>Preview tidak tersedia: format/codec file ini tidak bisa diputar di aplikasi.<br />"
        + "Segmen tetap bisa dibuat — klik timeline untuk memindah playhead, atau ketik waktu start/end.<br />"
        + "Hasil potong tetap normal. Untuk potongan yang pas, pakai mode <b>Akurat</b>.</div>"
      : EMPTY_HTML;
  }

  /** Siapkan store segmen + timeline untuk durasi yang diketahui. */
  function setupTimeline(duration) {
    ed.duration = roundMs(duration || 0);
    let store = ed.stores.get(ed.videoId);
    if (!store) {
      store = new SegmentStore(ed.duration);
      ed.stores.set(ed.videoId, store);
    } else {
      store.setDuration(ed.duration);
    }
    ed.store = store;
    if (store.persist === undefined) restoreSaved(ed.videoId, store);
    if (ed.selectedId != null && !store.get(ed.selectedId)) ed.selectedId = null;
    ed.rowErrors.clear();
    ed.ready = true;
    if (ed.pendingSeek) setT(Math.min(ed.pendingSeek, ed.duration));
    $("#time-total").textContent = formatTime(ed.duration);
    setControlsEnabled(true);
    renderRuler();
    renderAll();
    updateTime();
  }

  video.addEventListener("loadedmetadata", () => {
    if (ed.noPreview) return;
    setupTimeline(video.duration);
    layoutCrop();
    log(`Siap diputar (durasi ${formatTime(ed.duration)}).`, "ok");
  });

  /** File lokal yang tidak bisa diputar: lanjut tanpa preview memakai durasi dari ffprobe. */
  function enterNoPreview() {
    const keepT = ed.ready ? getT() : ed.pendingSeek;
    stopPreview();
    setNoPreview(true);
    ed.virtualT = 0;
    ed.pendingSeek = keepT;
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
    $("#player-empty").classList.remove("hidden");
    setupTimeline(ed.fallbackDuration);
    layoutCrop();
    updatePlayIcon();
    log(`File tidak bisa di-preview; mode tanpa preview (durasi ${formatTime(ed.duration)}).`, "err");
  }

  video.addEventListener("error", () => {
    if (!video.src || ed.noPreview) return;
    if (ed.fallbackDuration) {
      showToast("Preview tidak tersedia untuk format ini, tapi file tetap bisa dipotong.", "err");
      enterNoPreview();
      return;
    }
    const msg = "File tidak bisa diputar di preview. Coba download ulang atau pilih kualitas lain.";
    showToast(msg, "err");
    log(`${msg} (kode ${video.error?.code ?? "?"})`, "err");
  });

  function setControlsEnabled(on) {
    for (const id of ["#btn-back", "#btn-fwd", "#btn-set-start", "#btn-set-end", "#btn-add-segment", "#btn-import"]) {
      $(id).disabled = !on;
    }
    for (const id of ["#btn-play", "#playback-rate", "#btn-mute"]) {
      $(id).disabled = !on || ed.noPreview;
    }
    timelineEl.classList.toggle("disabled", !on);
  }

  // ------------------------------------------------------------ bingkai crop 9:16

  const wrapEl = video.parentElement;
  const crop = { mode: null, x: 0.5, onChange: null, drag: null };

  /** mode: null | "crop" | "blur". onChange(x, final) dipanggil saat bingkai digeser. */
  function setCropOverlay({ mode = null, x = 0.5, onChange = null } = {}) {
    crop.mode = mode;
    crop.x = Math.min(1, Math.max(0, Number(x) || 0));
    crop.onChange = onChange;
    layoutCrop();
  }

  /** Area tampilan video sebenarnya di dalam player (object-fit: contain). */
  function videoRect() {
    const W = wrapEl.clientWidth, H = wrapEl.clientHeight;
    const vw = video.videoWidth, vh = video.videoHeight;
    if (!vw || !vh || !W || !H) return null;
    const va = vw / vh;
    if (W / H > va) {
      const w = H * va;
      return { left: (W - w) / 2, top: 0, w, h: H, va };
    }
    const h = W / va;
    return { left: 0, top: (H - h) / 2, w: W, h, va };
  }

  function cropBoxRect(r) {
    if (r.va > 9 / 16) {
      const bw = r.h * 9 / 16;
      return { left: r.left + (r.w - bw) * crop.x, top: r.top, w: bw, h: r.h, free: r.w - bw };
    }
    const bh = r.w * 16 / 9;
    return { left: r.left, top: r.top + (r.h - bh) / 2, w: r.w, h: bh, free: 0 };
  }

  function layoutCrop() {
    const canShow = ed.ready && !ed.noPreview && video.videoWidth > 0;
    $("#crop-badge").hidden = !(canShow && crop.mode === "blur");
    const overlay = $("#crop-overlay");
    const r = canShow && crop.mode === "crop" ? videoRect() : null;
    overlay.hidden = !r;
    if (!r) return;
    const b = cropBoxRect(r);
    const box = $("#crop-box");
    box.style.left = `${b.left}px`;
    box.style.top = `${b.top}px`;
    box.style.width = `${b.w}px`;
    box.style.height = `${b.h}px`;
    box.style.cursor = b.free > 0 ? "" : "default";
  }

  const cropBox = $("#crop-box");
  cropBox.addEventListener("pointerdown", (e) => {
    const r = videoRect();
    if (!r || e.button !== 0) return;
    const b = cropBoxRect(r);
    if (b.free <= 0) return;
    e.preventDefault();
    try { cropBox.setPointerCapture(e.pointerId); } catch { /* abaikan */ }
    crop.drag = { x0: e.clientX, left0: b.left, r, free: b.free };
    cropBox.classList.add("dragging");
  });
  cropBox.addEventListener("pointermove", (e) => {
    const d = crop.drag;
    if (!d) return;
    const left = Math.min(d.r.left + d.free, Math.max(d.r.left, d.left0 + e.clientX - d.x0));
    crop.x = Math.round(((left - d.r.left) / d.free) * 1000) / 1000;
    layoutCrop();
    crop.onChange?.(crop.x, false);
  });
  function endCropDrag() {
    if (!crop.drag) return;
    crop.drag = null;
    cropBox.classList.remove("dragging");
    crop.onChange?.(crop.x, true);
  }
  cropBox.addEventListener("pointerup", endCropDrag);
  cropBox.addEventListener("pointercancel", endCropDrag);
  new ResizeObserver(layoutCrop).observe(wrapEl);

  // ------------------------------------------------------------ segmen tersimpan (per video)

  const saveTimers = new Map(); // key -> timeout

  /** Ambil segmen tersimpan dari backend lalu masukkan ke store (sekali per video per sesi). */
  async function restoreSaved(key, store) {
    store.persist = false; // jangan simpan daftar kosong sebelum hasil pulihan datang
    let res;
    try {
      res = await window.pywebview.api.get_segments(key);
    } catch (err) {
      res = { ok: false, message: String(err) };
    }
    const added = res.ok ? store.restore(res.segments) : 0;
    store.persist = true;
    if (!res.ok) log(`Segmen tersimpan tidak bisa dimuat: ${res.message}`, "err");
    if (added) {
      if (ed.store === store) renderAll();
      log(`${added} segmen tersimpan dipulihkan.`, "ok");
      showToast(`${added} segmen dari sesi sebelumnya dipulihkan.`, "ok");
    } else if (store.items.length) {
      scheduleSave(); // segmen sudah dibuat sebelum pulihan selesai
    }
  }

  /** Simpan segmen video yang sedang dibuka (digabung per 400 ms). */
  function scheduleSave() {
    const store = ed.store;
    const key = ed.videoId;
    if (!store || !key || !store.persist) return;
    const title = ed.title;
    clearTimeout(saveTimers.get(key));
    saveTimers.set(key, setTimeout(async () => {
      saveTimers.delete(key);
      try {
        const res = await window.pywebview.api.save_segments(key, store.toJSON(), title);
        if (!res.ok) log(`Gagal menyimpan segmen: ${res.message}`, "err");
      } catch (err) {
        log(`Gagal menyimpan segmen: ${err}`, "err");
      }
    }, 400));
  }

  // ------------------------------------------------------------ playback

  function togglePlay() {
    if (!ed.ready || ed.noPreview) return;
    if (video.paused || video.ended) {
      if (video.ended || video.currentTime >= ed.duration) video.currentTime = 0;
      video.play().catch((err) => log(`Gagal memutar: ${err}`, "err"));
    } else {
      video.pause();
    }
  }

  function seekTo(t, { keepPreview = false } = {}) {
    if (!ed.ready) return;
    if (!keepPreview) stopPreview();
    setT(Math.min(ed.duration, Math.max(0, t)));
    updateTime();
  }

  function seekBy(delta) {
    seekTo(roundMs(getT() + delta));
  }

  /** Seek yang digabung per frame (dipakai saat drag supaya tidak membanjiri decoder). */
  function scheduleSeek(t) {
    ed.seekTarget = t;
    if (ed.seekRaf) return;
    ed.seekRaf = requestAnimationFrame(() => {
      ed.seekRaf = 0;
      setT(ed.seekTarget);
      updateTime();
    });
  }

  function updateTime() {
    const t = getT();
    $("#time-current").textContent = formatTime(t);
    const pct = ed.duration ? (t / ed.duration) * 100 : 0;
    $("#tl-playhead").style.left = `${Math.min(100, Math.max(0, pct))}%`;
  }

  function tick() {
    updateTime();
    checkPreview();
    ed.raf = video.paused ? 0 : requestAnimationFrame(tick);
  }

  function updatePlayIcon() {
    $("#btn-play").innerHTML = video.paused ? ICONS.play : ICONS.pause;
  }

  function updateMuteIcon() {
    $("#btn-mute").innerHTML = video.muted ? ICONS.mute : ICONS.vol;
  }

  video.addEventListener("play", () => {
    updatePlayIcon();
    if (!ed.raf) ed.raf = requestAnimationFrame(tick);
  });
  video.addEventListener("pause", () => {
    updatePlayIcon();
    updateTime();
    if (ed.preview && video.currentTime < ed.preview.end - 0.05) stopPreview(); // dijeda manual
  });
  video.addEventListener("seeked", updateTime);
  video.addEventListener("timeupdate", () => { if (video.paused) updateTime(); });
  video.addEventListener("ended", updatePlayIcon);

  $("#btn-play").addEventListener("click", togglePlay);
  $("#btn-back").addEventListener("click", () => seekBy(-1));
  $("#btn-fwd").addEventListener("click", () => seekBy(1));
  $("#btn-mute").addEventListener("click", () => { video.muted = !video.muted; updateMuteIcon(); });
  $("#playback-rate").addEventListener("change", (e) => { video.playbackRate = Number(e.target.value); });
  updatePlayIcon();
  updateMuteIcon();

  // ------------------------------------------------------------ preview segmen

  function startPreview(id) {
    const seg = ed.store.get(id);
    if (!seg || ed.noPreview) return;
    ed.preview = { id, end: seg.end };
    select(id);
    video.currentTime = seg.start;
    video.play().catch((err) => log(`Gagal memutar: ${err}`, "err"));
    updatePreviewButtons();
  }

  function stopPreview() {
    if (!ed.preview) return;
    ed.preview = null;
    updatePreviewButtons();
  }

  function checkPreview() {
    if (ed.preview && video.currentTime >= ed.preview.end - 0.005) {
      const end = ed.preview.end;
      ed.preview = null;
      video.pause();
      video.currentTime = end;
      updatePreviewButtons();
      updateTime();
    }
  }

  function updatePreviewButtons() {
    for (const btn of document.querySelectorAll(".seg-preview")) {
      const playing = ed.preview?.id === Number(btn.dataset.id);
      btn.classList.toggle("playing", playing);
      btn.innerHTML = playing ? ICONS.stop : ICONS.play;
      btn.title = playing ? "Hentikan preview" : "Putar segmen ini";
    }
  }

  // ------------------------------------------------------------ segmen: aksi

  function currentT() {
    return roundMs(getT());
  }

  function addSegmentAt(start, end) {
    const res = ed.store.add({ start, end });
    if (!res.ok) {
      showToast(res.error, "err");
      return null;
    }
    ed.selectedId = res.segment.id;
    renderAll();
    log(`${res.segment.name}: ${formatTime(res.segment.start)} – ${formatTime(res.segment.end)}`);
    return res.segment;
  }

  function addSegment() {
    if (!ed.ready) return;
    let start = currentT();
    let end = Math.min(start + DEFAULT_LEN, ed.duration);
    if (end - start < MIN_LEN) {
      start = Math.max(0, ed.duration - DEFAULT_LEN);
      end = ed.duration;
    }
    addSegmentAt(start, end);
  }

  function setStartHere() {
    if (!ed.ready) return;
    const t = currentT();
    if (ed.selectedId != null && ed.store.get(ed.selectedId)) {
      applyUpdate(ed.selectedId, { start: t }, true);
    } else {
      if (ed.duration - t < MIN_LEN) return showToast("Playhead terlalu dekat dengan akhir video.", "err");
      addSegmentAt(t, Math.min(t + DEFAULT_LEN, ed.duration));
    }
  }

  function setEndHere() {
    if (!ed.ready) return;
    const t = currentT();
    if (ed.selectedId != null && ed.store.get(ed.selectedId)) {
      applyUpdate(ed.selectedId, { end: t }, true);
    } else {
      if (t < MIN_LEN) return showToast("Playhead terlalu dekat dengan awal video.", "err");
      addSegmentAt(Math.max(0, t - DEFAULT_LEN), t);
    }
  }

  /** Update segmen + render. Return true kalau valid. */
  function applyUpdate(id, patch, toastOnError = false) {
    const res = ed.store.update(id, patch);
    if (!res.ok) {
      ed.rowErrors.set(id, res.error);
      if (toastOnError) showToast(res.error, "err");
      updateRows();
      return false;
    }
    ed.rowErrors.delete(id);
    if (ed.preview?.id === id) ed.preview.end = res.segment.end;
    renderTimeline();
    updateRows();
    return true;
  }

  function removeSegment(id) {
    const seg = ed.store.get(id);
    if (!seg) return;
    if (ed.preview?.id === id) stopPreview();
    ed.store.remove(id);
    ed.rowErrors.delete(id);
    if (ed.selectedId === id) ed.selectedId = null;
    renderAll();
    log(`${seg.name} dihapus.`);
  }

  function select(id) {
    ed.selectedId = id;
    for (const el of document.querySelectorAll(".seg-row, .tl-seg")) {
      el.classList.toggle("selected", Number(el.dataset.id) === id);
    }
  }

  $("#btn-add-segment").addEventListener("click", addSegment);
  $("#btn-set-start").addEventListener("click", setStartHere);
  $("#btn-set-end").addEventListener("click", setEndHere);

  // ------------------------------------------------------------ render

  function renderAll() {
    renderTimeline();
    renderList();
  }

  function pickTickInterval(duration, widthPx) {
    const steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
    const target = duration / Math.max(1, widthPx / 90);
    return steps.find((s) => s >= target) || 3600;
  }

  function renderRuler() {
    const ruler = $("#tl-ruler");
    ruler.replaceChildren();
    if (!ed.duration) return;
    const step = pickTickInterval(ed.duration, track.clientWidth);
    const showHours = ed.duration >= 3600;
    const frag = document.createDocumentFragment();
    for (let t = 0; t <= ed.duration + 1e-6; t += step) {
      const major = document.createElement("div");
      major.className = "tl-tick";
      major.style.left = `${(t / ed.duration) * 100}%`;
      const label = document.createElement("span");
      label.textContent = step < 1 ? formatTime(t).slice(3, 10) : formatShort(t, showHours);
      major.append(label);
      frag.append(major);
      const mid = t + step / 2;
      if (mid < ed.duration) {
        const minor = document.createElement("div");
        minor.className = "tl-tick minor";
        minor.style.left = `${(mid / ed.duration) * 100}%`;
        frag.append(minor);
      }
    }
    ruler.append(frag);
  }

  function renderTimeline() {
    const lanesEl = $("#tl-lanes");
    lanesEl.replaceChildren();
    if (!ed.store) return;
    const segs = ed.store.list();
    const overlaps = ed.store.overlaps();
    const { lanes, count } = assignLanes(segs);
    lanesEl.style.height = `${count * LANE_H + LANE_PAD * 2 - (LANE_H - 26)}px`;
    for (const s of segs) {
      const el = document.createElement("div");
      el.className = "tl-seg" + (s.id === ed.selectedId ? " selected" : "") + (overlaps.has(s.id) ? " overlap" : "");
      el.dataset.id = s.id;
      el.style.setProperty("--seg", s.color);
      el.style.left = `${(s.start / ed.duration) * 100}%`;
      el.style.width = `${((s.end - s.start) / ed.duration) * 100}%`;
      el.style.top = `${LANE_PAD + lanes.get(s.id) * LANE_H}px`;
      el.title = `${s.name}\n${formatTime(s.start)} – ${formatTime(s.end)} (${formatTime(s.end - s.start)})`;
      const hl = document.createElement("div");
      hl.className = "tl-handle l";
      hl.title = "Seret untuk ubah start";
      const hr = document.createElement("div");
      hr.className = "tl-handle r";
      hr.title = "Seret untuk ubah end";
      const label = document.createElement("div");
      label.className = "tl-label";
      label.textContent = s.name;
      el.append(hl, label, hr);
      lanesEl.append(el);
    }
  }

  function makeInput(cls, value, field, extra = {}) {
    const input = document.createElement("input");
    input.type = "text";
    input.className = `input ${cls}`;
    input.value = value;
    input.dataset.field = field;
    input.spellcheck = false;
    Object.assign(input, extra);
    return input;
  }

  function makeIconBtn(cls, html, title) {
    const b = document.createElement("button");
    b.className = `icon-btn ${cls}`;
    b.innerHTML = html;
    b.title = title;
    return b;
  }

  function renderList() {
    const list = $("#segment-list");
    list.replaceChildren();
    const segs = ed.store ? ed.store.list() : [];
    $("#segments-empty").hidden = segs.length > 0;
    $("#seg-head").hidden = segs.length === 0;
    for (const s of segs) {
      const row = document.createElement("div");
      row.className = "seg-row" + (s.id === ed.selectedId ? " selected" : "");
      row.dataset.id = s.id;
      row.style.setProperty("--seg", s.color);

      const color = document.createElement("span");
      color.className = "seg-color";
      const name = makeInput("seg-name", s.name, "name", { maxLength: 80, title: "Nama segmen" });
      const start = makeInput("seg-time", formatTime(s.start), "start", { title: "Start (hh:mm:ss.mmm)" });
      const end = makeInput("seg-time", formatTime(s.end), "end", { title: "End (hh:mm:ss.mmm)" });
      const dur = document.createElement("span");
      dur.className = "seg-dur";

      const actions = document.createElement("div");
      actions.className = "seg-actions";
      const prev = makeIconBtn("seg-preview", ICONS.play, "Putar segmen ini");
      prev.dataset.id = s.id;
      const del = makeIconBtn("seg-delete danger", ICONS.del, "Hapus segmen");
      actions.append(prev, del);

      const msg = document.createElement("div");
      msg.className = "seg-msg";

      row.append(color, name, start, end, dur, actions, msg);
      list.append(row);
    }
    updateRows();
    updatePreviewButtons();
  }

  /** Perbarui nilai baris tanpa membangun ulang (supaya input yang sedang diketik tidak hilang). */
  function updateRows() {
    if (!ed.store) return;
    const segs = ed.store.list();
    const overlaps = ed.store.overlaps();
    const byId = new Map(segs.map((s) => [s.id, s]));
    for (const row of document.querySelectorAll(".seg-row")) {
      const s = byId.get(Number(row.dataset.id));
      if (!s) continue;
      for (const input of row.querySelectorAll("input")) {
        if (input === document.activeElement) continue;
        const f = input.dataset.field;
        input.value = f === "name" ? s.name : formatTime(s[f]);
        input.classList.remove("invalid");
      }
      row.querySelector(".seg-dur").textContent = formatTime(s.end - s.start);
      const msg = row.querySelector(".seg-msg");
      const err = ed.rowErrors.get(s.id);
      if (err) {
        msg.className = "seg-msg err";
        msg.textContent = `✕ ${err}`;
      } else if (overlaps.has(s.id)) {
        const names = overlaps.get(s.id).map((id) => byId.get(id)?.name).filter(Boolean);
        msg.className = "seg-msg warn";
        msg.textContent = `⚠ Tumpang tindih dengan ${names.join(", ")}`;
      } else {
        msg.className = "seg-msg";
        msg.textContent = "";
      }
    }
    updateSummary(segs, overlaps);
  }

  function updateSummary(segs, overlaps) {
    const total = segs.reduce((acc, s) => acc + (s.end - s.start), 0);
    $("#segments-summary").textContent = segs.length
      ? `${segs.length} segmen · total ${formatTime(total)}`
      : "";
    document.dispatchEvent(new CustomEvent("segmentschange", { detail: { count: segs.length } }));
    scheduleSave();
    const warn = $("#segment-warning");
    if (overlaps.size) {
      warn.textContent = `⚠ Ada ${overlaps.size} segmen yang tumpang tindih. Boleh saja, tapi bagian yang sama akan muncul di lebih dari satu klip.`;
      warn.hidden = false;
    } else {
      warn.hidden = true;
    }
  }

  // ------------------------------------------------------------ daftar segmen: event

  const listEl = $("#segment-list");

  listEl.addEventListener("click", (e) => {
    const row = e.target.closest(".seg-row");
    if (!row) return;
    const id = Number(row.dataset.id);
    if (e.target.closest(".seg-preview")) {
      if (ed.preview?.id === id) {
        video.pause();
        stopPreview();
      } else {
        startPreview(id);
      }
    } else if (e.target.closest(".seg-delete")) {
      removeSegment(id);
    } else if (!e.target.closest("input")) {
      select(id);
      seekTo(ed.store.get(id).start);
    }
  });

  listEl.addEventListener("focusin", (e) => {
    const row = e.target.closest(".seg-row");
    if (row && e.target.matches("input")) select(Number(row.dataset.id));
  });

  listEl.addEventListener("keydown", (e) => {
    if (!e.target.matches("input")) return;
    if (e.key === "Enter") {
      e.target.blur();
    } else if (e.key === "Escape") {
      e.target.dataset.revert = "1";
      e.target.blur();
    }
  });

  listEl.addEventListener("focusout", (e) => {
    const input = e.target;
    if (!input.matches("input")) return;
    const id = Number(input.closest(".seg-row").dataset.id);
    const seg = ed.store.get(id);
    if (!seg) return;
    const field = input.dataset.field;
    const original = field === "name" ? seg.name : formatTime(seg[field]);
    if (input.dataset.revert) {
      delete input.dataset.revert;
      ed.rowErrors.delete(id);
      input.value = original;
      updateRows();
      return;
    }
    if (input.value === original) return;

    let value = input.value;
    if (field !== "name") {
      value = parseTime(input.value);
      if (value == null) {
        ed.rowErrors.set(id, "Format waktu tidak valid. Contoh: 00:01:23.500, 1:23.5, atau 83.5");
        input.value = original;
        updateRows();
        return;
      }
    }
    if (!applyUpdate(id, { [field]: value })) input.value = original;
  });

  // ------------------------------------------------------------ timeline: pointer

  function timeFromX(clientX) {
    const rect = track.getBoundingClientRect();
    const frac = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    return roundMs(frac * ed.duration);
  }

  track.addEventListener("pointerdown", (e) => {
    if (!ed.ready || e.button !== 0) return;
    e.preventDefault();
    try { track.setPointerCapture(e.pointerId); } catch { /* pointer sudah tidak aktif */ }
    const segEl = e.target.closest(".tl-seg");
    if (segEl) {
      const id = Number(segEl.dataset.id);
      const seg = ed.store.get(id);
      const handle = e.target.closest(".tl-handle");
      const mode = handle ? (handle.classList.contains("l") ? "start" : "end") : "move";
      select(id);
      ed.drag = { mode, id, orig: { start: seg.start, end: seg.end }, t0: timeFromX(e.clientX), x0: e.clientX, moved: false };
      timelineEl.classList.toggle("resizing", mode !== "move");
    } else {
      ed.drag = { mode: "scrub" };
      seekTo(timeFromX(e.clientX));
    }
    timelineEl.classList.add("dragging");
  });

  track.addEventListener("pointermove", (e) => {
    const d = ed.drag;
    if (!d) return;
    if (d.mode === "scrub") {
      stopPreview();
      scheduleSeek(timeFromX(e.clientX));
      return;
    }
    if (!d.moved && Math.abs(e.clientX - d.x0) < DRAG_THRESHOLD) return;
    d.moved = true;
    const t = timeFromX(e.clientX);
    const r = d.mode === "move"
      ? dragRange(d.orig, "move", t - d.t0, ed.duration)
      : dragRange(d.orig, d.mode, t, ed.duration);
    applyUpdate(d.id, r);
    // Tampilkan frame di tepi yang sedang diseret (hanya saat pause, supaya tidak mengganggu playback).
    if (video.paused) scheduleSeek(d.mode === "end" ? r.end : r.start);
  });

  function endDrag() {
    const d = ed.drag;
    if (!d) return;
    ed.drag = null;
    timelineEl.classList.remove("dragging", "resizing");
    if (d.mode !== "scrub" && !d.moved) {
      seekTo(d.orig.start); // klik biasa pada segmen = loncat ke start-nya
    } else if (d.mode !== "scrub") {
      const s = ed.store.get(d.id);
      if (s) log(`${s.name}: ${formatTime(s.start)} – ${formatTime(s.end)}`);
    }
  }
  track.addEventListener("pointerup", endDrag);
  track.addEventListener("pointercancel", endDrag);

  new ResizeObserver(() => renderRuler()).observe(track);

  // ------------------------------------------------------------ keyboard

  function isTypingTarget(el) {
    if (!el) return false;
    if (el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
    if (el.tagName === "INPUT") return !["radio", "checkbox", "button", "range"].includes(el.type);
    return false;
  }

  document.addEventListener("keydown", (e) => {
    if (isTypingTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey || !ed.ready) return;
    if (document.body.classList.contains("modal-open")) return;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    switch (key) {
      case " ":
        togglePlay();
        break;
      case "ArrowLeft":
        seekBy(e.shiftKey ? -0.1 : -1);
        break;
      case "ArrowRight":
        seekBy(e.shiftKey ? 0.1 : 1);
        break;
      case "i":
        setStartHere();
        break;
      case "o":
        setEndHere();
        break;
      case "Escape":
        select(null);
        break;
      default:
        return;
    }
    e.preventDefault();
  });

  // Cegah spasi "mengklik" tombol yang sedang fokus (spasi = play/pause).
  document.addEventListener("keyup", (e) => {
    if (e.key === " " && e.target.tagName === "BUTTON" && ed.ready) e.preventDefault();
  });

  function unload() {
    stopPreview();
    video.pause();
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load(); // putuskan koneksi ke server preview
    ed.ready = false;
    ed.videoId = null;
    ed.store = null;
    ed.duration = 0;
    ed.selectedId = null;
    ed.fallbackDuration = 0;
    setNoPreview(false);
    setControlsEnabled(false);
    $("#player-empty").classList.remove("hidden");
    $("#player-source").textContent = "";
    $("#time-current").textContent = formatTime(0);
    $("#time-total").textContent = formatTime(0);
    renderRuler();
    renderAll();
    updateSummary([], new Map());
    updateTime();
    layoutCrop();
  }

  // ------------------------------------------------------------ API untuk app.js

  window.Editor = {
    loadMedia,
    unload,
    setCropOverlay,
    /** Tambah banyak segmen sekaligus ([{start, end, name|null}]); return jumlah yang berhasil. */
    addSegments(list) {
      if (!ed.store) return 0;
      let added = 0;
      let last = null;
      for (const s of list) {
        const res = ed.store.add({ start: s.start, end: s.end, name: s.name ?? undefined });
        if (res.ok) {
          added++;
          last = res.segment;
        }
      }
      if (last) ed.selectedId = last.id;
      renderAll();
      return added;
    },
    get ready() { return ed.ready; },
    get videoId() { return ed.videoId; },
    /** Segmen video yang sedang dibuka (salinan). */
    segments: () => (ed.store ? ed.store.list() : []),
    get duration() { return ed.duration; },
  };
})();
