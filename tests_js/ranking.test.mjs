import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { compareQueue, rankQueue } from "../static/js/core/ranking.js";

const fixture = JSON.parse(readFileSync(new URL("./fixtures/ranking.json", import.meta.url), "utf8"));

test("JS comparator matches the shared Python RANK_ORDER fixture", () => {
  const order = [...fixture.items].sort(compareQueue).map((i) => i.id);
  assert.deepEqual(order, fixture.expected_order);
});

test("rankQueue assigns 1-based ranks without mutating input", () => {
  const ranked = rankQueue(fixture.items);
  assert.deepEqual(ranked.map((i) => i.rank), fixture.items.map((_, i) => i + 1));
  assert.equal(fixture.items[0].rank, undefined);
});
