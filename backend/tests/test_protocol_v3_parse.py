"""Protocol PDF -> page records -> markdown (app/protocol_v3/parse.py), on PDFs built here.

No network: LlamaParse replies are written by hand in the shape the service returns.
"""

import json

import fitz
import pytest

from app.protocol_v3 import checks
from app.protocol_v3 import parse
from app.protocol_v3.__main__ import main
from app.protocol_v3.pipeline import Pipeline, add_page_open_items, new_document

VISIT = ("Visit 3 takes place 14 days after randomization with a window of plus or minus 2 days, "
         "and the participant returns for Visit 4 at Week 4.")
SAE = ("Any serious adverse event occurring within 20 weeks of stopping the treatment must be reported "
       "within 24 hours of awareness by the investigator to the sponsor.")
FOLLOW = ("The follow-up telephone contact is made 28 days after the last dose of study drug for every "
          "participant who received at least one dose.")
PICTURE = (72, 300, 540, 600)


# --------------------------------------------------------------------------------------------
# PDFs and LlamaParse replies

def lines_of(sentence, width=70):
    out, line = [], ""
    for word in sentence.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return out + [line]


def text(sentence, y=72):
    def draw(page):
        for i, line in enumerate(lines_of(sentence)):
            page.insert_text((72, y + 16 * i), line, fontsize=11)
    return draw


def picture(rect=PICTURE, then=None):
    def draw(page):
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
        pix.clear_with(200)
        page.insert_image(fitz.Rect(*rect), pixmap=pix)
        if then:
            then(page)
    return draw


def pdf(*pages):
    doc = fitz.open()
    for draw in pages:
        draw(doc.new_page(width=612, height=792))
    data = doc.tobytes()
    doc.close()
    return data


def item(kind, md, box=None, label=None, **extra):
    bbox = [{"x": box[0], "y": box[1], "w": box[2] - box[0], "h": box[3] - box[1], "label": label}] if box else []
    return {"type": kind, "md": md, "value": md, "bbox": bbox, **extra}


def reply(*pages):
    """One dict per page: md, text (LlamaParse plain text), items."""
    out = {view: {"pages": []} for view in parse.VIEWS}
    for n, page in enumerate(pages, start=1):
        out["markdown"]["pages"].append({"page_number": n, "markdown": page.get("md", ""), "success": True})
        out["text"]["pages"].append({"page_number": n, "text": page.get("text", "")})
        out["items"]["pages"].append({"page_number": n, "items": page.get("items", []), "page_width": 612,
                                      "page_height": 792, "success": True})
        out["metadata"]["pages"].append({"page_number": n, "confidence": 1.0})
    return out


def built(data, provider=None, **kwargs):
    pages, markdown, summary = parse.build(data, provider, **kwargs)
    return pages, parse.split_pages(markdown), summary, markdown


# --------------------------------------------------------------------------------------------

def test_every_page_keeps_its_own_text_whatever_llamaparse_returns():
    """LlamaParse returns page 2 empty and moves its table into page 1: page 2's text still arrives."""
    data = pdf(text(VISIT), text(SAE), text(FOLLOW))
    provider = reply(
        {"md": VISIT, "text": VISIT, "items": [item("table", "| Visit | Day |\n|---|---|\n| 3 | 14 |", merged_from_pages=[2])]},
        {"md": "", "text": SAE, "items": [item("table", "", merged_into_page=1)]},
        {"md": FOLLOW, "text": FOLLOW},
    )
    pages, sections, summary, _ = built(data, provider)
    assert summary["delivery"]["ok"] and summary["deliveredInFull"] == 3
    assert "20 weeks of stopping the treatment" in checks.normalize(sections[2])
    assert "PDF text (exact)" in sections[2]
    assert "moved a table on this page into page 1" in sections[2]
    assert "joined it with its continuation on page 2" in sections[1]
    assert pages["pages"][0]["tables"][0]["source"] == "llamaparse"


def test_text_inside_a_picture_is_added_and_labelled():
    data = pdf(picture(then=text(VISIT)))
    on_picture = (100, 350, 500, 420)
    provider = reply({"md": VISIT, "text": VISIT, "items": [
        item("text", "Screening period then Randomization then Treatment Period 1 and Treatment Period 2", on_picture),
        item("text", VISIT, on_picture),  # a re-read of the page's own text: nothing new
        item("text", "Unrelated words LlamaParse misread elsewhere entirely", (72, 650, 300, 670)),  # not on the picture
    ]})
    pages, sections, summary, _ = built(data, provider)
    record = pages["pages"][0]
    assert [p["text"] for p in record["pictureText"]] == [
        "Screening period then Randomization then Treatment Period 1 and Treatment Period 2"]
    assert "Text read from a picture on this page by LlamaParse (may contain reading errors)" in sections[1]
    assert "misread" not in sections[1]
    assert summary["pictureText"] == [1] and summary["delivery"]["ok"]


