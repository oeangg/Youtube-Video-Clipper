/* Ubah daftar timestamp (teks) jadi segmen. Dipakai di browser (window.Timestamps) dan di test Node.

   Baris yang dikenali (satu per baris, teks lain diabaikan):
     02:39 Gol Menalo               -> titik waktu
     1:02:03 - Babak kedua          -> titik waktu (jam:menit:detik)
     12:05-12:30 Kartu merah        -> rentang (pemisah: - – — ~ "sampai" "s/d" "hingga" "to")
     3. [00:45] Intro               -> nomor & kurung diabaikan
     Gol Menalo 02:39               -> timestamp di akhir baris juga boleh

   Titik waktu jadi segmen menurut mode:
     "chapter": sampai timestamp berikutnya (yang terakhir sampai akhir video), seperti chapter YouTube
     "around" : `before` detik sebelum sampai `after` detik sesudah timestamp (cocok untuk momen/gol)
*/
(function (root) {
  "use strict";

  const TimeUtil = (typeof module === "object" && module.exports)
    ? require("./timeutil.js")
    : root.TimeUtil;
  const { parseTime, roundMs } = TimeUtil;

  const MIN_LEN = 0.1;
  const MAX_NAME = 80;
  const TS_RE = /(?<![\d:.,])(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?(?![\d:])/g;
  const RANGE_SEP_RE = /^\s*(?:-|–|—|~|to|sampai|s\/d|hingga)\s*$/i;

  function cleanName(text) {
    let s = text
      .replace(/[[\](){}]\s*[[\](){}]/g, " ") // kurung kosong bekas timestamp
      .replace(/^\s*(?:\d{1,3}[.)]|[-*•▶►●])\s+/, "") // penomoran / bullet di awal
      .replace(/^[\s\-–—|:•.,~]+|[\s\-–—|:•,~]+$/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (s.length > MAX_NAME) s = s.slice(0, MAX_NAME).trim();
    return s || null;
  }

  /** Satu baris -> {start, end|null, name|null} atau null kalau tidak ada timestamp. */
  function parseLine(line) {
    const found = [];
    for (const m of line.matchAll(TS_RE)) {
      const t = parseTime(m[0]);
      if (t != null) found.push({ t, index: m.index, len: m[0].length });
    }
    if (!found.length) return null;
    const a = found[0];
    let end = null;
    let cutTo = a.index + a.len;
    if (found.length >= 2) {
      const b = found[1];
      if (RANGE_SEP_RE.test(line.slice(a.index + a.len, b.index))) {
        end = b.t;
        cutTo = b.index + b.len;
      }
    }
    const name = cleanName(line.slice(0, a.index) + " " + line.slice(cutTo));
    return { start: a.t, end, name };
  }

  /**
   * text -> { segments: [{start, end, name|null}], errors: [{line, message}], found }
   * opts: { mode: "chapter"|"around", before, after, duration }
   */
  function parseTimestamps(text, opts = {}) {
    const mode = opts.mode === "around" ? "around" : "chapter";
    const before = Math.max(0, Number(opts.before) || 0);
    const after = Math.max(0, Number(opts.after) || 0);
    const duration = opts.duration != null && isFinite(opts.duration) ? opts.duration : null;
    const entries = [];
    const errors = [];
    String(text ?? "").split(/\r?\n/).forEach((raw, i) => {
      const p = parseLine(raw);
      if (p) entries.push({ ...p, line: i + 1 });
    });

    // Titik waktu (urut) untuk menghitung akhir mode chapter.
    const points = entries.filter((e) => e.end == null).map((e) => e.start).sort((x, y) => x - y);
    const nextPoint = (t) => points.find((p) => p > t + 1e-6);

    const segments = [];
    for (const e of entries) {
      let { start, end } = e;
      if (end == null) {
        if (mode === "around") {
          end = start + after;
          start = start - before;
        } else {
          end = nextPoint(start) ?? duration;
          if (end == null) {
            errors.push({ line: e.line, message: "Timestamp terakhir: akhirnya tidak diketahui (durasi video belum ada)." });
            continue;
          }
        }
      }
      start = roundMs(Math.max(0, start));
      if (duration != null) {
        if (start >= duration) {
          errors.push({ line: e.line, message: "Lewat durasi video." });
          continue;
        }
        end = Math.min(end, duration);
      }
      end = roundMs(end);
      if (end - start < MIN_LEN) {
        errors.push({ line: e.line, message: "End harus lebih besar dari start." });
        continue;
      }
      segments.push({ start, end, name: e.name });
    }
    return { segments, errors, found: entries.length };
  }

  /** Chapter YouTube [{start, end, title}] -> teks rentang yang bisa diedit user. */
  function chaptersToText(chapters) {
    const fmt = (sec) => {
      const total = Math.round(sec * 1000) / 1000;
      const h = Math.floor(total / 3600);
      const m = Math.floor((total % 3600) / 60);
      const s = total - h * 3600 - m * 60;
      const ss = (s < 10 ? "0" : "") + (Number.isInteger(s) ? String(s) : s.toFixed(3).replace(/0+$/, ""));
      return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
    };
    return (chapters || []).map((c) => `${fmt(c.start)}-${fmt(c.end)} ${c.title || ""}`.trim()).join("\n");
  }

  const api = { parseLine, parseTimestamps, chaptersToText };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Timestamps = api;
})(typeof window !== "undefined" ? window : globalThis);
