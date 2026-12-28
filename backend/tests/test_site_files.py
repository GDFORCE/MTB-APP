"""Add Site -> Upload file: any file is read, the person checks the sites, and only then are they saved (site_files.py).
The AI is always faked here; the two service calls are checked against the real client libraries over a fake network."""
import asyncio
import io
import json
import re
import zipfile
from datetime import timedelta

import httpx
import pytest

from test_last_fixes import KEEP, add, call, db, run, server, w  # noqa: F401  (w is a fixture)
import site_files


def site(**changes):
    return site_files.SiteRow(**{
        "name": "Apollo Hospital", "address": "Jubilee Hills", "city": "Hyderabad", "state": "Telangana", "hospital_type": "Private",
        "department": "Cardiology", "pi_name": "Dr. Meera Rao", "pi_email": "meera@apollo.example.com", "pi_phone": "+91 98480 22338",
        "target_enrollment": "40", "hard_to_read": [], **changes})


def pdf(text="", pages=1):
    import fitz
    with fitz.open() as doc:
        for _ in range(pages):
            doc.new_page().insert_text((50, 80), text)
        return doc.tobytes()


def photo(kind="PNG"):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (3000, 1200), "white").save(out, kind)
    return out.getvalue()


def word(*rows):
    w_ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    cells = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row) + "</w:tr>" for row in rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {w_ns}><w:body><w:p><w:r><w:t>Our sites</w:t></w:r></w:p><w:tbl>{cells}</w:tbl></w:body></w:document>")
    return out.getvalue()


def excel(*rows):
    from openpyxl import Workbook
    book, out = Workbook(), io.BytesIO()
    for row in rows:
        book.active.append(row)
    book.save(out)
    return out.getvalue()


@pytest.fixture()
def trial(w):  # noqa: F811
    run(db.trials.update_one({"id": w["trial"]["id"]}, {"$set": {"created_by": w["sponsor"]["id"], "sponsor_name": w["sponsor"]["organization"]}}))
    yield w["trial"]["id"]
    run(db.org_sites.delete_many({"trial_ids": w["trial"]["id"]}))
    run(db.invitations.delete_many({"trial_id": w["trial"]["id"]}))
    run(db.otp_throttle.delete_many({"_id": f"site-file:{w['sponsor']['id']}"}))


@pytest.fixture()
def ai(monkeypatch):
    """The AI says what `sites` holds; `asked` keeps what it was given."""
    class Fake:
        sites, asked = [site()], []
    fake = Fake()
    fake.asked = []

    async def ask(source):
        fake.asked.append(source)
        if isinstance(fake.sites, Exception):
            raise fake.sites
        return site_files.SiteList(sites=fake.sites)
    monkeypatch.setattr(site_files, "ask_ai", ask)
    monkeypatch.setattr(site_files, "RETRY_AFTER", 0)
    monkeypatch.setattr(site_files, "provider", lambda: "anthropic")
    return fake


def upload(w, trial, data, ok=200, name="sites.bin"):  # noqa: F811
    return call("POST", f"/sponsor/trials/{trial}/sites/read-file", w["sponsor"], ok, files={"file": (name, data)})


def saved(trial):
    return run(db.org_sites.find({"trial_ids": trial}).to_list(None))


def test_every_kind_of_file_is_read_and_nothing_is_saved(w, trial, ai):  # noqa: F811
    line = "Apollo Hospital, Jubilee Hills, Hyderabad. PI Dr. Meera Rao meera@apollo.example.com +91 98480 22338"
    files = {"pdf": pdf(line), "word": word(["Apollo Hospital", "Dr. Meera Rao"], ["meera@apollo.example.com", "9848022338"]),
             "excel": excel(["Hospital", "Investigator"], ["Apollo", "meera@apollo.example.com", 9848022338.0]), "text": line.encode(),
             "utf16": line.encode("utf-16")}
    for kind, data in files.items():
        out = upload(w, trial, data)
        assert out["read_by"] == "ai" and not out["scan"], kind
        assert (out["sites"][0]["name"], out["sites"][0]["pi_email"], out["sites"][0]["check"]) == ("Apollo Hospital", "meera@apollo.example.com", []), kind
    assert "Apollo Hospital | Dr. Meera Rao" in ai.asked[1]["text"] and "9848022338" in ai.asked[2]["text"]
    for data in (photo(), photo("JPEG"), photo("WEBP"), pdf()):          # a photo and a scanned page have no text of their own
        out = upload(w, trial, data)
        assert out["scan"] and out["sites"][0]["check"] == ["pi_email"]
    assert ai.asked[5]["image"][:2] == b"\xff\xd8" and "pdf" in ai.asked[8]
    assert saved(trial) == [] and run(db.invitations.count_documents({"trial_id": trial})) == 0


