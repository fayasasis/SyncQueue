import assert from "node:assert/strict";
import { test } from "node:test";
import { applyChatEvents, vibeNote } from "../static/js/room/chat.js";

const chat = (id, body = `m${id}`) => ({ type: "CHAT", payload: { id, body } });

test("chat events merge in id order without duplicates and honor hides", () => {
  let { messages, added } = applyChatEvents(new Map(), [chat(3), chat(1), chat(3)]);
  assert.deepEqual([...messages.keys()], [1, 3]);
  assert.equal(added, 2);
  ({ messages, added } = applyChatEvents(messages, [chat(2), { type: "CHAT_HIDDEN", payload: { message_id: 1 } }]));
  assert.deepEqual([...messages.keys()], [2, 3]);
  assert.equal(added, 1);
});

test("dj requests get a note; plain chat does not", () => {
  assert.equal(vibeNote({ vibe: null }), null);
  assert.match(vibeNote({ vibe: { energy: 1 }, vibe_text: "more energy" }), /noted: more energy/);
  assert.match(vibeNote({ vibe: {}, vibe_text: "" }), /didn't catch/);
});
