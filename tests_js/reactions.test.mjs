import assert from "node:assert/strict";
import { test } from "node:test";
import { burstsToShow } from "../static/js/room/reactions.js";
import { splitEvents } from "../static/js/room/roomSync.js";

const ev = (id, actor_id, at_ms, emoji = "FIRE") => ({ id, type: "REACTION", actor_id, at_ms, payload: { emoji } });

test("only fresh, unseen bursts from other people animate", () => {
  const events = [
    ev(1, 7, 9_000), // mine: already animated locally on tap
    ev(2, 8, 9_500),
    ev(3, 8, 1_000), // stale: catching up after a hidden tab
    ev(4, 8, 9_800, "POOP"), // unknown emoji
    ev(5, 9, 9_900),
  ];
  const shown = burstsToShow(events, { seen: new Set([5]), me: 7, serverNow: 10_000 });
  assert.deepEqual(shown.map((e) => e.id), [2]);
});

test("reaction events are split from the activity history", () => {
  const { bursts, rest } = splitEvents([ev(1, 1, 0), { id: 2, type: "QUEUED" }, ev(3, 1, 0)]);
  assert.deepEqual(bursts.map((e) => e.id), [1, 3]);
  assert.deepEqual(rest.map((e) => e.id), [2]);
});
