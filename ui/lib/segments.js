/* Model segmen (start–end) di memori: validasi, overlap, lane timeline, drag.
   Dipakai di browser (window.Segments) dan di test Node. */
(function (root) {
  "use strict";

  const TimeUtil = (typeof module === "object" && module.exports)
    ? require("./timeutil.js")
    : root.TimeUtil;
  const { roundMs, formatTime } = TimeUtil;

  const MIN_LEN = 0.1; // detik
  const MAX_NAME = 80;
  const EPS = 1e-6;
  const COLORS = ["#ff5d6c", "#4ea8ff", "#3ecf8e", "#f5b84a", "#b07cff", "#ff8a4c", "#2ad4d9", "#f06bc7"];

  function validateRange(start, end, duration) {
    if (typeof start !== "number" || typeof end !== "number" || !isFinite(start) || !isFinite(end)) {
      return "Format waktu tidak valid. Contoh: 00:01:23.500";
    }
    if (start < 0) return "Start tidak boleh negatif.";
    if (duration != null && start >= duration) return `Start melebihi durasi video (${formatTime(duration)}).`;
    if (duration != null && end > duration + EPS) return `End melebihi durasi video (${formatTime(duration)}).`;
    if (start >= end) return "Start harus lebih kecil dari End.";
    if (end - start < MIN_LEN - EPS) return "Durasi segmen minimal 0,1 detik.";
    return null;
  }

  function validateName(name) {
    const n = (name ?? "").trim();
    if (!n) return "Nama segmen tidak boleh kosong.";
    if (n.length > MAX_NAME) return `Nama segmen maksimal ${MAX_NAME} karakter.`;
    return null;
  }

  /** Map id -> [id segmen lain yang tumpang tindih]. Sekadar bersinggungan (end == start) tidak dihitung. */
  function findOverlaps(segments) {
    const result = new Map();
    const sorted = [...segments].sort((a, b) => a.start - b.start);
    for (let i = 0; i < sorted.length; i++) {
      for (let j = i + 1; j < sorted.length; j++) {
        const a = sorted[i], b = sorted[j];
        if (b.start >= a.end - EPS) break;
        if (!result.has(a.id)) result.set(a.id, []);
        if (!result.has(b.id)) result.set(b.id, []);
        result.get(a.id).push(b.id);
        result.get(b.id).push(a.id);
      }
    }
    return result;
  }

  /** Bagi segmen ke beberapa baris (lane) supaya yang tumpang tindih tidak saling menutupi. */
  function assignLanes(segments) {
    const lanes = new Map();
    const laneEnds = [];
    const sorted = [...segments].sort((a, b) => a.start - b.start || a.id - b.id);
    for (const s of sorted) {
      let lane = laneEnds.findIndex((end) => end <= s.start + EPS);
      if (lane === -1) {
        lane = laneEnds.length;
        laneEnds.push(s.end);
      } else {
        laneEnds[lane] = s.end;
      }
      lanes.set(s.id, lane);
    }
    return { lanes, count: Math.max(1, laneEnds.length) };
  }

  /**
   * Hitung range baru saat drag. mode: "start" | "end" (value = waktu posisi pointer)
   * atau "move" (value = selisih waktu sejak mulai drag). Hasil selalu valid.
   */
  function dragRange(orig, mode, value, duration) {
    const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
    let { start, end } = orig;
    if (mode === "start") {
      start = clamp(value, 0, end - MIN_LEN);
    } else if (mode === "end") {
      end = clamp(value, start + MIN_LEN, duration);
    } else if (mode === "move") {
      const len = end - start;
      start = clamp(orig.start + value, 0, Math.max(0, duration - len));
      end = start + len;
    }
    return { start: roundMs(start), end: roundMs(end) };
  }

  class SegmentStore {
    constructor(duration = null) {
      this.duration = duration;
      this.items = [];
      this.nextId = 1;
      this.nameCounter = 0;
    }

    /** Ganti durasi (mis. pindah kualitas). Segmen yang lewat batas dipotong. */
    setDuration(duration) {
      this.duration = duration;
      for (const s of this.items) {
        if (s.end > duration) s.end = roundMs(duration);
        if (s.start > s.end - MIN_LEN) s.start = roundMs(Math.max(0, s.end - MIN_LEN));
      }
      this.items = this.items.filter((s) => s.end - s.start >= MIN_LEN - EPS);
    }

    list() {
      return this.items.map((s) => ({ ...s }));
    }

    get(id) {
      const s = this.items.find((x) => x.id === id);
      return s ? { ...s } : null;
    }

    add({ start, end, name } = {}) {
      start = roundMs(start);
      end = roundMs(end);
      const err = validateRange(start, end, this.duration);
      if (err) return { ok: false, error: err };
      const finalName = name == null ? `Klip ${this.nameCounter + 1}` : name.trim();
      const nameErr = validateName(finalName);
      if (nameErr) return { ok: false, error: nameErr };
      if (name == null) this.nameCounter++;
      const id = this.nextId++;
      const seg = { id, name: finalName, start, end, color: COLORS[(id - 1) % COLORS.length] };
      this.items.push(seg);
      return { ok: true, segment: { ...seg } };
    }

    update(id, patch) {
      const seg = this.items.find((x) => x.id === id);
      if (!seg) return { ok: false, error: "Segmen tidak ditemukan." };
      const next = { ...seg, ...patch };
      if ("start" in patch) next.start = roundMs(patch.start);
      if ("end" in patch) next.end = roundMs(patch.end);
      if ("name" in patch) {
        const nameErr = validateName(patch.name);
        if (nameErr) return { ok: false, error: nameErr };
        next.name = patch.name.trim();
      }
      const err = validateRange(next.start, next.end, this.duration);
      if (err) return { ok: false, error: err };
      Object.assign(seg, next);
      return { ok: true, segment: { ...seg } };
    }

    /**
     * Tambahkan segmen tersimpan ({name, start, end}); yang tidak valid untuk durasi ini dilewati
     * (end yang lewat durasi dipotong). Penomoran "Klip N" berikutnya melanjutkan yang terbesar.
     * Return jumlah segmen yang berhasil ditambahkan.
     */
    restore(saved) {
      let added = 0;
      for (const s of saved || []) {
        if (!s || typeof s.start !== "number" || typeof s.end !== "number") continue;
        const end = this.duration != null ? Math.min(s.end, this.duration) : s.end;
        const res = this.add({ start: s.start, end, name: String(s.name ?? "") });
        if (!res.ok) continue;
        added++;
        const m = /^Klip (\d+)$/.exec(res.segment.name);
        if (m) this.nameCounter = Math.max(this.nameCounter, Number(m[1]));
      }
      return added;
    }

    /** Bentuk ringkas untuk disimpan: [{name, start, end}] urut start. */
    toJSON() {
      return [...this.items]
        .sort((a, b) => a.start - b.start || a.id - b.id)
        .map(({ name, start, end }) => ({ name, start, end }));
    }

    remove(id) {
      const before = this.items.length;
      this.items = this.items.filter((x) => x.id !== id);
      return this.items.length < before;
    }

    overlaps() {
      return findOverlaps(this.items);
    }
  }

  const api = { MIN_LEN, MAX_NAME, COLORS, validateRange, validateName, findOverlaps, assignLanes, dragRange, SegmentStore };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Segments = api;
})(typeof window !== "undefined" ? window : globalThis);
