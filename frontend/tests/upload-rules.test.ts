import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { leftOutQuestion, roleLine, roleName, tooLong } from "../src/features/chat/roleNames.ts";
import { canTryAgain, EMPTY, howFar, MOST_BYTES, NotSent, photoName, STOPPED, whyNot, whyNotSent, WRONG_KIND } from "../src/lib/uploadRules.ts";

const answer = (status: number, detail?: any) => ({ response: { status, data: { detail } } });

test("a file is refused before it is sent, with the real reason", () => {
  assert.equal(whyNot("a.pdf", 120 * 1024 * 1024), "This file is too large (120 MB). The most is 100 MB.");
  assert.equal(whyNot("a.pdf", MOST_BYTES + 1), "This file is too large (101 MB). The most is 100 MB.");
  assert.equal(whyNot("a.pdf", MOST_BYTES), "");
  assert.equal(whyNot("table.xlsx", 5), WRONG_KIND);
  assert.equal(whyNot("noending", 5), WRONG_KIND);
  assert.equal(whyNot("a.PDF", 0), EMPTY);
  assert.equal(whyNot("a.docx"), "");
});

test("the limit is the same number on the server", () => {
  const server = readFileSync(new URL("../../backend/server.py", import.meta.url), "utf8");
  assert.match(server, /^FILE_MAX_BYTES = 100 \* 1024 \* 1024/m);
  assert.equal(MOST_BYTES, 100 * 1024 * 1024);
});

test("a refusal says its reason; trying again is offered only where it can help", () => {
  assert.equal(whyNotSent(new NotSent("", true)), "");
  assert.equal(whyNotSent(answer(413, "This file is too large (101 MB). The most is 100 MB.")), "This file is too large (101 MB). The most is 100 MB.");
  assert.match(whyNotSent({ request: {} }), /no internet/);
  assert.equal(whyNotSent(answer(403, "You are not a participant in this conversation"), true), "You are no longer in this group.");
  assert.match(whyNotSent(answer(403, "Asha is no longer in your study team. Start a new chat."), true), /^Asha is no longer/);
  assert.equal(whyNotSent(answer(503)), "The file was not sent. Try again in a moment.");
  assert.deepEqual([answer(503), {}, new NotSent(STOPPED), new NotSent(EMPTY), answer(400, "x"), answer(413)].map(canTryAgain), [true, true, true, false, false, false]);
});

test("how far a file is, and a photo's name", () => {
  assert.equal(howFar(45.4 * 1048576, 100 * 1048576), "45 of 100 MB");
  assert.equal(howFar(10, 500_000), "");
  assert.equal(photoName("IMG_1.HEIC", "image/jpeg"), "IMG_1.jpg");
  assert.equal(photoName("IMG_1.HEIC", undefined), "IMG_1.jpg");
  assert.equal(photoName("a.PNG", "image/png"), "a.PNG");
  assert.equal(photoName("anim.gif", "image/gif"), "anim.gif");
  assert.match(photoName(null, "image/png"), /^photo-\d+\.png$/);
});

test("one word for each role, and the length of a group's name", () => {
  assert.deepEqual(["site", "smo", "admin", "pi", "crc", "sponsor", "cro", "patient", ""].map((role) => roleName({ role, org_admin: true })),
    ["Administrator", "Administrator", "Administrator", "PI", "Study Coordinator", "Sponsor", "CRO", "Patient", ""]);
  assert.deepEqual(["site", "smo", "pi"].map((role) => roleName({ role })), ["Hospital office", "SMO office", "PI"]);
  assert.equal(roleLine({ role: "crc", organization: "Apollo Hospital" }), "Study Coordinator · Apollo Hospital");
  assert.equal(tooLong("name", "a".repeat(87)), "The name is too long: 87 of 80 letters.");
  assert.equal(tooLong("name", "a".repeat(80)), "");
  assert.equal(tooLong("description", "a".repeat(281)), "The description is too long: 281 of 280 letters.");
});

test("who cannot be in the new group is named, with the reason", () => {
  const ramesh = { id: "1", name: "Ramesh Gupta", reason: "no longer works here" };
  assert.deepEqual(leftOutQuestion([ramesh], 2), { title: "Ramesh Gupta cannot be added", message: "This person no longer works here.\n\nMake the group with the other 2 people?" });
  assert.match(leftOutQuestion([ramesh, { id: "2", name: "Asha", reason: "is not your patient any more" }], 1).message, /^Ramesh Gupta no longer works here\.\nAsha is not your patient any more\.\n\nMake the group with the other person\?$/);
  assert.match(leftOutQuestion([ramesh], 0).message, /no group is made/);
});
