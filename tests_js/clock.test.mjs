import assert from "node:assert/strict";
import { test } from "node:test";
import { createClock } from "../static/js/core/clock.js";

test("offset comes from the minimum-RTT sample", () => {
  const clock = createClock({ now: () => 10_000 });
  clock.addSample(11_000, 400, 10_000); // offset = 11000 - (10000 - 200) = 1200
  clock.addSample(10_550, 100, 10_000); // offset = 10550 - (10000 - 50) = 600 (best rtt)
  clock.addSample(12_000, 300, 10_000);
  assert.equal(clock.offset(), 600);
  assert.equal(clock.bestRtt(), 100);
  assert.equal(clock.serverNow(), 10_600);
});

test("samples with RTT above 1500 ms are discarded", () => {
  const clock = createClock();
  assert.equal(clock.addSample(5_000, 1_600, 1_000), false);
  assert.equal(clock.size, 0);
  assert.equal(clock.offset(), 0);
});

test("keeps a rolling window of 8 samples", () => {
  const clock = createClock();
  clock.addSample(1_000, 10, 1_000); // best, but will roll out
  for (let i = 0; i < 8; i++) clock.addSample(2_000, 50, 1_000);
  assert.equal(clock.size, 8);
  assert.equal(clock.bestRtt(), 50);
  assert.equal(clock.offset(), 2_000 - (1_000 - 25));
});
