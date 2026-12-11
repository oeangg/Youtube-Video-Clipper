"use strict";

const $ = (sel) => document.querySelector(sel);

function log(msg, cls = "") {
  const el = document.createElement("div");
  if (cls) el.className = cls;
  const t = new Date().toLocaleTimeString("id-ID", { hour12: false });
  el.textContent = `[${t}] ${msg}`;
  $("#log").prepend(el);
}

// ---------- Kunci aksi (cegah dobel klik) ----------

/** Nama aksi async yang sedang berjalan; tombolnya dikunci lewat updateBusyUI(). */
const pending = new Set();

async function guarded(name, fn) {
  if (pending.has(name)) return undefined;
  pending.add(name);
  updateBusyUI();
  try {
    return await fn();
  } finally {
    pending.delete(name);
    updateBusyUI();
  }
}

// ---------- Error JS ikut dicatat ke file log ----------

function reportClientError(message) {
  try {
    window.pywebview?.api?.log_client_error(String(message).slice(0, 2000));
  } catch { /* abaikan */ }
}
window.addEventListener("error", (e) => reportClientError(`${e.message} @ ${e.filename}:${e.lineno}:${e.colno}`));
window.addEventListener("unhandledrejection", (e) => reportClientError(`Promise: ${e.reason?.stack || e.reason}`));

let toastTimer = 0;
function showToast(message, kind = "") {
  const el = $("#toast");
  el.textContent = message;
  el.className = "toast show" + (kind ? " " + kind : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = "toast" + (kind ? " " + kind : ""); }, 3200);
}

function setBridgeStatus(state, label) {
  const el = $("#bridge-status");
  el.classList.remove("ok", "err");
  if (state) el.classList.add(state);
  el.querySelector(".label").textContent = label;
}

async function testBridge() {
  try {
    const res = await window.pywebview.api.ping();
    setBridgeStatus("ok", `Terhubung · v${res.version}`);
    log(`ping → ${res.message} (Python ${res.python}, ${res.platform})`, "ok");
  } catch (err) {
    setBridgeStatus("err", "Backend error");
    log(`ping gagal: ${err}`, "err");
  }
}

// ---------- Status binary (footer) ----------

function setFooterMsg(text, cls = "") {
  const el = $("#footer-msg");
  el.className = "footer-msg" + (cls ? " " + cls : "");
  el.textContent = text;
  el.title = text;
}

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function showBanner(message) {
  const banner = $("#bin-banner");
  if (!message) {
    banner.classList.add("hidden");
    return;
  }
  // `teks` di antara backtick ditampilkan sebagai kode.
  $("#bin-banner-text").innerHTML = escapeHtml(message).replace(/`([^`]+)`/g, "<code>$1</code>");
  banner.classList.remove("hidden");
}

function renderBinaries(status) {
  for (const el of document.querySelectorAll("#bin-list .bin")) {
    const info = status.binaries?.[el.dataset.name];
    const ver = el.querySelector(".ver");
    el.classList.remove("ok", "err");
    if (!info) continue;
    if (info.version) {
      el.classList.add("ok");
      ver.textContent = info.version;
      el.title = info.path;
    } else {
      el.classList.add("err");
      ver.textContent = info.error || "error";
      el.title = info.path || "Tidak ditemukan";
    }
  }
}

let binaryStatus = null;

function refreshBinaries() {
  return guarded("binaries", refreshBinariesNow);
}

async function refreshBinariesNow() {
  setFooterMsg("Memeriksa binary…");
  try {
    const st = await window.pywebview.api.get_binary_status();
    if (!st.ok) {
      showBanner(st.message);
      setFooterMsg("Gagal memeriksa binary", "err");
      return;
    }
    binaryStatus = st;
    renderBinaries(st);
    showBanner(st.message);
    setFooterMsg(st.message ? "Ada binary bermasalah" : "", st.message ? "err" : "");
    for (const [name, info] of Object.entries(st.binaries)) {
      if (info.version) log(`${name} ${info.version}`);
      else log(`${name}: ${info.error}`, "err");
    }
  } catch (err) {
    showBanner(`Gagal memeriksa binary: ${err}`);
    setFooterMsg("Gagal memeriksa binary", "err");
  }
}

async function updateYtdlp() {
  setFooterMsg("Mengecek update yt-dlp…");
  try {
    const res = await window.pywebview.api.update_ytdlp();
    setFooterMsg(res.message, res.ok ? "ok" : "err");
    log(res.message, res.ok ? "ok" : "err");
    if (res.version) {
      const el = document.querySelector('#bin-list .bin[data-name="yt-dlp"]');
      el.classList.remove("err");
      el.classList.add("ok");
      el.querySelector(".ver").textContent = res.version;
    }
  } catch (err) {
    setFooterMsg(`Update gagal: ${err}`, "err");
  }
}

$("#btn-update-ytdlp").addEventListener("click", () => guarded("updateYtdlp", updateYtdlp));
$("#btn-recheck").addEventListener("click", refreshBinaries);

function onBridgeReady() {
  testBridge();
  window.pywebview.api.get_about().then((a) => {
    if (a?.ok) $("#footer-copyright").textContent = a.copyright;
  }).catch(() => {});
  loadSettings();
  refreshCacheInfo();
  refreshBinaries();
}

// ---------- Event dari Python (window.evaluate_js) ----------

const eventHandlers = {};
window.__onPyEvent = (event) => {
  const handler = eventHandlers[event?.type];
  if (handler) {
    try { handler(event); } catch (err) { console.error(err); reportClientError(err?.stack || err); }
  } else {
    console.warn("Event tanpa handler:", event);
  }
};

// ---------- Ambil info video ----------

const state = {
  infoRequestId: null,
  info: null,
  quality: null,
};

function formatBytes(n) {
  if (!n) return "";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `~${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
}

