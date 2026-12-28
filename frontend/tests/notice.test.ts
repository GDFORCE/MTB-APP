import assert from "node:assert/strict";
import test from "node:test";
import { fullWhen, grouped, lookOf, readUntil, shortWhen, targetOf, unreadOnly } from "../src/notifications/notice.ts";
import { groupOf } from "../src/features/sponsor/notices.ts";

const NOW = new Date(2026, 11, 22, 19, 30), at = (d: number, h: number, y = 2026) => new Date(y, 11, d, h, 9).toISOString();
const n = (x: object) => ({ id: "1", title: "T", ...x });

test("groups and times follow this phone's day", () => {
  const items = [n({ created_at: at(22, 0) }), n({ created_at: at(21, 23) }), n({ created_at: at(20, 23) }), n({ created_at: at(31, 8, 2025) })];
  assert.deepEqual(grouped(items, NOW).map((g) => [g.group, g.items.length]), [["Today", 1], ["Yesterday", 1], ["Earlier", 2]]);
  assert.deepEqual(items.map((i) => shortWhen(i.created_at, NOW)), ["12:09 am", "11:09 pm", "20 Dec", "31 Dec 2025"]);
  assert.equal(fullWhen(at(20, 23), NOW), "20 Dec, 11:09 pm");
  assert.equal(grouped([n({})], NOW)[0].group, "Earlier");
});

test("a read notice leaves the list; Read all stops at the newest one shown", () => {
  assert.deepEqual(unreadOnly([n({ id: "a", read: true }), n({ id: "b" }), n({ id: "c", read: false })]).map((x: any) => x.id), ["b", "c"]);
  assert.deepEqual(unreadOnly(null), []);
  assert.equal(readUntil([n({ created_at: at(22, 9) }), n({ created_at: at(22, 11) }), n({})]).until, at(22, 11));
  assert.equal(readUntil([]).until, undefined);
});

test("a notice opens its own screen and names the patient", () => {
  const route = "/(app)/clinical/brief-patient", label = (body: string) => targetOf(n({ route, params: { id: "p" }, body }), "pi")?.label;
  assert.equal(label("Dose hold on 22 Dec logged for Subject 014 (Ravi K) by Meena."), "Open Patient 014");
  assert.equal(label("Subject 1001-014: last day for Week 4."), "Open Patient 1001-014");
  assert.equal(label("Logged for Subject 014."), "Open Patient 014");
  assert.equal(label("A patient (Ravi) missed two visits."), "Open the patient");
  assert.deepEqual(targetOf(n({ route, params: { id: "p" } }), "pi")?.params, { id: "p" });
});

test("older notices open what they did before; an announcement opens nothing", () => {
  assert.equal(targetOf(n({ kind: "reminder", logical_key: "brief:V3#2" }), "patient")?.params.id, "V3#2");
  assert.equal(targetOf(n({ kind: "reminder" }), "crc")?.pathname, "/(app)/clinical/action-board");
  assert.equal(targetOf(n({ kind: "trial_access_request" }), "sponsor"), null);
  const old = targetOf(n({ kind: "trial_access_request", route: "/(app)/org-admin/trial-access-requests", trial_id: "t1" }), "pi");
  assert.deepEqual([old?.pathname, old?.params.id, old?.label], ["/(app)/clinical/trial-summary", "t1", "Open the trial"]);
  assert.equal(targetOf(n({ route: "/(app)/clinical/team-request", params: { id: "7" } }), "crc")?.label, "Open the request");
  assert.equal(targetOf(n({ kind: "broadcast" }), "pi"), null);
});

test("a cancelled ownership transfer has nothing to open; the request and the admin's own notice do", () => {
  const kind = "ownership_transfer";
  assert.equal(targetOf(n({ kind, title: "Ownership transfer cancelled · City Hospital" }), "crc"), null);
  assert.equal(targetOf(n({ kind, title: "Ownership transfer · City Hospital", route: "/(app)/ownership-transfer" }), "crc")?.label, "Open the request");
  assert.equal(targetOf(n({ kind, title: "Ownership transfer cancelled · City Hospital", route: "/(app)/clinical/team" }), "pi")?.label, "Open Organization Members");
});

test("My profile, a support request and invited patients each get their own button", () => {
  const label = (route: string) => targetOf(n({ route }), "pi")?.label;
  assert.equal(label("/(app)/clinical/profile/edit"), "Open my profile");
  for (const route of ["/(app)/clinical/profile/help", "/(app)/patient/profile", "/(app)/admin/tickets"]) assert.equal(label(route), "Open the support request");
  assert.equal(label("/(app)/clinical/invited-patients"), "Open invited patients");
});

test("urgent wins over the kind", () => {
  assert.equal(lookOf(n({ code: "S10", urgent: true })), "urgent");
  assert.deepEqual(["S2", "S8", "S13", "T1"].map((code) => lookOf(n({ code }))), ["visit", "patient", "trial", "support"]);
});

test("a patient's notice names the study it is about; staff notices do not change", () => {
  const route = "/(app)/patient/visit-detail", params = { id: "V3#1" };
  assert.deepEqual(targetOf(n({ route, params: { ...params, patient: "a" }, patient_id: "b" }), "patient")?.params, { id: "V3#1", patient: "a" });
  assert.deepEqual(targetOf(n({ route, params, patient_id: "b" }), "patient")?.params, { id: "V3#1", patient: "b" });   // sent before 25 Dec 2026
  assert.deepEqual(targetOf(n({ route: "/(app)/clinical/brief-patient", params: { id: "p" }, patient_id: "p" }), "pi")?.params, { id: "p" });
});

test("a hospital's PI joined: under Sites, and it opens that hospital", () => {
  const notice = n({ code: "S25", kind: "alert", route: "/(app)/sponsor/sites", params: { siteId: "h1" } });
  assert.equal(groupOf(notice), "Sites");
  assert.deepEqual(targetOf(notice, "cro"), { pathname: "/(app)/sponsor/sites", params: { siteId: "h1" }, label: "Open the hospital" });
});
