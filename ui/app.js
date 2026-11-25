"use strict";

const $ = (sel) => document.querySelector(sel);

function log(msg, cls = "") {
  const el = document.createElement("div");
  if (cls) el.className = cls;
  const t = new Date().toLocaleTimeString("id-ID", { hour12: false });
  el.textContent = `[${t}] ${msg}`;
  $("#log").prepend(el);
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

async function refreshBinaries() {
  setFooterMsg("Memeriksa binary…");
  $("#btn-update-ytdlp").disabled = true;
  $("#btn-recheck").disabled = true;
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
  } finally {
    $("#btn-recheck").disabled = false;
    $("#btn-update-ytdlp").disabled = !(binaryStatus?.binaries?.["yt-dlp"]?.found);
  }
}

async function updateYtdlp() {
  const btn = $("#btn-update-ytdlp");
  btn.disabled = true;
  btn.textContent = "Mengupdate…";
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
  } finally {
    btn.textContent = "Update yt-dlp";
    btn.disabled = false;
  }
}

$("#btn-update-ytdlp").addEventListener("click", updateYtdlp);
$("#btn-recheck").addEventListener("click", refreshBinaries);

function onBridgeReady() {
  testBridge();
  refreshBinaries();
}

// Belum ada logika — placeholder untuk step berikutnya.
$("#url-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const url = $("#url-input").value.trim();
  if (!url) {
    log("Link masih kosong.", "err");
    return;
  }
  log(`(belum diimplementasi) Ambil info: ${url}`);
});

// pywebview menyuntikkan window.pywebview.api secara async.
if (window.pywebview && window.pywebview.api) {
  onBridgeReady();
} else {
  window.addEventListener("pywebviewready", onBridgeReady);
}