def test_a_picture_label_counts_even_without_a_picture_in_the_pdf():
    data = pdf(text(VISIT))
    provider = reply({"md": VISIT, "text": VISIT, "items": [
        item("text", "Week 0 Week 12 Week 24 End of Study follow up", (72, 300, 400, 320), label="image")]})
    pages, sections, _, _ = built(data, provider)
    assert pages["pages"][0]["pictureText"][0]["text"].startswith("Week 0 Week 12")


def test_a_diagram_reading_is_kept_even_when_its_box_text_is_on_the_page():
    boxes = "Grade 3 related to study drug: interrupt dosing until Grade 2 or lower, then restart."
    diagram = '```mermaid\nflowchart TD\n A["Grade 3 related to study drug"] --> B["interrupt dosing until Grade 2 or lower, then restart"]\n```'
    data = pdf(text(boxes))
    provider = reply({"md": boxes, "text": boxes, "items": [item("code", diagram, language="mermaid")]})
    pages, sections, summary, _ = built(data, provider)
    assert pages["pages"][0]["pictureText"][0]["type"] == "diagram"
    assert "Diagram on this page as read by LlamaParse, boxes and arrows" in sections[1]
    assert '--> B["interrupt dosing' in sections[1]
    assert summary["diagrams"] == [1]


def test_a_scanned_page_uses_the_text_read_from_its_image(tmp_path):
    data = pdf(text(VISIT), picture(rect=(0, 0, 612, 792)), text(FOLLOW))
    provider = reply({"md": VISIT, "text": VISIT}, {"md": SAE, "text": SAE}, {"md": FOLLOW, "text": FOLLOW})
    pages, sections, summary, _ = built(data, provider, image_dir=tmp_path / "page-images")
    scanned = pages["pages"][1]
    assert scanned["textSource"] == "llamaparse_page_image" and scanned["ocrText"] == SAE
    assert scanned["status"] == "warning"
    assert (tmp_path / scanned["image"]).is_file()
    assert "Text read from the page image by LlamaParse" in sections[2]
    assert "24 hours of awareness" in sections[2]
    assert summary["textFromPageImage"] == [2] and summary["delivery"]["ok"]


def test_an_unreadable_page_is_reported_and_the_other_pages_still_build():
    data = pdf(text(VISIT), picture(rect=(0, 0, 612, 792)), text(FOLLOW))
    provider = reply({"md": VISIT, "text": VISIT}, {"md": "", "text": ""}, {"md": FOLLOW, "text": FOLLOW})
    pages, sections, summary, _ = built(data, provider)
    assert pages["pages"][1]["status"] == "error"
    assert "could not be read" in sections[2]
    assert summary["unreadable"] == [2]
    assert "Visit 4 at Week 4" in sections[1].replace("\n", " ") and "28 days after the last dose" in sections[3].replace("\n", " ")

    document = new_document("p.pdf", data, "application/pdf", 3)
    add_page_open_items(document, summary)
    open_item = document["openItems"]["oi_pdf_page_2_unreadable"]
    assert open_item["blocking"] is True and open_item["reason"] == "unreadable"
    assert checks.item_error("OpenItem", open_item) is None


def test_the_pipeline_keeps_the_page_check_and_blocks_on_an_unreadable_page():
    data = pdf(text(VISIT), picture(rect=(0, 0, 612, 792)), text(FOLLOW))
    provider = reply({"md": VISIT, "text": VISIT}, {"md": "", "text": ""}, {"md": FOLLOW, "text": FOLLOW})
    _, _, summary, markdown = built(data, provider)

    class Empty:
        model = "empty"

        def json(self, prompt):
            return {}

    document, report = Pipeline(Empty(), max_repairs=0).run(markdown, source_name="p.pdf", source_bytes=data,
                                                            page_summary=summary)
    assert report["pages"]["unreadable"] == [2] and report["source"]["pages"] == 3
    assert document["documents"]["protocol_pdf"]["physicalPages"] == 3
    assert document["openItems"]["oi_pdf_page_2_unreadable"]["blocking"] is True


def test_a_cropped_page_is_read_whole():
    hidden = " ".join([SAE] * 3)

    def draw(page):
        text(VISIT)(page)
        text(hidden, y=600)(page)
        page.set_cropbox(fitz.Rect(0, 0, 612, 400))

    pages, sections, summary, _ = built(pdf(draw), reply({"md": VISIT, "text": VISIT + " " + hidden}))
    assert summary["hiddenByCrop"] == [1]
    assert "20 weeks of stopping the treatment" in checks.normalize(sections[1])
    assert summary["delivery"]["ok"]


def test_without_llamaparse_the_pdf_text_is_still_complete_and_gaps_are_named():
    data = pdf(text(VISIT), picture(then=text(SAE)), picture(rect=(0, 0, 612, 792)))
    pages, sections, summary, _ = built(data, None)
    assert summary["llamaparse"] is False
    assert "24 hours of awareness" in sections[2].replace("\n", " ")
    assert any("text inside it was not read" in p["message"] for p in pages["pages"][1]["problems"])
    assert summary["unreadable"] == [3]
    assert summary["deliveredInFull"] == 3  # every word the PDF has did arrive


