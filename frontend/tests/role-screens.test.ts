import assert from "node:assert/strict";
import test from "node:test";
import { insteadOf, mayOpen } from "../src/navigation/roleScreens.ts";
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
  for (const screen of ["trial-summary", "profile", "schedule-review", "patient-schedule"]) assert.equal(who("clinical", screen), "pi crc smo site sponsor cro");
  for (const screen of ["brief-review", "protocol-schedule", "schedule-versions"]) assert.equal(who("sponsor", screen), "pi crc smo site sponsor cro");
  assert.equal(who("clinical", "calendar-settings"), "patient pi crc smo site sponsor cro");
  assert.equal(who("ownership-transfer"), "pi crc smo site sponsor cro");
});

test("hospital pages do not open for a sponsor, and only a PI or an administrator starts a trial", () => {
  for (const screen of ["patients", "my-trials", "brief-patient", "team-calendar", "action-board"]) assert.equal(who("clinical", screen), "pi crc smo site");
  assert.equal(who("clinical", "invited-patients"), "pi crc");
  assert.equal(who("sponsor", "add-trial"), "pi sponsor cro");
  assert.equal(who("sponsor", "add-trial", true), "pi crc smo site sponsor cro");
});

test("the two old pages nobody uses go Home for everyone", () => {
  assert.equal(who("dashboard"), "");
  assert.equal(who("clinical", "invite-patient", true), "");
  for (const role of ROLES) assert.equal(insteadOf({ role }, "dashboard"), "/");
});

test("the organization admin page is for its administrator", () => {
  assert.equal(who("org-admin", "smo"), "");
  assert.equal(who("org-admin", "smo", true), "pi crc smo site");
  assert.equal(who("org-admin", "sponsor", true), "sponsor cro");
  assert.equal(who("org-admin", "trial-access-requests"), "pi crc smo site sponsor cro");
  assert.equal(who("org-admin", "who-may-get-in"), "");
  assert.equal(who("org-admin", "who-may-get-in", true), "pi crc smo site sponsor cro");
  assert.equal(who("clinical", "invite-member"), "pi crc");
  for (const screen of ["team", "team-member"]) {
    assert.equal(who("clinical", screen), "");
    assert.equal(who("clinical", screen, true), "pi crc smo site sponsor cro");
  }
  assert.equal(who("crc", "pis"), "crc");
  assert.equal(who("clinical", "team-request"), "pi crc smo site");
  assert.equal(who("clinical", "invite-member", true), "pi crc smo site sponsor cro");
  assert.equal(who("clinical", "add-patient"), "pi crc");
  assert.equal(who("clinical", "add-patient", true), "pi crc smo site");
});

test("a former administrator is taken from an administrator's page to Me, everyone else goes Home", () => {
  assert.equal(insteadOf({ role: "site" }, "org-admin", "site"), "/(app)/clinical/profile");
  assert.equal(insteadOf({ role: "pi" }, "clinical", "invite-member"), "/(app)/clinical/profile");
  assert.equal(insteadOf({ role: "cro" }, "org-admin", "sponsor"), "/(app)/sponsor/profile");
  assert.equal(insteadOf({ role: "crc" }, "admin", "users"), "/");
  assert.equal(insteadOf({ role: "patient" }, "org-admin", "site"), "/");
});

test("password and invitation links work without a session", () => {
  assert.equal(isLinkScreen(["(auth)", "reset-password"]), true);
  assert.equal(isLinkScreen(["invite", "[token]"]), true);
  assert.equal(isLinkScreen(["(auth)", "sign-in"]), false);
  assert.equal(isLinkScreen([]), false);
});