function setInfoState(s) {
  $("#video-info").dataset.state = s;
  if (s !== "loaded") setInfoCompact(false);
}

/** Lipat kartu sumber jadi ringkasan setelah video siap, supaya sidebar tidak panjang. */
function setInfoCompact(on) {
  $("#card-info").classList.toggle("compact", on);
  $("#btn-info-toggle").hidden = !on;
}

$("#btn-info-toggle").addEventListener("click", () => setInfoCompact(false));

function setFetchBusy(busy) {
  const btn = $("#btn-fetch");
  btn.disabled = busy;
  btn.innerHTML = busy ? '<span class="spinner"></span>Mengambil…' : "Ambil Info";
}

function showInfoError(message) {
  state.info = null;
  setInfoState("error");
  $("#info-title").textContent = "Gagal mengambil info";
  $("#info-error").textContent = message;
  $("#info-duration").textContent = "";
  $("#quality-section").hidden = true;
  $("#btn-download").disabled = true;
  log(message, "err");
}

function renderInfo(info) {
  state.info = info;
  setInfoState("loaded");
  $("#info-title").textContent = info.title;
  $("#info-title").title = info.title;
  $("#info-channel").textContent = info.channel || "";
  $("#info-duration").textContent = info.durationText || "";
  const img = $("#info-thumb-img");
  img.onerror = () => { img.style.display = "none"; };
  img.style.display = "";
  img.src = info.thumbnail || "";
  setInfoCompact(false);
  renderQualities(info.qualities, info.defaultQuality);
  log(`Info: ${info.title} (${info.durationText}, maks ${info.maxHeight ?? "-"}p)`, "ok");
}

function renderQualities(qualities, defaultId) {
  const box = $("#quality-options");
  box.replaceChildren();
  for (const q of qualities) {
    const label = document.createElement("label");
    label.className = "q-option" + (q.enabled ? "" : " disabled");

    const input = document.createElement("input");
    input.type = "radio";
    input.name = "quality";
    input.value = q.id;
    input.disabled = !q.enabled;
    input.checked = q.id === defaultId;
    input.addEventListener("change", () => { state.quality = q.id; });

    const card = document.createElement("span");
    card.className = "q-card";

    const title = document.createElement("span");
    title.className = "q-title";
    const radio = document.createElement("span");
    radio.className = "q-radio";
    title.append(radio, document.createTextNode(q.label));

    const meta = document.createElement("span");
    meta.className = "q-meta";
    const parts = [];
    if (q.kind === "video" && q.height) parts.push(q.height === Number(q.id) ? "MP4" : `MP4 · ${q.height}p`);
    if (q.kind === "audio") parts.push(q.id === "mp3" ? "192 kbps" : "AAC");
    const size = formatBytes(q.sizeBytes);
    if (size) parts.push(size);
    meta.textContent = parts.join(" · ") || " ";

    card.append(title, meta);
    if (q.note) {
      const note = document.createElement("span");
      note.className = "q-note";
      note.textContent = q.note;
      card.append(note);
    }
    label.append(input, card);
    box.append(label);
  }
  state.quality = defaultId;
  $("#quality-section").hidden = false;
  updateBusyUI();
}

eventHandlers.info = (ev) => {
  if (ev.requestId !== state.infoRequestId) return; // hasil request lama
  state.infoRequestId = null;
  setFetchBusy(false);
  if (ev.ok) renderInfo(ev.data);
  else showInfoError(ev.message);
};

async function fetchInfo() {
  const url = $("#url-input").value.trim();
  setFetchBusy(true);
  try {
    const res = await window.pywebview.api.get_info(url);
    if (!res.ok) {
      setFetchBusy(false);
      showInfoError(res.message);
      return;
    }
    state.infoRequestId = res.requestId;
    setInfoState("loading");
    $("#quality-section").hidden = true;
    $("#info-duration").textContent = "";
    log(`Mengambil info: ${res.url}`);
  } catch (err) {
    setFetchBusy(false);
    showInfoError(`Gagal menghubungi backend: ${err}`);
  }
}

$("#url-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!window.pywebview?.api || state.infoRequestId) return;
  guarded("fetch", fetchInfo);
});

// ---------- Download ----------

state.dlJobId = null;
state.media = null; // { path, kind, quality, videoId, title, local?, ext? }

function formatSpeed(bps) {
  if (!bps) return "";
  return bps >= 1024 * 1024 ? `${(bps / 1048576).toFixed(1)} MB/s` : `${Math.round(bps / 1024)} KB/s`;
}