def test_a_reply_made_from_another_pdf_is_refused():
    data = pdf(text(VISIT), text(SAE))
    other = "Completely different document about something else, nothing like the protocol text at all here today."
    with pytest.raises(parse.ParseError, match="does not match this PDF"):
        parse.build(data, reply({"text": other * 2}, {"text": other * 2}))
    with pytest.raises(parse.ParseError, match="different file"):
        parse.build(data, reply({"text": VISIT}, {"text": SAE}, {"text": FOLLOW}))


def test_a_markdown_only_reply_is_used_and_checked_against_the_pdf():
    """A reply saved as LlamaParse markdown only (no text or items view) still adds tables, and a
    markdown reply from another file is refused."""
    data = pdf(text(VISIT), text(SAE))
    markdown_only = {"markdown": {"pages": [
        {"page_number": 1, "markdown": VISIT + "\n\n| Visit | Day |\n|---|---|\n| 3 | 14 |"},
        {"page_number": 2, "markdown": SAE}]}}
    pages, sections, summary, _ = built(data, markdown_only)
    assert summary["delivery"]["ok"] and pages["pages"][0]["tables"][0]["source"] == "llamaparse_markdown"
    other = "Completely different document about something else, nothing like the protocol text at all here today."
    with pytest.raises(parse.ParseError, match="does not match this PDF"):
        parse.build(data, {"markdown": {"pages": [{"page_number": 1, "markdown": other * 2},
                                                  {"page_number": 2, "markdown": other * 2}]}})


def test_the_delivery_check_reports_a_page_that_did_not_arrive():
    data = pdf(text(VISIT), text(SAE), text(FOLLOW))
    pages, markdown, summary = parse.build(data, None)
    assert summary["delivery"]["ok"]
    broken = markdown.replace("adverse", "")
    result = parse.check_delivery(pages, broken)
    assert not result["ok"] and [entry["page"] for entry in result["incomplete"]] == [2]
    assert "adverse" in result["incomplete"][0]["examples"]
    no_marker = markdown.replace("<!-- Page 3 -->", "")
    result = parse.check_delivery(pages, no_marker)
    assert result["markerProblems"] and not result["ok"]


def test_text_that_looks_like_a_page_marker_cannot_split_a_page():
    data = pdf(text("This protocol mentions <!-- Page 7 --> in its own text, which is not a page break. " + VISIT),
               text(SAE))
    pages, sections, summary, _ = built(data, None)
    assert sorted(sections) == [1, 2]
    assert summary["delivery"]["ok"]
    assert any("looks like a page marker" in p["message"] for p in pages["pages"][0]["problems"])


def test_the_command_builds_and_checks_pages_without_model_calls(tmp_path, capsys):
    data = pdf(text(VISIT), text(SAE))
    source = tmp_path / "protocol.pdf"
    source.write_bytes(data)
    saved = tmp_path / "reply.json"
    saved.write_text(json.dumps(reply({"md": VISIT, "text": VISIT}, {"md": "", "text": SAE})), encoding="utf-8")
    out = tmp_path / "out"

    assert main([str(source), "--out", str(out), "--llamaparse-json", str(saved), "--pages-only"]) == 0
    assert "Pages delivered in full: 2 of 2" in capsys.readouterr().out
    for name in ("source.pdf", "llamaparse.json", "pages.json", "protocol.md"):
        assert (out / name).is_file()
    pages = json.loads((out / "pages.json").read_text(encoding="utf-8"))
    assert (out / "protocol.md").read_text(encoding="utf-8") == parse.render_markdown(pages)

    assert main([str(source), "--out", str(out), "--pages-only"]) == 0  # reuses llamaparse.json, no service call
    assert "Using" in capsys.readouterr().out

    cached = json.loads((out / "llamaparse.json").read_text(encoding="utf-8"))
    cached["sourceSha256"] = "0" * 64
    (out / "llamaparse.json").write_text(json.dumps(cached), encoding="utf-8")
    assert main([str(source), "--out", str(out), "--pages-only"]) == 2
    assert "different PDF" in capsys.readouterr().out


def test_text_scrambled_by_a_font_with_no_mapping_is_detected():
    from app.protocol_v3.parse import SHIFTED_SHARE, _shifted_share

    def shift(s):  # how NCT02088541's font reads: every character 29 code points lower ("Selinexor" -> "6HOLQH[RU")
        return "".join(chr(ord(c) - 29) for c in s)

    plain = "Visit 3 (Day 15 +/- 2 days): physical examination, vital signs and CBC.\nCycle 2 Day 1."
    assert _shifted_share(plain) == 0.0
    assert shift("Selinexor") == "6HOLQH[RU"
    scrambled = plain + "\n" + shift("Screening Cycle 1 Day 1 Cycle 1 Day 8 Final Visit (within 30 days)")
    assert _shifted_share(scrambled) >= SHIFTED_SHARE
