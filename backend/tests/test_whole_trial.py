"""The whole trial as one zip (2026-12-28, screen 314): only for the sponsor that added it, numbers only, and a list that shows
whether a file was changed."""
import asyncio
import hashlib
import io
import sys
import zipfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import storage  # noqa: E402
import whole_trial  # noqa: E402
from test_archived_and_site_numbers import get, org, patient, site, someone, trial  # noqa: E402
from test_files_leaving_the_app import MONITOR, cells, pages  # noqa: E402
from test_registration_fixes import run  # noqa: E402
from test_right_numbers import record  # noqa: E402
from test_twenty_screen_changes import call  # noqa: E402

db = server.db


async def _made(who, study, parts=whole_trial.PARTS):
    r = await call(who, "POST", f"/trials/{study['id']}/whole-trial", json={"parts": list(parts), "why": MONITOR})
    assert r.status_code == 200, r.text
    for _ in range(200):
        file = (await get(who, f"/trials/{study['id']}/whole-trial"))["file"]
        if file["status"] != "preparing":
            return file
        await asyncio.sleep(0.05)
    raise AssertionError("not ready")


def test_the_whole_trial_as_one_download():
    async def flow():
        pharma, cro, care = await org("Pharma", "sponsor"), await org("Run", "cro"), await org("Care", "site")
        sponsor, colleague = await someone("sponsor", pharma, "Boss", org_admin=True), await someone("sponsor", pharma, "Colleague")
        run_by = await someone("cro", cro, "Cro", org_admin=True)
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(sponsor, pharma["name"], owning_organization_id=pharma["id"])
        await site(pharma, study, pi, care["name"])
        one = await patient(study, pi, record(-28, -28, -10), crc, subject_id="1001")
        await db.visit_reasons.insert_one({"_id": study["id"], "kind": "outside", "about": [{"visit": "V2", "n": 1}], "changes": [], "days": "x",
                                           "text": "Patient was ill", "at": server.now(), "by": crc["id"], "by_name": crc["full_name"], "patient_id": one["id"]})
        await server.write_audit(pi, "patient.visit", "Made Up came", patient_id=one["id"], trial_id=study["id"], reason="Patient was ill",
                                 diff=[{"what": "Visit 2", "from": "", "to": "Done"}, {"what": "Eligible", "from": "", "to": "secret answer", "private": True}])
        key = f"t/{study['id']}.pdf"
        await storage.get_storage().save(key, b"%PDF the protocol", "application/pdf")
        await db.files.insert_one({"id": study["id"], "name": "Protocol v1.pdf", "key": key, "kind": "protocol", "owner_id": sponsor["id"],
                                   "scope": {"type": "trial", "id": study["id"]}, "created_at": server.now()})
        await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"version": 2, "approval": {
            "name": "Dr. Meera", "role": "sponsor", "organization": pharma["name"], "at": server.now(), "sha256": "abc123"}}})
        now = await db.trial_briefs.find_one({"trial_id": study["id"]}, {"_id": 0})
        await db.trial_brief_history.insert_one({**now, "_id": f"{study['id']}:1", "version": 1, "approval": {**now["approval"], "name": "Dr. Old"}})

        path = f"/trials/{study['id']}/whole-trial"
        assert (await get(sponsor, f"/trials/{study['id']}"))["whole_trial"] is True
        assert (await get(pi, f"/trials/{study['id']}"))["whole_trial"] is False
        for who in (pi, crc, run_by):
            assert (await call(who, "POST", path, json={"parts": ["visits"], "why": MONITOR})).status_code in (403, 404)
        assert (await call(sponsor, "POST", path, json={"parts": ["visits"]})).status_code == 426
        assert (await call(sponsor, "POST", path, json={"parts": [], "why": MONITOR})).status_code == 422

        file = await _made(sponsor, study)
        assert file["status"] == "ready"
        for _ in range(100):                # the notice is written a moment after the file is ready
            told = await db.notifications.find_one({"user_id": sponsor["id"], "code": "S27"})
            if told:
                break
            await asyncio.sleep(0.05)
        assert told["title"] == "Your file is ready"
        got = await call(sponsor, "GET", f"/whole-trial/{file['id']}/file")
        assert got.status_code == 200 and (await call(colleague, "GET", f"/whole-trial/{file['id']}/file")).status_code == 404
        with zipfile.ZipFile(io.BytesIO(got.content)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        assert set(files) == {"Protocol/Protocol v1.pdf", "Visit schedule/Version 1.pdf", "Visit schedule/Version 2.pdf", "Visits.pdf", "Visits.xlsx",
                              "Changes.pdf", "Changes.xlsx", "Approvals.pdf", "Approvals.xlsx", "List of files.txt"}
        listed = files["List of files.txt"].decode("utf-8-sig")
        assert all(f"{hashlib.sha256(data).hexdigest()}  {name}" in listed for name, data in files.items() if name != "List of files.txt")
        assert files["Protocol/Protocol v1.pdf"] == b"%PDF the protocol" and "SHA256" in listed
        visits, changes = str(cells(files["Visits.xlsx"])), str(cells(files["Changes.xlsx"]))
        assert "01-1001" in visits and "Reason given" in visits and care["name"] in visits
        assert "Patient 01-1001" in changes and "Visit 2: Done" in changes and "Reason given" in changes
        everything = visits + changes + " ".join(sum((pages(d) for n, d in files.items() if n.endswith(".pdf") and not n.startswith("Protocol")), []))
        for hidden in ("Patient was ill", "secret answer", "Made Up", one["full_name"]):
            assert hidden not in everything, hidden
        assert "Dr. Old" in str(cells(files["Approvals.xlsx"])) and "abc123" in str(cells(files["Approvals.xlsx"]))
        kept = await db.downloads.find_one({"by": sponsor["id"], "file": "Whole trial"})
        assert kept["patients"] == ["01-1001"] and kept["reason"] == "monitor"

        # Archived: still possible. Only what was ticked is in it. After 7 days the file is gone.
        await db.trial_archives.insert_one({"_id": f"{study['id']}:{pharma['id']}", "trial_id": study["id"], "org_id": pharma["id"], "at": server.now()})
        file = await _made(sponsor, study, ["approvals"])
        with zipfile.ZipFile(io.BytesIO((await call(sponsor, "GET", f"/whole-trial/{file['id']}/file")).content)) as z:
            assert set(z.namelist()) == {"Approvals.pdf", "Approvals.xlsx", "List of files.txt"}
        row = await db.trial_downloads.find_one({"_id": file["id"]})
        await db.trial_downloads.update_one({"_id": file["id"]}, {"$set": {"until": server.now() - timedelta(minutes=1)}})
        assert (await call(sponsor, "GET", f"/whole-trial/{file['id']}/file")).status_code == 404 and (await get(sponsor, path))["file"] is None
        await whole_trial.tidy(db)
        assert not await storage.get_storage().exists(row["key"])

        # A trial a hospital added has none, also when it names this sponsor.
        theirs = await trial(pi, pharma["name"])
        assert (await call(sponsor, "POST", f"/trials/{theirs['id']}/whole-trial", json={"parts": ["visits"], "why": MONITOR})).status_code in (403, 404)
    run(flow())