function formatEta(sec) {
  if (sec == null || !isFinite(sec)) return "";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = String(m).padStart(h ? 2 : 1, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Satu tempat untuk status tombol yang bergantung pada download/potong yang sedang jalan. */
function updateBusyUI() {
  const downloading = !!state.dlJobId;
  const cutting = !!state.cutJobId;
  const busy = downloading || cutting;

  const dl = $("#btn-download");
  dl.disabled = busy || !state.info || pending.has("download");
  dl.innerHTML = downloading ? '<span class="spinner"></span>Mengunduh…' : "Download";

  const cancel = $("#btn-cancel");
  cancel.disabled = !busy || state.cancelling;
  cancel.textContent = state.cancelling ? "Membatalkan…" : "Batal";

  const openFile = $("#btn-open-file");
  openFile.disabled = busy || pending.has("openLocal") || !window.pywebview?.api;
  openFile.innerHTML = pending.has("openLocal") ? '<span class="spinner"></span>Membaca…' : "Buka File…";
  openFile.title = busy ? "Tunggu download/potong selesai dulu"
    : "Potong video/audio yang sudah ada di komputer (tanpa download)";

  const upd = $("#btn-update-ytdlp");
  upd.disabled = busy || pending.has("updateYtdlp") || pending.has("binaries")
    || !(typeof binaryStatus !== "undefined" && binaryStatus?.binaries?.["yt-dlp"]?.found);
  upd.textContent = pending.has("updateYtdlp") ? "Mengupdate…" : "Update yt-dlp";
  upd.title = busy ? "Tunggu download/potong selesai dulu" : "";
  $("#btn-recheck").disabled = pending.has("binaries");

  const cacheLocked = busy || pending.has("clearCache") || !state.cache;
  $("#btn-cache").disabled = cacheLocked;
  $("#btn-cache").title = busy ? "Tunggu download/potong selesai dulu" : "Bersihkan file unduhan di cache";
  document.querySelector('#help-list [data-action="clear-cache"]').disabled = busy || pending.has("clearCache");
  $("#btn-open-folder").disabled = pending.has("openFolder");

  const count = window.Editor ? window.Editor.segments().length : 0;
  const cut = $("#btn-cut");
  cut.disabled = busy || !state.media || count === 0 || !state.settings || pending.has("cut");
  const merging = getRadio("output-mode") === "merge";
  cut.innerHTML = cutting
    ? '<span class="spinner"></span>Memotong…'
    : merging && count > 1 ? `Potong & Gabung ${count} Segmen`
      : count > 1 ? `Potong ${count} Segmen` : "Potong Segmen";
  $("#cut-hint").textContent = !state.media
    ? "Download video atau buka file dari komputer dulu."
    : count === 0 ? "Buat minimal satu segmen di timeline." : "";
  $("#cut-hint").hidden = !$("#cut-hint").textContent;

  $("#btn-choose-dir").disabled = cutting || !state.settings || pending.has("chooseDir");
  $("#name-template").disabled = cutting || !state.settings;
  for (const b of document.querySelectorAll("#token-chips button")) b.disabled = cutting || !state.settings;
  for (const el of document.querySelectorAll('input[name="cut-mode"], input[name="audio-format"], input[name="aspect"], input[name="vertical-fit"], input[name="output-mode"]')) {
    el.disabled = cutting;
  }
}

function setProgress({ text, overall, sub = "", mode = "" }) {
  $("#progress-text").textContent = text;
  const bar = $("#progress");
  bar.classList.remove("indeterminate", "done", "error");
  if (mode) bar.classList.add(mode);
  if (overall != null) {
    $("#progress-bar").style.width = `${overall}%`;
    $("#progress-pct").textContent = `${Math.floor(overall)}%`;
  }
  $("#progress-sub").textContent = sub;
}

function onDownloadDone(path, sizeBytes, cached) {
  state.dlJobId = null;
  const kind = ["m4a", "mp3"].includes(state.dlQuality) ? "audio" : "video";
  state.media = {
    path,
    kind,
    quality: state.dlQuality,
    videoId: state.dlInfo?.id,
    title: state.dlInfo?.title,
  };
  if (kind === "audio") setRadio("audio-format", state.dlQuality);
  updateOutputOptions();
  updateBusyUI();
  setProgress({
    text: cached ? "Sudah ada di cache" : "Download selesai",
    overall: 100,
    sub: sizeBytes ? formatBytes(sizeBytes).replace("~", "") : "",
    mode: "done",
  });
  $("#file-ready-path").textContent = path;
  $("#file-ready-path").title = path;
  $("#file-ready").hidden = false;
  if (state.info && state.info.id === state.dlInfo?.id) setInfoCompact(true);
  log(`${cached ? "Pakai cache" : "Download selesai"}: ${path}`, "ok");
  refreshCacheInfo();
  window.Editor.loadMedia({
    path,
    videoId: state.dlInfo?.id,
    title: state.dlInfo?.title,
    quality: state.dlQuality,
    kind,
    thumbnail: state.dlInfo?.thumbnail,
  });
}

eventHandlers.download = (ev) => {
  if (ev.jobId !== state.dlJobId) return;
  switch (ev.status) {
    case "progress": {
      const indeterminate = ev.percent == null;
      const sub = [
        ev.percent != null ? `${ev.percent.toFixed(1)}%` : "",
        formatSpeed(ev.speed),
        ev.eta != null ? `sisa ${formatEta(ev.eta)}` : "",
      ].filter(Boolean).join(" · ");
      setProgress({
        text: ev.stageLabel + (indeterminate && ev.stage !== "prepare" ? "…" : ""),
        overall: ev.overall,
        sub,
        mode: indeterminate ? "indeterminate" : "",
      });
      break;
    }
    case "done":
      onDownloadDone(ev.path, ev.sizeBytes, false);
      break;
    case "cancelled":
      state.dlJobId = null;
      state.cancelling = false;
      updateBusyUI();
      setProgress({ text: "Download dibatalkan", overall: 0, sub: "" });
      log("Download dibatalkan, file sementara dihapus.");
      break;
    case "error":
      state.dlJobId = null;
      state.cancelling = false;
      updateBusyUI();
      setProgress({ text: "Download gagal", sub: ev.message, mode: "error" });
      log(ev.message, "err");
      break;
  }
};

async function startDownload() {
  if (!state.info || state.dlJobId) return;
  const quality = state.quality;
  $("#file-ready").hidden = true;
  try {
    const res = await window.pywebview.api.start_download(state.info.url, quality);
    if (!res.ok) {
      setProgress({ text: "Tidak bisa mulai download", sub: res.message, mode: "error" });
      log(res.message, "err");
      return;
    }
    state.dlQuality = quality;
    state.dlInfo = state.info;
    if (res.cached) {
      onDownloadDone(res.path, res.sizeBytes, true);
      return;
    }
    state.dlJobId = res.jobId;
    updateBusyUI();
    setProgress({ text: "Menyiapkan…", overall: 0, mode: "indeterminate" });
    log(`Download dimulai (${quality}): ${state.info.title}`);
  } catch (err) {
    setProgress({ text: "Tidak bisa mulai download", sub: String(err), mode: "error" });
  }
}

/** Tombol Batal menghentikan proses yang sedang jalan (download atau potong). */
async function cancelActive() {
  const api = window.pywebview.api;
  let call = null;
  if (state.dlJobId) call = api.cancel_download;
  else if (state.cutJobId) call = api.cancel_cut;
  if (!call) return;
  state.cancelling = true;
  updateBusyUI();
  const res = await call();
  if (!res.ok) {
    state.cancelling = false;
    updateBusyUI();
    log(res.message, "err");
  }
}

$("#btn-download").addEventListener("click", () => guarded("download", startDownload));

// ---------- File lokal (tanpa download) ----------

async function openLocalFile() {
  if (state.dlJobId || state.cutJobId) return;
  applyLocalFile(await window.pywebview.api.open_local_file());
}

/** Hasil open_local_file / drag & drop -> buka di editor. */
function applyLocalFile(res) {
  if (!res.ok) {
    showToast(res.message, "err");
    log(res.message, "err");
    return;
  }
  if (res.cancelled) return;
  if (res.note) showToast(res.note);
  const f = res.file;
  state.media = {
    path: f.path,
    kind: f.kind,
    quality: null,
    videoId: f.id,
    title: f.title,
    local: true,
    ext: f.ext,
  };
  if (state.settings) setRadio("audio-format", state.settings.audioFormat);
  updateOutputOptions();
  updateBusyUI();
  $("#file-ready-path").textContent = f.path;
  $("#file-ready-path").title = f.path;
  $("#file-ready").hidden = false;
  $("#cut-results").hidden = true;
  const detail = f.kind === "video"
    ? `${f.width && f.height ? `${f.width}×${f.height}, ` : ""}${f.vcodec || "?"}/${f.acodec || "-"}`
    : (f.acodec || "audio");
  setProgress({ text: "File lokal dibuka", overall: 100, sub: `${formatBytes(f.sizeBytes).replace("~", "")} · ${detail}`, mode: "done" });
  log(`File lokal: ${f.fileName} (${f.kind}, ${detail})`, "ok");
  window.Editor.loadMedia({
    path: f.path,
    videoId: f.id,
    title: f.title,
    kind: f.kind,
    label: `File lokal (${f.ext.toUpperCase() || "?"})`,
    duration: f.duration,
  });
}

$("#btn-open-file").addEventListener("click", () => guarded("openLocal", openLocalFile));

// Drag & drop: JS hanya menampilkan overlay & mencegah WebView membuka file sebagai halaman;
// path & pemrosesan ada di Python (Api._on_drop), hasilnya datang sebagai event "localfile".
let dragDepth = 0;
const hasFiles = (e) => Array.from(e.dataTransfer?.types || []).includes("Files");
window.addEventListener("dragenter", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth++;
  $("#drop-overlay").hidden = false;
});
window.addEventListener("dragover", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = state.dlJobId || state.cutJobId ? "none" : "copy";
});
window.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) $("#drop-overlay").hidden = true;
});
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0;
  $("#drop-overlay").hidden = true;
  if (hasFiles(e)) log("Membaca file yang di-drop…");
});
eventHandlers.localfile = (ev) => {
  $("#drop-overlay").hidden = true;
  applyLocalFile(ev);
};
$("#btn-cancel").addEventListener("click", () => guarded("cancel", cancelActive));

