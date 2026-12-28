import assert from "node:assert/strict";
import test from "node:test";
import { audienceLabel, uploadHint } from "../src/features/clinical/trialDocuments.ts";

const hospital = { sponsorLike: false, smo: false, hasSponsor: true };

test("who sees a file", () => {
  assert.equal(audienceLabel({ audience: "everyone" }, hospital), "For every hospital");
  assert.equal(audienceLabel({ audience: "own" }, hospital), "Only your hospital and the sponsor");
  assert.equal(audienceLabel({ audience: "own" }, { ...hospital, smo: true }), "Only your organization and the sponsor");
  assert.equal(audienceLabel({ audience: "own" }, { ...hospital, hasSponsor: false }), "Only your hospital");
  assert.equal(audienceLabel({ audience: "hospital", from_org: "Apollo Hospital" }, { ...hospital, sponsorLike: true }), "From Apollo Hospital");
});

test("what is said under Upload Document", () => {
  assert.equal(uploadHint(hospital), "What you upload here is seen by your hospital and the sponsor. Do not upload files with patient names.");
  assert.equal(uploadHint({ ...hospital, hasSponsor: false }), "What you upload here is seen by your hospital only. Do not upload files with patient names.");
  assert.equal(uploadHint({ ...hospital, sponsorLike: true }), "What you upload here is seen by every hospital in this trial.");
});
