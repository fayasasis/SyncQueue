import assert from "node:assert/strict";
import { test } from "node:test";
import { mergeEvents } from "../static/js/core/store.js";
import { backoff, nextInterval } from "../static/js/room/roomSync.js";

test("poll interval adapts to visibility, votes and track end", () => {
  const playing = { playback: { state: "PLAYING", started_at_ms: 0, duration_ms: 60_000 } };
  assert.equal(nextInterval(playing, 10_000, true), 6000);
  assert.equal(nextInterval({ ...playing, skip: { votes: 1 } }, 10_000, false), 1000);
  assert.equal(nextInterval(playing, 56_000, false), 1000);
  assert.equal(nextInterval(playing, 10_000, false), 2000);
});

test("exponential backoff caps at 8 s", () => {
  assert.deepEqual([1, 2, 3, 4, 5].map(backoff), [2000, 4000, 8000, 8000, 8000]);
});

test("events merge without duplicates and keep the newest 100", () => {
  const a = [{ id: 1 }, { id: 2 }];
  assert.deepEqual(mergeEvents(a, [{ id: 2 }, { id: 3 }]).map((e) => e.id), [1, 2, 3]);
  const many = Array.from({ length: 150 }, (_, i) => ({ id: i }));
  assert.equal(mergeEvents([], many).length, 100);
  assert.equal(mergeEvents(a, []), a);
});