// ---------- Output & potong ----------

state.settings = null;
state.cutJobId = null;
state.cancelling = false;
state.lastOutputDir = null;

function setRadio(name, value) {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) el.checked = true;
}

function getRadio(name) {
  return document.querySelector(`input[name="${name}"]:checked`)?.value;
}

function applySettings(s) {
  state.settings = s;
  const dirInput = $("#output-dir");
  dirInput.value = s.outputDir;
  dirInput.title = s.outputDir;
  requestAnimationFrame(() => { dirInput.scrollLeft = dirInput.scrollWidth; }); // tampilkan ujung path
  setRadio("cut-mode", s.cutMode);
  setRadio("aspect", s.aspect);
  setRadio("output-mode", s.outputMode);
  if (document.activeElement !== $("#name-template")) {
    $("#name-template").value = s.nameTemplate;
    previewName();
  }
  setRadio("vertical-fit", s.verticalFit);
  state.cropX = s.cropX;
  if (state.media?.kind !== "audio") setRadio("audio-format", s.audioFormat);
  updateOutputOptions();
  updateBusyUI();
}

async function loadSettings() {
  try {
    const res = await window.pywebview.api.get_settings();
    if (res.ok) applySettings(res.settings);
  } catch (err) {
    log(`Gagal memuat pengaturan: ${err}`, "err");
  }
}

/** Format vertikal 9:16 aktif untuk sumber video yang sedang dibuka? */
function isVertical() {
  return !!state.media && state.media.kind !== "audio" && getRadio("aspect") === "vertical";
}

