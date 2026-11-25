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
  testBridge();
} else {
  window.addEventListener("pywebviewready", testBridge);
}
