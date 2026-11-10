import test from "node:test";
import assert from "node:assert/strict";
import { focusedRange, rangeExcursions } from "./chartRanges.js";

const recording = (values, key) => values.map((value, i) => ({
  elapsed_s: i * 5, distance_m: i * 20, [key]: value,
}));

test("typical pace remains detailed despite brief slowdowns", () => {
  const points = recording(Array.from({ length: 101 }, (_, i) => 330 + (i % 7) * 10), "pace_s_km");
  points[50].pace_s_km = 1500;
  const original = structuredClone(points);
  const range = focusedRange(points, "pace_s_km");
  assert.ok(range.low <= 330 && range.high >= 390);
  assert.ok(range.high - range.low <= 150);
  assert.deepEqual(points, original);
});

test("heart rate excludes brief extremes on both sides", () => {
  const points = recording(Array.from({ length: 101 }, (_, i) => 155 + i % 11), "hr");
  points[10].hr = 80;
  points[90].hr = 220;
  const range = focusedRange(points, "hr");
  assert.ok(range.low <= 155 && range.high >= 165);
  assert.ok(range.low > 80 && range.high < 220);
  assert.ok(range.high - range.low >= 20);
});

test("sustained interval pace ranges remain visible", () => {
  const points = recording(Array.from({ length: 100 }, (_, i) => i % 10 < 6 ? 300 : 480), "pace_s_km");
  const range = focusedRange(points, "pace_s_km");
  assert.ok(range.low <= 300 && range.high >= 480);
});

test("irregular recording uses duration instead of sample count", () => {
  const points = [
    ...Array.from({ length: 50 }, (_, i) => ({ elapsed_s: i, hr: 90 })),
    ...Array.from({ length: 20 }, (_, i) => ({ elapsed_s: 50 + i * 30, hr: 160 })),
  ];
  assert.ok(focusedRange(points, "hr").low > 90);
});

test("missing, constant and sparse recordings have safe ranges", () => {
  assert.equal(focusedRange([], "hr"), null);
  assert.equal(focusedRange(recording([null, 0, NaN, Infinity], "hr"), "hr"), null);
  for (const [key, value, minimum] of [["hr", 160, 20], ["pace_s_km", 360, 60]]) {
    const range = focusedRange(recording([value], key), key);
    assert.ok(range.low < value && range.high > value);
    assert.ok(range.high - range.low >= minimum);
  }
});

test("markers group excursions, select extremes, and respect missing data and gaps", () => {
  const points = recording([160, 80, 70, 160, 220, null, 230, 240], "hr");
  points[7].elapsed_s = 120;
  assert.deepEqual(rangeExcursions(points, "hr", "distance_m", 140, 180), [
    { side: "low", index: 2, count: 2 },
    { side: "high", index: 4, count: 1 },
    { side: "high", index: 6, count: 1 },
    { side: "high", index: 7, count: 1 },
  ]);
});
