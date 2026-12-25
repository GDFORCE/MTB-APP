import assert from "node:assert/strict";
import test from "node:test";
import { mayOpen } from "../src/navigation/roleScreens.ts";
import { isLinkScreen } from "../src/navigation/linkScreens.ts";

const ROLES = ["patient", "pi", "crc", "smo", "site", "sponsor", "cro", "admin"];
const who = (group: string, screen?: string, org_admin = false) => ROLES.filter((role) => mayOpen({ role, org_admin }, group, screen)).join(" ");

test("each role's own pages open only for that role", () => {
  assert.equal(who("patient", "dashboard"), "patient");
  assert.equal(who("pi", "dashboard"), "pi smo");
  assert.equal(who("crc", "dashboard"), "crc");
  assert.equal(who("site", "dashboard"), "site");
  assert.equal(who("admin", "users"), "admin");
  for (const screen of ["dashboard", "trials", "sites", "patients", "principal-investigators", "profile"]) assert.equal(who("sponsor", screen), "sponsor cro");
});

test("shared pages stay open", () => {
  for (const group of ["chat", "conversation", "conversations", "notifications", "data-policy"]) assert.equal(who(group), ROLES.join(" "));
  for (const screen of ["trial-summary", "team", "team-member", "invite-member", "profile", "schedule-review", "patient-schedule"]) assert.equal(who("clinical", screen), "pi crc smo site sponsor cro");
  for (const screen of ["brief-review", "protocol-schedule", "schedule-versions"]) assert.equal(who("sponsor", screen), "pi crc smo site sponsor cro");
  assert.equal(who("clinical", "calendar-settings"), "patient pi crc smo site sponsor cro");
  assert.equal(who("ownership-transfer"), "pi crc smo site sponsor cro");
});

test("hospital pages do not open for a sponsor, and a CRC does not start a trial", () => {
  for (const screen of ["patients", "my-trials", "add-patient", "brief-patient", "team-calendar", "action-board"]) assert.equal(who("clinical", screen), "pi crc smo site");
  assert.equal(who("clinical", "invited-patients"), "pi crc");
  assert.equal(who("sponsor", "add-trial"), "pi smo site sponsor cro");
});

test("the organization admin page is for its administrator", () => {
  assert.equal(who("org-admin", "smo"), "");
  assert.equal(who("org-admin", "smo", true), "pi crc smo site");
  assert.equal(who("org-admin", "sponsor", true), "sponsor cro");
  assert.equal(who("org-admin", "trial-access-requests"), "pi crc smo site sponsor cro");
});

test("password and invitation links work without a session", () => {
  assert.equal(isLinkScreen(["(auth)", "reset-password"]), true);
  assert.equal(isLinkScreen(["invite", "[token]"]), true);
  assert.equal(isLinkScreen(["(auth)", "sign-in"]), false);
  assert.equal(isLinkScreen([]), false);
});