def test_a_value_that_is_not_in_the_file_is_marked(w, trial, ai):  # noqa: F811
    ai.sites = [site(pi_email="meera@apolo.example.com", pi_phone="9999999999", hard_to_read=["city", "department"], department="")]
    out = upload(w, trial, b"Apollo Hospital, Dr. Meera Rao, meera@apollo.example.com, 98480 22338")
    assert out["sites"][0]["check"] == ["city", "pi_email", "pi_phone"]


def test_our_own_table_is_read_without_the_ai(w, trial, ai):  # noqa: F811
    head, row = ["Name", "PI name", "pi_email", "city", "Target Enrollment"], ["Care", "Kiran Das", "kiran@care.example.com", "Pune", 25]
    for data in (excel(head, row), ",".join(head).encode() + b"\n" + ",".join(map(str, row)).encode(), "\ufeffname;pi_name;pi_email;city;target_enrollment\nCare;Kiran Das;kiran@care.example.com;Pune;25".encode()):
        out = upload(w, trial, data)
        assert out["read_by"] == "table" and out["sites"] == [{
            "name": "Care", "pi_name": "Kiran Das", "pi_email": "kiran@care.example.com", "city": "Pune", "target_enrollment": "25", "address": "",
            "state": "", "hospital_type": "", "department": "", "pi_phone": "", "access_type": "", "check": []}]
    assert ai.asked == []


