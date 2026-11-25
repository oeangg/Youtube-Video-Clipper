/* Format & parsing waktu hh:mm:ss.mmm. Dipakai di browser (window.TimeUtil) dan di test Node. */
(function (root) {
  "use strict";

  function roundMs(x) {
    return Math.round(x * 1000) / 1000;
  }

  function pad(n, width = 2) {
    return String(n).padStart(width, "0");
  }

  /** 83.5 -> "00:01:23.500" */
  function formatTime(sec, withMs = true) {
    if (sec == null || !isFinite(sec) || sec < 0) sec = 0;
    const totalMs = Math.round(sec * 1000);
    const h = Math.floor(totalMs / 3600000);
    const m = Math.floor((totalMs % 3600000) / 60000);
    const s = Math.floor((totalMs % 60000) / 1000);
    const ms = totalMs % 1000;
    return `${pad(h)}:${pad(m)}:${pad(s)}` + (withMs ? `.${pad(ms, 3)}` : "");
  }

  /** Label pendek untuk ruler timeline: "1:05" atau "1:02:03". */
  function formatShort(sec, showHours) {
    const total = Math.round(sec);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return showHours ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  }

  /**
   * Parse "hh:mm:ss.mmm", "mm:ss.mmm", "ss.mmm" (koma juga boleh sebagai desimal).
   * Return detik (dibulatkan ke milidetik) atau null kalau tidak valid.
   */
  function parseTime(text) {
    if (typeof text !== "string") return null;
    const t = text.trim().replace(",", ".");
    if (!t) return null;
    const parts = t.split(":");
    if (parts.length > 3) return null;
    const secPart = parts[parts.length - 1];
    if (!/^(\d+(\.\d*)?|\.\d+)$/.test(secPart)) return null;
    const head = parts.slice(0, -1);
    if (!head.every((p) => /^\d+$/.test(p))) return null;

    const sec = parseFloat(secPart);
    let total = sec;
    if (head.length === 1) {
      if (sec >= 60) return null;
      total += parseInt(head[0], 10) * 60;
    } else if (head.length === 2) {
      const min = parseInt(head[1], 10);
      if (sec >= 60 || min >= 60) return null;
      total += parseInt(head[0], 10) * 3600 + min * 60;
    }
    return isFinite(total) ? roundMs(total) : null;
  }

  const api = { roundMs, formatTime, formatShort, parseTime };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TimeUtil = api;
})(typeof window !== "undefined" ? window : globalThis);