/** Tampilkan opsi yang relevan: format audio hanya untuk sumber audio; MP3 & vertikal selalu encode. */
function updateOutputOptions() {
  const isAudio = state.media?.kind === "audio";
  const fmt = getRadio("audio-format");
  const mode = getRadio("cut-mode");
  const vertical = isVertical();
  const fit = getRadio("vertical-fit");
  $("#audio-format-field").hidden = !isAudio;
  if (state.settings) previewName();
  $("#output-mode-hint").hidden = getRadio("output-mode") !== "merge";
  $("#aspect-field").hidden = !state.media || isAudio;
  $("#vertical-fit").hidden = !vertical;
  $("#aspect-hint").textContent = !vertical ? ""
    : fit === "crop" ? "Seret bingkai putih di player untuk memilih bagian yang diambil."
      : "Video utuh di tengah; bagian atas & bawah diisi versi blur.";
  $("#aspect-hint").hidden = !vertical;
  window.Editor?.setCropOverlay({
    mode: vertical ? fit : null,
    x: state.cropX ?? 0.5,
    onChange: (x, final) => {
      state.cropX = x;
      if (final) saveSetting({ cropX: x });
    },
  });
  const modeBox = document.querySelector("#cut-mode-field .segmented");
  modeBox.classList.toggle("disabled", (isAudio && fmt === "mp3") || vertical);
  let hint;
  if (vertical) {
    hint = "Vertikal selalu di-encode ulang ke 1080×1920 (H.264), jadi potongannya akurat.";
  } else if (isAudio && fmt === "mp3") {
    hint = "MP3 selalu di-encode ulang (192 kbps), jadi potongannya akurat.";
  } else if (isAudio) {
    hint = mode === "fast"
      ? "Cepat: audio disalin tanpa encode ulang (selisih maks. ±0,02 detik)."
      : "Akurat: audio di-encode ulang ke AAC 192 kbps.";
  } else {
    hint = mode === "fast"
      ? "Cepat: tanpa encode ulang. Awal klip bisa mundur ke keyframe terdekat (±beberapa detik)."
      : "Akurat: encode ulang H.264 (CRF 18) + AAC. Pas di frame, tapi lebih lama.";
    const ext = state.media?.local ? state.media.ext : "mp4";
    if (mode === "fast" && !["mp4", "m4v", "mov"].includes(ext)) {
      hint += ` Hasil disimpan sebagai .${ext === "webm" ? "webm" : "mkv"} (format asli dipertahankan).`;
    }
  }
  $("#cut-mode-hint").textContent = hint;
}

async function saveSetting(changes) {
  const res = await window.pywebview.api.set_settings(changes);
  if (!res.ok) showToast(res.message, "err");
}

for (const el of document.querySelectorAll('input[name="cut-mode"]')) {
  el.addEventListener("change", () => { updateOutputOptions(); saveSetting({ cutMode: el.value }); });
}
for (const el of document.querySelectorAll('input[name="audio-format"]')) {
  el.addEventListener("change", () => { updateOutputOptions(); saveSetting({ audioFormat: el.value }); });
}
for (const el of document.querySelectorAll('input[name="output-mode"]')) {
  el.addEventListener("change", () => { updateOutputOptions(); updateBusyUI(); saveSetting({ outputMode: el.value }); });
}
for (const el of document.querySelectorAll('input[name="aspect"]')) {
  el.addEventListener("change", () => { updateOutputOptions(); saveSetting({ aspect: el.value }); });
}
for (const el of document.querySelectorAll('input[name="vertical-fit"]')) {
  el.addEventListener("change", () => { updateOutputOptions(); saveSetting({ verticalFit: el.value }); });
}

// Template nama file: contoh dihitung backend (satu sumber aturan), disimpan saat selesai diedit.
let nameTimer = 0;
async function previewName() {
  const input = $("#name-template");
  if (!window.pywebview?.api) return false;
  const res = await window.pywebview.api.preview_name(input.value, state.media?.title || "");
  const ex = $("#name-example");
  ex.classList.toggle("err", !res.ok);
  input.classList.toggle("invalid", !res.ok);
  ex.textContent = res.ok ? `Contoh: ${res.example}` : res.message;
  return res.ok;
}
$("#name-template").addEventListener("input", () => {
  clearTimeout(nameTimer);
  nameTimer = setTimeout(previewName, 200);
});
async function commitNameTemplate() {
  const input = $("#name-template");
  if (!state.settings || input.value === state.settings.nameTemplate) return;
  if (!(await previewName())) {
    showToast("Template nama file tidak valid; dikembalikan ke sebelumnya.", "err");
    input.value = state.settings.nameTemplate;
    previewName();
    return;
  }
  const res = await window.pywebview.api.set_settings({ nameTemplate: input.value });
  if (res.ok) state.settings = res.settings;
  else showToast(res.message, "err");
}
$("#name-template").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
$("#token-chips").addEventListener("click", (e) => {
  const token = e.target.closest("button")?.dataset.token;
  if (!token) return;
  const input = $("#name-template");
  const { selectionStart: a = input.value.length, selectionEnd: b = input.value.length } = input;
  input.setRangeText(token, a, b, "end");
  input.focus();
  input.dispatchEvent(new Event("input"));
});
$("#name-template").addEventListener("blur", () => guarded("nameTemplate", commitNameTemplate));

