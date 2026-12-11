const test = require("node:test");
const assert = require("node:assert/strict");
const T = require("../../ui/lib/timestamps.js");

test("parseLine: berbagai format", () => {
  assert.deepEqual(T.parseLine("02:39 Gol Menalo"), { start: 159, end: null, name: "Gol Menalo" });
  assert.deepEqual(T.parseLine("1:02:03 - Babak kedua"), { start: 3723, end: null, name: "Babak kedua" });
  assert.deepEqual(T.parseLine("12:05-12:30 Kartu merah"), { start: 725, end: 750, name: "Kartu merah" });
  assert.deepEqual(T.parseLine("12:05 – 12:30 | Kartu merah"), { start: 725, end: 750, name: "Kartu merah" });
  assert.deepEqual(T.parseLine("12:05 sampai 12:30.5 Penalti"), { start: 725, end: 750.5, name: "Penalti" });
  assert.deepEqual(T.parseLine("3. [00:45] Intro"), { start: 45, end: null, name: "Intro" });
  assert.deepEqual(T.parseLine("• (1:15) Highlight"), { start: 75, end: null, name: "Highlight" });
  assert.deepEqual(T.parseLine("Gol Menalo 02:39"), { start: 159, end: null, name: "Gol Menalo" });
  assert.deepEqual(T.parseLine("0:05"), { start: 5, end: null, name: null });
  // dua timestamp tanpa pemisah rentang: yang kedua bagian dari nama
  assert.equal(T.parseLine("1:00 ulangan dari 0:30").end, null);
});

test("parseLine: bukan timestamp", () => {
  for (const s of ["", "Skor 2-1 untuk Persib", "versi 1.2.3", "jam 12.30", "99:99 aneh", "rasio 16:9:1"]) {
    assert.equal(T.parseLine(s), null, s);
  }
});

test("mode chapter: sampai timestamp berikutnya, terakhir sampai durasi", () => {
  const text = "Daftar momen:\n0:00 Kickoff\n02:39 Gol Menalo\n\n10:00 Babak kedua\nterima kasih!";
  const r = T.parseTimestamps(text, { mode: "chapter", duration: 900 });
  assert.equal(r.found, 3);
  assert.deepEqual(r.segments, [
    { start: 0, end: 159, name: "Kickoff" },
    { start: 159, end: 600, name: "Gol Menalo" },
    { start: 600, end: 900, name: "Babak kedua" },
  ]);
  assert.deepEqual(r.errors, []);
});

test("mode around: sebelum & sesudah, dipotong ke 0 dan durasi", () => {
  const r = T.parseTimestamps("0:03 Awal\n02:39 Gol\n14:58 Akhir", { mode: "around", before: 10, after: 5, duration: 900 });
  assert.deepEqual(r.segments, [
    { start: 0, end: 8, name: "Awal" },
    { start: 149, end: 164, name: "Gol" },
    { start: 888, end: 900, name: "Akhir" },
  ]);
});

test("rentang dipakai apa adanya; error dilaporkan per baris", () => {
  const r = T.parseTimestamps("1:00-1:30 A\n2:00-1:50 Terbalik\n20:00 Lewat\n5:00-25:00 Dipotong", { duration: 900 });
  assert.deepEqual(r.segments, [{ start: 60, end: 90, name: "A" }, { start: 300, end: 900, name: "Dipotong" }]);
  assert.deepEqual(r.errors.map((e) => e.line), [2, 3]);
});

test("chapter tanpa durasi: timestamp terakhir error", () => {
  const r = T.parseTimestamps("0:00 A\n1:00 B", { mode: "chapter" });
  assert.equal(r.segments.length, 1);
  assert.equal(r.errors[0].line, 2);
});

test("chaptersToText bolak-balik", () => {
  const ch = [{ start: 0, end: 159.5, title: "Intro" }, { start: 159.5, end: 3725, title: "Isi" }];
  const text = T.chaptersToText(ch);
  assert.equal(text, "0:00-2:39.5 Intro\n2:39.5-1:02:05 Isi");
  assert.deepEqual(T.parseTimestamps(text, { duration: 4000 }).segments,
    [{ start: 0, end: 159.5, name: "Intro" }, { start: 159.5, end: 3725, name: "Isi" }]);
});
