import assert from "node:assert/strict";
import test from "node:test";
import { alreadyThere, changeSite, confirmSite, otherHospital, piKey, saveLabel, siteProblems, siteState, stateCounts, toFileSite, toSave } from "../src/features/sponsor/siteFile.ts";

const row = (changes = {}, key = "1") => toFileSite({ name: "Apollo  Hospital", pi_name: "Dr. Meera Rao", pi_email: " Meera@Apollo.com ", pi_phone: "+91 98480 22338", city: "Hyderabad", target_enrollment: "40", ...changes }, key);

test("a row of the file becomes a form that can be saved as it is", () => {
  const site = row({ hospital_type: "govt" });
  assert.deepEqual([site.name, site.pi_email, site.pi_phone, site.hospital_type], ["Apollo Hospital", "meera@apollo.com", "9848022338", "Government"]);
  assert.deepEqual(siteProblems(site, [site]), {});
  assert.equal(siteState(site, [site]), "ready");
  assert.deepEqual([row().hospital_type, row({ hospital_type: "private" }).hospital_type], ["", "Private"]);
  assert.deepEqual(Object.keys(toSave(site)).includes("check") || Object.keys(toSave(site)).includes("key"), false);
});

test("what is missing or wrong is said field by field", () => {
  const site = row({ name: "", pi_name: "", pi_email: "", pi_phone: "98480 22338 / 98480 22339", target_enrollment: "about 40" });
  assert.deepEqual(Object.keys(siteProblems(site, [site])).sort(), ["name", "pi_email", "pi_name", "pi_phone", "target_enrollment"]);
  assert.equal(site.pi_phone, "98480 22338 / 98480 22339");            // two numbers are never cut to one
  assert.equal(row({ pi_phone: "+1 212 555 1234" }).pi_phone, "+1 212 555 1234");
  assert.match(siteProblems(row({ pi_email: "meera@" }), []).pi_email ?? "", /email/i);
});

test("the same hospital twice is stopped, and one already in the trial says what changes", () => {
  const one = row(), two = row({ name: "apollo hospital", pi_email: "b@apollo.com" }, "2");
  assert.match(siteProblems(two, [one, two]).name ?? "", /twice/);
  assert.match(alreadyThere(one, [{ name: "Apollo hospital", piName: "Dr. Anil" }]), /with Dr\. Anil as PI\. Saving makes Dr\. Meera Rao/);
  assert.match(alreadyThere(one, [{ name: "Apollo hospital", piName: "Dr. Meera Rao" }]), /updates its details/);
  assert.equal(alreadyThere(one, [{ name: "KIMS" }]), "");
});

test("the button says what is left to do", () => {
  const good = row(), unsure = row({ name: "KIMS", check: ["pi_email", "nonsense"] }, "2"), wrong = row({ name: "Care", pi_email: "" }, "3");
  assert.deepEqual(unsure.check, ["pi_email"]);
  assert.equal(saveLabel([good, unsure, wrong]), "Fix 1 site first");
  assert.equal(saveLabel([good, unsure]), "Check 1 site first");
  assert.equal(saveLabel([good, { ...unsure, check: [] }]), "Save 2 sites and invite the PIs");
  assert.equal(saveLabel([good]), "Save 1 site and invite the PI");
  assert.equal(siteState({ ...good, failed: "No" }, [good]), "fix");
});

test("a list of two thousand sites is counted at once", () => {
  const all = Array.from({ length: 2000 }, (_, i) => row({ name: `Hospital ${i % 1999}`, check: i < 5 ? ["city"] : [] }, String(i)));
  const start = performance.now();
  assert.deepEqual(stateCounts(all), { fix: 2, check: 4, ready: 1994 });    // Hospital 0 is there twice
  assert.ok(performance.now() - start < 1500);
});

test("a PI of another hospital is confirmed or corrected before anything is saved", () => {
  const site = { ...row(), notInList: true };
  assert.equal(otherHospital(site), "This PI is not in this hospital's list. Correct the email, or confirm.");
  assert.equal(siteState(site, [site]), "check"); assert.equal(saveLabel([site]), "Check 1 site first");
  assert.equal("pi_confirmed" in toSave(site), false);
  const right = confirmSite(site);
  assert.equal(siteState(right, [right]), "ready"); assert.equal((toSave(right) as any).pi_confirmed, true);
  // Another email, or another hospital's name: compared again, and the old answer no longer counts.
  assert.equal(changeSite(right, "pi_email", "b@care.com").confirmed, undefined);
  assert.equal(changeSite(right, "name", "Care").notInList, undefined); assert.equal(changeSite(right, "city", "Pune").confirmed, true);
  assert.equal(piKey(row({ name: " APOLLO  hospital" })), "apollo hospital|meera@apollo.com"); assert.equal(piKey(row({ pi_email: "meera@" })), "");
});