$("#btn-choose-dir").addEventListener("click", () => guarded("chooseDir", async () => {
  const res = await window.pywebview.api.choose_output_dir();
  if (!res.ok) {
    showToast(res.message, "err");
    log(res.message, "err");
  } else if (!res.cancelled) {
    applySettings(res.settings);
    log(`Folder output: ${res.settings.outputDir}`, "ok");
  }
}));

document.addEventListener("segmentschange", updateBusyUI);

function renderCutResults(results, title) {
  const list = $("#cut-results-list");
  list.replaceChildren();
  for (const r of results) {
    const li = document.createElement("li");
    li.className = r.ok ? "ok" : "fail";
    const icon = document.createElement("span");
    icon.className = "r-icon";
    icon.textContent = r.ok ? "✓" : "✕";
    const name = document.createElement("span");
    name.className = "r-name";
    name.textContent = r.ok ? r.file : r.name;
    if (!r.ok) {
      const msg = document.createElement("span");
      msg.className = "r-msg";
      msg.textContent = r.message;
      name.append(msg);
    }
    const size = document.createElement("span");
    size.className = "r-size";
    size.textContent = r.ok ? formatBytes(r.sizeBytes).replace("~", "") : "";
    li.append(icon, name, size);
    if (r.ok) {
      li.title = `${r.path}\nKlik untuk menampilkan di folder`;
      li.addEventListener("click", () => window.pywebview.api.open_folder(r.path));
    }
    list.append(li);
  }
  $("#cut-results-title").textContent = title;
  $("#cut-results").hidden = results.length === 0 && !state.lastOutputDir;
}

eventHandlers.cut = (ev) => {
  if (ev.jobId !== state.cutJobId) return;
  switch (ev.status) {
    case "progress": {
      const sub = [
        ev.segmentPercent != null ? `segmen ${Math.floor(ev.segmentPercent)}%` : "",
        ev.speed ? `${ev.speed.toFixed(1)}× realtime` : "",
      ].filter(Boolean).join(" · ");
      const text = ev.stage === "merge"
        ? `Menggabungkan ${ev.count} klip…`
        : `Memotong ${ev.index + 1}/${ev.count}: ${ev.segmentName}`;
      setProgress({ text, overall: ev.overall, sub: ev.stage === "merge" ? "" : sub,
        mode: ev.stage === "merge" ? "indeterminate" : "" });
      break;
    }
    case "segment_done": {
      const r = ev.result;
      log(r.ok ? `✓ ${r.file}` : `✕ ${r.name}: ${r.message}`, r.ok ? "ok" : "err");
      state.cutResults.push(r);
      renderCutResults(state.cutResults, `Hasil (${state.cutResults.length}/${ev.count})`);
      break;
    }
    case "done":
    case "cancelled":
    case "error": {
      state.cutJobId = null;
      state.cancelling = false;
      state.lastOutputDir = ev.outputDir;
      const results = ev.results || [];
      const okCount = results.filter((r) => r.ok).length;
      const failCount = results.length - okCount;
      let text, mode;
      if (ev.status === "done") {
        text = ev.merge && okCount
          ? `Selesai: ${ev.count} segmen digabung jadi 1 file`
          : failCount ? `Selesai: ${okCount} berhasil, ${failCount} gagal` : `Selesai: ${okCount} klip tersimpan`;
        mode = failCount ? "error" : "done";
        showToast(text, failCount ? "err" : "ok");
      } else if (ev.status === "cancelled") {
        text = ev.merge ? "Dibatalkan — file gabungan tidak dibuat" : `Dibatalkan — ${okCount} klip sudah tersimpan`;
        mode = "";
      } else {
        text = "Gagal memotong";
        mode = "error";
        showToast(ev.message, "err");
        log(ev.message, "err");
      }
      setProgress({ text, overall: ev.status === "done" ? 100 : null, sub: ev.status === "error" ? ev.message : ev.outputDir, mode });
      renderCutResults(results, ev.merge ? "Hasil (gabungan)" : `Hasil (${okCount}/${ev.count})`);
      log(text, mode === "error" ? "err" : "ok");
      updateBusyUI();
      break;
    }
  }
};

async function startCut() {
  if (!state.media || state.cutJobId || state.dlJobId) return;
  const segments = window.Editor.segments().map(({ name, start, end }) => ({ name, start, end }));
  if (!segments.length) return showToast("Belum ada segmen.", "err");
  const params = {
    source: state.media.path,
    title: state.media.title,
    segments,
    mode: getRadio("cut-mode"),
    audioFormat: state.media.kind === "audio" ? getRadio("audio-format") : "m4a",
    vertical: isVertical() ? { fit: getRadio("vertical-fit"), x: state.cropX ?? 0.5 } : null,
    merge: getRadio("output-mode") === "merge",
  };
  try {
    const res = await window.pywebview.api.start_cut(params);
    if (!res.ok) {
      showToast(res.message, "err");
      log(res.message, "err");
      return;
    }
    state.cutJobId = res.jobId;
    state.cutResults = [];
    state.lastOutputDir = res.outputDir;
    $("#file-ready").hidden = true;
    renderCutResults([], `Hasil (0/${res.count})`);
    $("#cut-results").hidden = false;
    setProgress({ text: `Memotong 1/${res.count}…`, overall: 0, sub: "" });
    const modeLabel = params.vertical ? `Vertikal 9:16, ${params.vertical.fit === "crop" ? "crop" : "blur"}`
      : params.mode === "fast" ? "Cepat" : "Akurat";
    log(`Mulai memotong ${res.count} segmen (${modeLabel}) ke ${res.outputDir}`);
    updateBusyUI();
  } catch (err) {
    showToast(`Gagal memulai: ${err}`, "err");
  }
}