def test_a_file_that_cannot_be_read_is_explained(w, trial, ai):  # noqa: F811
    said = lambda data, ok=400: upload(w, trial, data, ok)["detail"]  # noqa: E731
    assert "empty" in said(b"") and "empty" in said(b"   \n ")
    assert "old or locked" in said(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest")
    assert "JPG or PNG" in said(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40)
    assert "damaged" in said(b"%PDF-1.7 broken") and "damaged" in said(b"PK\x03\x04broken") and "cannot be read" in said(b"\x01\x00\x02\x00" * 99)
    assert ai.asked == []
    ai.sites = []
    assert "No hospitals were found" in said(b"A letter about something else", 422)
    ai.sites = RuntimeError("Error code: 401 - invalid x-api-key sk-secret")
    text = said(b"Apollo", 502)
    assert "could not be read right now" in text and "sk-" not in text


def test_without_an_ai_key_the_person_is_told_what_to_do(w, trial, monkeypatch):  # noqa: F811
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert "not set up" in upload(w, trial, b"Apollo Hospital", 503)["detail"]
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("BRIEF_LLM_PROVIDER", "anthropic")
    assert site_files.provider() == "openai"                             # only its key is there
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert site_files.provider() == "anthropic"


def test_only_the_trials_own_people_read_files_and_not_without_end(w, trial, ai, monkeypatch):  # noqa: F811
    path, file = f"/sponsor/trials/{trial}/sites", {"files": {"file": ("a.txt", b"Apollo")}}
    member = add("users", full_name="Nila", role="sponsor", organization=w["sponsor"]["organization"], org_admin=False, status="Active", email="nila@example.com")
    other = add("users", full_name="Else", role="sponsor", organization="Another sponsor", org_admin=True, status="Active", email="else@example.com")
    for who in (other, w["pi"]):
        call("POST", f"{path}/read-file", who, 403, **file)
        call("POST", f"{path}/bulk", who, 403, json={"sites": [{"name": "Apollo"}]})
    call("POST", f"{path}/read-file", member, 403, **file)      # not given the trial (member_trials.py)
    assert ai.asked == []
    call("POST", f"/trials/{trial}/team", w["sponsor"], json={"people": [member["id"]]})
    call("POST", f"{path}/read-file", member, **file)           # a member who is not the administrator (2026-12-28)
    assert len(ai.asked) == 1
    ai.asked.clear()
    monkeypatch.setattr(server, "SITE_FILE_READS_PER_DAY", 1)
    upload(w, trial, b"Apollo")
    assert "many files today" in upload(w, trial, b"Apollo", 429)["detail"] and len(ai.asked) == 1


def test_the_checked_sites_are_saved_and_each_pi_invited(w, trial):  # noqa: F811
    tag = w["tag"]
    good = {"name": f"Apollo {tag}", "pi_name": "Meera Rao", "pi_email": f"meera-{tag}@example.com", "city": "Hyderabad", "target_enrollment": 40, "check": ["pi_email"]}
    out = call("POST", f"/sponsor/trials/{trial}/sites/bulk", w["sponsor"], json={"sites": [
        good, {**good, "pi_email": f"other-{tag}@example.com"}, {"name": f"KIMS {tag}", "pi_name": "Anil", "pi_email": "anil@"}]})
    assert (out["total"], out["imported"], out["failed"]) == (3, 1, 2)
    assert "in the list twice" in out["results"][1]["error"] and "not a real email address" in out["results"][2]["error"]
    [row] = saved(trial)
    assert (row["name"], row["pi_email"], row["trial_targets"][trial], row["hospital_type"], row["access_type"]) == (good["name"], good["pi_email"], 40, "Private", "full")
    assert run(db.invitations.count_documents({"email": good["pi_email"]})) == 1
    call("POST", f"/sponsor/trials/{trial}/sites/bulk", w["sponsor"], 422, json={"sites": []})
    run(db.invitations.delete_many({"email": good["pi_email"]}))


# ---- long files: no limit on pages or sites (owner, 2026-12-25) ----
def long_pdf(pages):
    """One hospital on each page."""
    import fitz
    with fitz.open() as doc:
        for i in range(1, pages + 1):
            doc.new_page().insert_text((50, 80), f"Hospital {i:03d} PI Doctor {i:03d} pi{i:03d}@example.com")
        return doc.tobytes()


def by_page(asked, fail=(), most=1000):
    """An AI that really reads the pages or lines it is given, and can fail or be cut off."""
    async def ask(source):
        text = source["text"] if "pdf" not in source else site_files._pdf_text(source["pdf"])
        found = [n for n in re.findall(r"Hospital (\d+)", text)]
        asked.append((found[0], found[-1], source.get("label"), bool(source.get("top"))))
        if len(found) > most:
            raise site_files.TooManySites
        if set(found) & set(fail):
            raise RuntimeError("overloaded")
        return site_files.SiteList(sites=[site(name=f"Hospital {n}", pi_name=f"Doctor {n}", pi_email=f"pi{n}@example.com", pi_phone="") for n in found])
    return ask


def names(out):
    return [row["name"] for row in out["sites"]]


def test_a_pdf_of_a_hundred_pages_is_read_in_parts(w, trial, ai, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(site_files, "ask_ai", by_page(asked))
    out = upload(w, trial, long_pdf(100))
    assert names(out) == [f"Hospital {i:03d}" for i in range(1, 101)]           # all, once each, in the order of the file
    assert out["missing"] == [] and not any(row["check"] for row in out["sites"])
    assert sorted(asked)[:2] == [("001", "020", "pages 1 to 20", False), ("020", "039", "pages 20 to 39", True)] and len(asked) == 6
    # Too many sites for one answer: the part is halved until it fits. Pages that fail twice are named.
    asked.clear()
    monkeypatch.setattr(site_files, "ask_ai", by_page(asked, fail=["050"], most=8))
    out = upload(w, trial, long_pdf(60))
    lost = {f"Hospital {i:03d}" for i in range(1, 61)} - set(names(out))
    assert "Hospital 050" in lost and len(lost) <= 5 and len(out["missing"]) == 1 and out["missing"][0].startswith("pages ")
    monkeypatch.setattr(site_files, "ask_ai", by_page(asked, fail=["001"]))
    assert "could not be read right now" in upload(w, trial, long_pdf(3), 502)["detail"]


def test_a_long_list_and_a_long_excel_are_read_whole(w, trial, ai, monkeypatch):  # noqa: F811
    asked, line = [], "Hospital {0:04d} | Doctor {0:04d} | pi{0:04d}@example.com | " + "Long address " * 8
    monkeypatch.setattr(site_files, "ask_ai", by_page(asked))
    rows = [line.format(i) for i in range(1, 1501)]
    out = upload(w, trial, "\n".join(["Our hospitals", *rows]).encode())
    assert names(out) == [f"Hospital {i:04d}" for i in range(1, 1501)]
    assert len(asked) > 5 and all(top for *_, top in asked if _[0] != "0001")
    parts = site_files._text_parts("Sheet: North\nHospital | PI\n" + "\n".join(rows[:400]) + "\n\nSheet: South\nClinic | Doctor\n" + "\n".join(rows[400:]))
    assert parts[0]["top"] == "" and "Hospital | PI" in parts[1]["top"] and "Clinic | Doctor" in parts[-1]["top"] and "North" not in parts[-1]["top"]


def test_one_site_read_twice_is_one_site(monkeypatch):
    row = lambda **c: {**site(**c).model_dump(exclude={"hard_to_read"}), "access_type": "", "check": []}  # noqa: E731
    cut, full, other = row(pi_email="", pi_phone="", department=""), row(), row(pi_name="Dr. Anil Kumar", pi_email="anil@apollo.example.com")
    [one, two] = site_files._joined([cut, full, other])
    assert (one["pi_email"], one["pi_phone"], one["check"]) == ("meera@apollo.example.com", "+91 98480 22338", []) and two["pi_name"] == "Dr. Anil Kumar"
    [one] = site_files._joined([full, row(name="Apollo Hospital, Hyderabad", target_enrollment="60")])
    assert one["check"] == ["target_enrollment"]                                 # read differently: the person compares it
    assert len(site_files._joined([row(pi_email=""), row(pi_email="", pi_name="Dr. Anil Kumar")])) == 2


def test_a_long_read_goes_on_while_the_phone_is_away(w, trial, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "SITE_FILE_WAIT_SEC", 0.2)
    path, go = f"/sponsor/trials/{trial}/sites/read-file", None

    async def slow(source):
        await go.wait()
        return site_files.SiteList(sites=[site()])
    monkeypatch.setattr(site_files, "ask_ai", slow)

    async def make():
        return asyncio.Event()
    go = run(make())
    answer = upload(w, trial, long_pdf(30))
    assert answer["total"] == 0 and answer["reading"]
    ask = f"{path}/{answer['reading']}"
    assert call("GET", ask, w["sponsor"])["reading"] == answer["reading"]
    other = add("users", full_name="Ira", role="sponsor", organization=w["sponsor"]["organization"], org_admin=True, status="Active", email="ira@example.com")
    call("GET", ask, other, 404)                                                 # only for who uploaded it
    go.set()
    run(asyncio.sleep(0.5))
    assert call("GET", ask, w["sponsor"])["sites"][0]["name"] == "Apollo Hospital"
    run(db.site_file_reads.update_one({"id": answer["reading"]}, {"$unset": {"found": ""}, "$set": {"seen_at": server.now() - timedelta(minutes=9)}}))
    assert "Try again" in call("GET", ask, w["sponsor"], 410)["detail"]          # the server restarted meanwhile
    run(db.site_file_reads.delete_many({"trial_id": trial}))


def test_a_scan_of_several_pages_in_one_picture_file_is_read_whole(w, trial, ai):  # noqa: F811
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (800, 1100), "white").save(out, "TIFF", save_all=True, append_images=[Image.new("RGB", (800, 1100), "grey")] * 2)
    assert upload(w, trial, out.getvalue())["scan"]
    import fitz
    with fitz.open(stream=ai.asked[0]["pdf"], filetype="pdf") as doc:
        assert doc.page_count == 3


# ---- the two AI services, with their real client libraries over a fake network ----
ANSWER = json.dumps({"sites": [site().model_dump()]})


def test_what_is_sent_to_claude(monkeypatch):
    import anthropic
    sent = []

    def reply(request):
        body = json.loads(request.content)
        sent.append(body)
        stop = "refusal" if len(sent) == 1 else "end_turn"
        events = [("message_start", {"message": {"id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                                 "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}),
                  ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
                  ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": ANSWER}}), ("content_block_stop", {"index": 0}),
                  ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 9}}), ("message_stop", {})]
        text = "".join(f"event: {k}\ndata: {json.dumps({'type': k, **v})}\n\n" for k, v in events)
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
    real = anthropic.AsyncAnthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kw: real(api_key="x", http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)), **kw))
    monkeypatch.delenv("SITE_FILE_MODEL", raising=False)
    monkeypatch.delenv("MODEL_FALLBACK", raising=False)
    out = run(site_files._claude({"pdf": pdf("Apollo"), "text": "Apollo"}))
    assert out.sites[0].pi_email == "meera@apollo.example.com"
    assert [b["model"] for b in sent] == ["claude-opus-5-6", "claude-opus-4-8"]          # declined once, asked again
    block = sent[0]["messages"][0]["content"][0]
    assert (block["type"], block["source"]["media_type"]) == ("document", "application/pdf") and "\n" not in block["source"]["data"]
    schema = sent[0]["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False and "sites" in schema["properties"]
    run(site_files._claude({"image": photo("JPEG"), "text": ""}))
    assert sent[-1]["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


def test_what_is_sent_to_openai(monkeypatch):
    import openai
    sent = []

    def reply(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "r", "object": "response", "created_at": 1, "model": "m", "status": "completed", "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "output": [{"id": "o", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": ANSWER, "annotations": []}]}]})
    real = openai.AsyncOpenAI
    monkeypatch.setattr(openai, "AsyncOpenAI", lambda **kw: real(api_key="x", http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)), **kw))
    monkeypatch.delenv("SITE_FILE_MODEL", raising=False)
    for source, kind in (({"pdf": pdf("Apollo"), "text": ""}, "input_file"), ({"image": photo("JPEG"), "text": ""}, "input_image"), ({"text": "Apollo"}, "input_text")):
        assert run(site_files._openai(source)).sites[0].name == "Apollo Hospital"
        assert sent[-1]["input"][0]["content"][0]["type"] == kind
    assert sent[0]["store"] is False and sent[0]["text"]["format"]["strict"] is True and sent[0]["model"] == "gpt-6.1-terra"
