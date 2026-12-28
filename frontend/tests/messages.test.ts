import test from "node:test";
import assert from "node:assert/strict";
import { closeMessage, currentMessage, DONE_MS, notLoaded, pageChanged, placeOf, refused, say, solved, tryAgain } from "../src/lib/messages.ts";

test("it lies under the header, and at the very top once the header is scrolled away", () => {
  assert.equal(placeOf(100, 30), 110);
  assert.equal(placeOf(35, 30), 45);        // half scrolled away
  assert.equal(placeOf(-400, 30), 38);      // never in the middle of the page
  assert.equal(placeOf(null, 30), 38);      // a page without a header
});

test("a success leaves by itself, a failure stays", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  say("Settings saved.");
  assert.equal(currentMessage()?.tone, "done");
  t.mock.timers.tick(DONE_MS);
  assert.equal(currentMessage(), null);
  refused("Couldn't save.");
  t.mock.timers.tick(60_000);
  assert.equal(currentMessage()?.text, "Couldn't save.");
  closeMessage();
  assert.equal(currentMessage(), null);
});

test("an older success does not take a newer message away", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  say("First.");
  t.mock.timers.tick(DONE_MS - 10);
  refused("Second.");
  t.mock.timers.tick(DONE_MS);
  assert.equal(currentMessage()?.text, "Second.");
  closeMessage();
});

test("a failure goes when it is solved, and Try again runs what it was about", () => {
  let tried = 0;
  notLoaded("Couldn't load the newest list.", { key: "list", again: () => { tried += 1; } });
  solved("other");
  assert.ok(currentMessage());
  tryAgain();
  assert.equal(tried, 1);
  assert.equal(currentMessage(), null);
  notLoaded("Couldn't load the newest list.", { key: "list" });
  solved("list");
  assert.equal(currentMessage(), null);
});

test("another page: an old failure goes, one said on the way there stays", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now: 1_000_000 });
  refused("Dr Kiran Das is the administrator now.");
  t.mock.timers.tick(300);
  pageChanged();
  assert.ok(currentMessage());
  t.mock.timers.tick(5000);
  pageChanged();
  assert.equal(currentMessage(), null);
});