$("#btn-cut").addEventListener("click", () => guarded("cut", startCut));
$("#btn-open-folder").addEventListener("click", () => guarded("openFolder", async () => {
  const res = await window.pywebview.api.open_folder(state.lastOutputDir);
  if (!res.ok) showToast(res.message, "err");
}));

// Tempel link langsung ambil info (kalau input sebelumnya kosong).
$("#url-input").addEventListener("paste", (e) => {
  const before = e.target.value.trim();
  setTimeout(() => {
    if (!before && e.target.value.trim() && !state.infoRequestId) guarded("fetch", fetchInfo);
  }, 0);
});

// ---------- Modal ----------

let modalResolve = null;

/** Tampilkan dialog. body: array string/Node. actions: [{label, value, kind}]. Resolve dengan value (Esc = null). */
function openModal({ title, body, actions, wide = false }) {
  closeModal(null);
  document.querySelector("#modal .modal").classList.toggle("wide", wide);
  $("#modal-title").textContent = title;
  const bodyEl = $("#modal-body");
  bodyEl.replaceChildren(...body.map((b) => {
    if (typeof b !== "string") return b;
    const p = document.createElement("p");
    p.textContent = b;
    return p;
  }));
  const actionsEl = $("#modal-actions");
  actionsEl.replaceChildren();
  let primary = null;
  for (const a of actions) {
    const btn = document.createElement("button");
    btn.className = "btn" + (a.kind === "danger" ? " btn-danger-solid" : a.kind === "primary" ? " btn-primary" : "");
    btn.textContent = a.label;
    btn.addEventListener("click", () => closeModal(a.value));
    actionsEl.append(btn);
    if (a.kind) primary = btn;
  }
  $("#modal").hidden = false;
  document.body.classList.add("modal-open");
  (primary || actionsEl.lastElementChild)?.focus();
  return new Promise((resolve) => { modalResolve = resolve; });
}

function closeModal(value) {
  if ($("#modal").hidden) return;
  $("#modal").hidden = true;
  document.body.classList.remove("modal-open");
  const resolve = modalResolve;
  modalResolve = null;
  resolve?.(value);
}

$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(null); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#modal").hidden) {
    e.preventDefault();
    closeModal(null);
  }
});

// ---------- Impor timestamp ----------

state.importText = "";
state.importOpts = { mode: "chapter", before: 10, after: 5 };

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function openImportDialog() {
  if (!window.Editor?.ready) return;
  const duration = window.Editor.duration;
  const chapters = state.info && state.info.id === window.Editor.videoId ? state.info.chapters || [] : [];
  const opts = { ...state.importOpts };

  const text = el("textarea", {
    className: "input import-text",
    spellcheck: false,
    value: state.importText,
    placeholder: "0:00 Kickoff\n02:39 Gol Menalo\n12:05-12:30 Kartu merah",
  });
  const radio = (value, label) => {
    const input = el("input", { type: "radio", name: "import-mode", value, checked: opts.mode === value });
    input.addEventListener("change", () => { opts.mode = value; refresh(); });
    return el("label", {}, [input, label]);
  };
  const num = (key) => {
    const input = el("input", { type: "number", className: "input input-sm", min: 0, max: 600, step: 1, value: opts[key] });
    input.addEventListener("input", () => { opts[key] = Math.max(0, Number(input.value) || 0); refresh(); });
    return input;
  };
  const beforeInput = num("before");
  const afterInput = num("after");
  const modeRow = el("div", { className: "import-row" }, [
    el("span", { className: "muted" }, ["Satu timestamp jadi:"]),
    radio("chapter", "sampai timestamp berikutnya"),
    radio("around", "momen,"), beforeInput, "dtk sebelum –", afterInput, "dtk sesudah",
  ]);
  const preview = el("div", { className: "import-preview" });
  const body = [
    "Tempel daftar timestamp, satu per baris (mis. dari komentar/deskripsi YouTube). "
      + "Rentang seperti 12:05-12:30 dipakai apa adanya.",
    text, modeRow,
  ];
  if (chapters.length) {
    const btn = el("button", { className: "btn btn-sm", type: "button", textContent: `Isi dari chapter YouTube (${chapters.length})` });
    btn.addEventListener("click", () => { text.value = window.Timestamps.chaptersToText(chapters); refresh(); text.focus(); });
    body.push(el("div", { className: "import-row" }, [btn]));
  }
  body.push(preview);

  const compute = () => window.Timestamps.parseTimestamps(text.value, { ...opts, duration });
  function refresh() {
    beforeInput.disabled = afterInput.disabled = opts.mode !== "around";
    const r = compute();
    preview.className = "import-preview" + (r.segments.length ? " ok" : "");
    preview.replaceChildren(r.segments.length
      ? `${r.segments.length} segmen akan ditambahkan.`
      : text.value.trim() ? "Belum ada timestamp yang dikenali (contoh: 02:39 atau 1:02:03)." : "");
    for (const e of r.errors.slice(0, 5)) {
      preview.append(el("span", { className: "err", textContent: `Baris ${e.line} dilewati: ${e.message}` }));
    }
    if (r.errors.length > 5) preview.append(el("span", { className: "err", textContent: `…dan ${r.errors.length - 5} baris lain.` }));
  }
  text.addEventListener("input", refresh);
  refresh();
  setTimeout(() => text.focus(), 0);

  const choice = await openModal({
    title: "Impor timestamp",
    body,
    wide: true,
    actions: [{ label: "Batal", value: null }, { label: "Tambahkan segmen", value: "add", kind: "primary" }],
  });
  state.importText = text.value;
  state.importOpts = opts;
  if (choice !== "add") return;
  const r = compute();
  if (!r.segments.length) {
    showToast("Tidak ada timestamp yang bisa ditambahkan.", "err");
    return;
  }
  const added = window.Editor.addSegments(r.segments);
  const msg = `${added} segmen ditambahkan dari timestamp` + (r.errors.length ? ` (${r.errors.length} baris dilewati)` : "") + ".";
  showToast(msg, added ? "ok" : "err");
  log(msg, added ? "ok" : "err");
  if (added === r.segments.length) state.importText = "";
}

