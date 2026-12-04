import assert from "node:assert/strict";
import { test } from "node:test";
import { decide, ewma, expectedSeconds } from "../static/js/player/drift.js";

const base = { supportsRate: true, now: 100_000, seekComp: 0.15 };

test("large drift seeks with latency compensation", () => {
  assert.deepEqual(decide({ ...base, expected: 30, actual: 27.5 }), { action: "seek", to: 30.15, drift: -2.5 });
});

test("medium drift nudges playback rate toward the server", () => {
  assert.equal(decide({ ...base, expected: 30, actual: 30.6 }).rate, 0.97);
  assert.equal(decide({ ...base, expected: 30, actual: 29.4 }).rate, 1.03);
});

test("tiny drift resets the rate; the dead zone does nothing", () => {
  assert.deepEqual(decide({ ...base, expected: 30, actual: 30.05 }).rate, 1.0);
  assert.equal(decide({ ...base, expected: 30, actual: 30.2 }).action, "none");
});

test("YouTube is seek-only with a 5 s cooldown", () => {
  const yt = { ...base, supportsRate: false, expected: 30, actual: 28.5 };
  assert.equal(decide({ ...yt, lastSeekAt: 96_000 }).action, "none");
  assert.equal(decide({ ...yt, lastSeekAt: 90_000 }).action, "seek");
  assert.equal(decide({ ...yt, actual: 29.5, lastSeekAt: 0 }).action, "none");
});

test("ewma and expected position", () => {
  assert.equal(ewma(null, 0.2), 0.2);
  assert.ok(Math.abs(ewma(0.1, 0.2) - 0.13) < 1e-9);
  assert.equal(expectedSeconds({ state: "PLAYING", started_at_ms: 1_000 }, 43_300), 42.3);
  assert.equal(expectedSeconds({ state: "PAUSED", paused_offset_ms: 42_300 }, 99_999), 42.3);
});
