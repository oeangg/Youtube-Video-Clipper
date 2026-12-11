// Jalankan: node --test tests/js/
const test = require("node:test");
const assert = require("node:assert/strict");
const { formatTime, parseTime, roundMs, formatShort } = require("../../ui/lib/timeutil.js");
const S = require("../../ui/lib/segments.js");

test("formatTime", () => {
  assert.equal(formatTime(0), "00:00:00.000");
  assert.equal(formatTime(83.5), "00:01:23.500");
  assert.equal(formatTime(3725.0456), "01:02:05.046");
  assert.equal(formatTime(59.9996), "00:01:00.000");
  assert.equal(formatTime(-3), "00:00:00.000");
  assert.equal(formatTime(NaN), "00:00:00.000");
  assert.equal(formatTime(83.5, false), "00:01:23");
});

test("formatShort", () => {
  assert.equal(formatShort(65), "1:05");
  assert.equal(formatShort(3723, true), "1:02:03");
});

test("parseTime: format yang diterima", () => {
  assert.equal(parseTime("00:01:23.500"), 83.5);
  assert.equal(parseTime("1:23.5"), 83.5);
  assert.equal(parseTime("83.5"), 83.5);
  assert.equal(parseTime("83,5"), 83.5);
  assert.equal(parseTime(" 01:02:05.046 "), 3725.046);
  assert.equal(parseTime("90"), 90);
  assert.equal(parseTime(".25"), 0.25);
  assert.equal(parseTime("0:00:01.23456"), 1.235);
  assert.equal(parseTime("2:00:00"), 7200);
});

test("parseTime: format yang ditolak", () => {
  for (const bad of ["", "  ", "abc", "1:2:3:4", "1:60", "1:61:00", "-5", "1:-2", "1.2.3", "1::2", null, undefined, 5]) {
    assert.equal(parseTime(bad), null, `seharusnya ditolak: ${bad}`);
  }
});

test("parseTime(formatTime(x)) bolak-balik", () => {
  for (const x of [0, 0.001, 1.5, 59.999, 61.25, 3599.999, 7384.12]) {
    assert.equal(parseTime(formatTime(x)), roundMs(x));
  }
});

test("validateRange", () => {
  assert.equal(S.validateRange(1, 5, 10), null);
  assert.equal(S.validateRange(0, 10, 10), null);
  assert.match(S.validateRange(5, 5, 10), /lebih kecil/);
  assert.match(S.validateRange(6, 5, 10), /lebih kecil/);
  assert.match(S.validateRange(1, 10.5, 10), /melebihi durasi/);
  assert.match(S.validateRange(10, 11, 10), /Start melebihi/);
  assert.match(S.validateRange(-1, 5, 10), /negatif/);
  assert.match(S.validateRange(1, 1.05, 10), /minimal/);
  assert.match(S.validateRange(null, 5, 10), /tidak valid/);
});

test("SegmentStore: add, nama default, update, remove", () => {
  const st = new S.SegmentStore(100);
  const a = st.add({ start: 0, end: 10 });
  assert.ok(a.ok);
  assert.equal(a.segment.name, "Klip 1");
  const b = st.add({ start: 20.12345, end: 30 });
  assert.equal(b.segment.name, "Klip 2");
  assert.equal(b.segment.start, 20.123);
  assert.notEqual(a.segment.color, b.segment.color);

  assert.equal(st.add({ start: 50, end: 40 }).ok, false);
  assert.equal(st.add({ start: 90, end: 101 }).ok, false);
  assert.equal(st.list().length, 2);

  assert.ok(st.update(a.segment.id, { name: "  Intro  " }).ok);
  assert.equal(st.get(a.segment.id).name, "Intro");
  assert.equal(st.update(a.segment.id, { name: "   " }).ok, false);
  assert.equal(st.update(a.segment.id, { start: 15 }).ok, false); // start > end
  assert.equal(st.get(a.segment.id).start, 0); // tidak berubah kalau gagal
  assert.ok(st.update(a.segment.id, { end: 25 }).ok);

  assert.ok(st.remove(a.segment.id));
  assert.equal(st.remove(a.segment.id), false);
  assert.equal(st.add({ start: 1, end: 2 }).segment.name, "Klip 3");
});

test("findOverlaps & assignLanes", () => {
  const segs = [
    { id: 1, start: 0, end: 10 },
    { id: 2, start: 5, end: 15 },
    { id: 3, start: 15, end: 20 }, // hanya bersinggungan dengan 2
    { id: 4, start: 1, end: 3 },
  ];
  const ov = S.findOverlaps(segs);
  assert.deepEqual([...ov.keys()].sort(), [1, 2, 4]);
  assert.deepEqual(ov.get(1).sort(), [2, 4]);
  assert.equal(ov.has(3), false);

  const { lanes, count } = S.assignLanes(segs);
  // 1 -> lane 0; 4 (1–3) -> lane 1; 2 (5–15) muat di lane 1 setelah 4; 3 (15–20) kembali ke lane 0
  assert.equal(count, 2);
  assert.equal(lanes.get(1), 0);
  assert.equal(lanes.get(4), 1);
  assert.equal(lanes.get(2), 1);
  assert.equal(lanes.get(3), 0);
  assert.equal(S.assignLanes([]).count, 1);
});

test("dragRange selalu valid", () => {
  const o = { start: 10, end: 20 };
  assert.deepEqual(S.dragRange(o, "start", 5, 100), { start: 5, end: 20 });
  assert.deepEqual(S.dragRange(o, "start", 25, 100), { start: 19.9, end: 20 });
  assert.deepEqual(S.dragRange(o, "start", -3, 100), { start: 0, end: 20 });
  assert.deepEqual(S.dragRange(o, "end", 150, 100), { start: 10, end: 100 });
  assert.deepEqual(S.dragRange(o, "end", 2, 100), { start: 10, end: 10.1 });
  assert.deepEqual(S.dragRange(o, "move", 5, 100), { start: 15, end: 25 });
  assert.deepEqual(S.dragRange(o, "move", 500, 100), { start: 90, end: 100 });
  assert.deepEqual(S.dragRange(o, "move", -50, 100), { start: 0, end: 10 });
});

test("setDuration memotong segmen yang lewat batas", () => {
  const st = new S.SegmentStore(100);
  st.add({ start: 90, end: 100 });
  st.add({ start: 99.95, end: 100 });
  st.add({ start: 10, end: 20 });
  st.setDuration(95.5);
  const list = st.list();
  assert.equal(list.length, 2);
  assert.deepEqual([list[0].start, list[0].end], [90, 95.5]);
});

test("SegmentStore.restore & toJSON", () => {
  const st = new S.SegmentStore(100);
  const added = st.restore([
    { name: "Klip 7", start: 50, end: 60 },
    { name: "Intro", start: 0, end: 5 },
    { name: "Lewat", start: 95, end: 130 },   // end dipotong ke durasi
    { name: "Di luar", start: 120, end: 130 }, // start lewat durasi: dilewati
    { name: "", start: 1, end: 2 },            // nama kosong: dilewati
    { start: "x", end: 2 },
  ]);
  assert.equal(added, 3);
  assert.deepEqual(st.toJSON(), [
    { name: "Intro", start: 0, end: 5 },
    { name: "Klip 7", start: 50, end: 60 },
    { name: "Lewat", start: 95, end: 100 },
  ]);
  assert.equal(st.add({ start: 10, end: 20 }).segment.name, "Klip 8"); // lanjut dari nomor terbesar
});