$("#btn-import").addEventListener("click", () => guarded("import", openImportDialog));

// ---------- Cache ----------

state.cache = null;

function formatSize(n) {
  return n ? formatBytes(n).replace("~", "") : "0 B";
}

async function refreshCacheInfo() {
  try {
    const res = await window.pywebview.api.get_cache_info();
    if (!res.ok) return;
    state.cache = res;
    $("#btn-cache").textContent = `Cache: ${formatSize(res.bytes)}`;
    $("#menu-cache-size").textContent = formatSize(res.bytes);
  } catch (err) {
    reportClientError(`get_cache_info: ${err}`);
  } finally {
    updateBusyUI();
  }
}

async function clearCacheFlow() {
  await refreshCacheInfo();
  if (!state.cache?.bytes) {
    showToast("Cache sudah kosong.");
    return;
  }
  const size = formatSize(state.cache.bytes);
  const ok = await openModal({
    title: "Bersihkan cache?",
    body: [
      `File unduhan dari ${state.cache.videos} video (${size}) akan dihapus dari cache.`,
      "Klip hasil potong di folder output dan file lokal yang Anda buka TIDAK ikut terhapus. " +
        "Video hasil download yang sedang dibuka di player akan ditutup; " +
        "segmennya tetap diingat selama aplikasi masih terbuka.",
    ],
    actions: [{ label: "Batal", value: false }, { label: `Hapus ${size}`, value: true, kind: "danger" }],
  });
  if (!ok) return;
  if (state.dlJobId || state.cutJobId) {
    showToast("Tunggu download/potong selesai dulu.", "err");
    return;
  }
  if (!state.media?.local) { // file lokal tidak ada di cache, jadi tetap dibuka
    window.Editor.unload();
    state.media = null;
    $("#file-ready").hidden = true;
    updateOutputOptions();
  }
  const res = await window.pywebview.api.clear_cache();
  if (!res.ok) {
    showToast(res.message, "err");
    log(res.message, "err");
  } else {
    const msg = `Cache dibersihkan, ${formatSize(res.freedBytes)} dibebaskan.`;
    showToast(res.message ? `${msg} ${res.message}` : msg, res.message ? "err" : "ok");
    log(msg, "ok");
  }
  await refreshCacheInfo();
}

$("#btn-cache").addEventListener("click", () => guarded("clearCache", clearCacheFlow));

// ---------- Menu Bantuan & Tentang ----------

function setHelpMenu(open) {
  $("#help-list").hidden = !open;
  $("#btn-help").setAttribute("aria-expanded", String(open));
  if (open) refreshCacheInfo();
}

$("#btn-help").addEventListener("click", (e) => {
  e.stopPropagation();
  setHelpMenu($("#help-list").hidden);
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#help-menu")) setHelpMenu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#help-list").hidden) setHelpMenu(false);
});

async function openLog() {
  const res = await window.pywebview.api.open_log();
  if (!res.ok) showToast(res.message, "err");
}

async function showAbout() {
  const about = await window.pywebview.api.get_about();
  if (!about.ok) return;
  const bins = (typeof binaryStatus !== "undefined" && binaryStatus?.binaries) || {};
  const rows = [
    ["YT Clipper", about.app],
    ["yt-dlp", bins["yt-dlp"]?.version],
    ["ffmpeg", bins.ffmpeg?.version],
    ["ffprobe", bins.ffprobe?.version],
    ["deno", bins.deno?.version],
    ["Python", about.python],
    ["pywebview", about.pywebview],
    ["Sistem", about.os],
    ["Folder data", about.dataDir],
    ["File log", about.logFile],
  ];
  const table = document.createElement("table");
  table.className = "about-table";
  for (const [k, v] of rows) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = k;
    const td = document.createElement("td");
    td.textContent = v || "tidak ditemukan";
    if (!v) td.className = "missing";
    tr.append(th, td);
    table.append(tr);
  }
  const action = await openModal({
    title: "Tentang YT Clipper",
    body: [
      "Download video YouTube dan potong jadi beberapa klip.",
      table,
      Object.assign(document.createElement("div"), { className: "about-copyright", textContent: about.copyright }),
    ],
    actions: [{ label: "Buka log", value: "log" }, { label: "Tutup", value: null, kind: "primary" }],
  });
  if (action === "log") openLog();
}

$("#help-list").addEventListener("click", (e) => {
  const item = e.target.closest("[data-action]");
  if (!item || item.disabled) return;
  setHelpMenu(false);
  switch (item.dataset.action) {
    case "open-log": guarded("openLog", openLog); break;
    case "open-data": guarded("openData", () => window.pywebview.api.open_data_folder()); break;
    case "clear-cache": guarded("clearCache", clearCacheFlow); break;
    case "about": guarded("about", showAbout); break;
  }
});

// pywebview menyuntikkan window.pywebview.api secara async.
if (window.pywebview && window.pywebview.api) {
  onBridgeReady();
} else {
  window.addEventListener("pywebviewready", onBridgeReady);
}
