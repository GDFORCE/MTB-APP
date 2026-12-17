"""render.py safety rules, on small hand-made LlamaParse responses (no PDF needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import render  # noqa: E402


def T(v):  return {"type": "text", "value": v, "md": v, "bbox": None}
def H(v, l=2): return {"type": "heading", "level": l, "value": v, "md": "#" * l + " " + v, "bbox": None}


def resp(pages, version="2026-11-01", text=None, md=None):
    return {"items": {"pages": pages},
            "text": {"pages": text or []}, "markdown": {"pages": md or []},
            "metadata": {"pages": [], "version": version}}


def test_ids_stable_and_header_footer_skipped():
    r = resp([{"page_number": 5, "success": True, "items": [
        {"type": "header", "md": "Protocol X Page 5", "items": [], "bbox": None},
        H("8.4 Withdrawal"), T("Patients who stop ..."), {"type": "footer", "md": "Confidential", "items": []}]}])
    a, b = render.load(r), render.load(r)
    assert [x.id for x in a.pages[0].blocks] == ["p5_b1", "p5_b2"] == [x.id for x in b.pages[0].blocks]
    assert "Confidential" not in render.full_doc(a) and "[p5_b2] Patients who stop" in render.full_doc(a)


def test_failed_page_falls_back_to_markdown_then_text():
    r = resp([{"page_number": 1, "success": False, "error": "timeout"},
              {"page_number": 2, "success": False, "error": "x"}],
             md=[{"page_number": 1, "markdown": "Week 12 visit ±3 days"}],
             text=[{"page_number": 2, "text": "EOS 4 weeks after last dose"}])
    d = render.load(r)
    assert d.pages[0].blocks[0].text == "Week 12 visit ±3 days" and d.pages[0].fallback
    assert d.pages[1].blocks[0].text == "EOS 4 weeks after last dose"
    assert any("p1: fallback to page markdown (timeout)" in w for w in d.warnings)
    assert any("p2: fallback to page text" in w for w in d.warnings)


def test_items_missing_entirely_uses_markdown():
    d = render.load({"markdown": {"pages": [{"page_number": 3, "markdown": "Day 1 = Baseline"}]}})
    assert d.pages[0].blocks[0].rendered == "[p3_b1] Day 1 = Baseline"


def test_unknown_type_kept_and_logged():
    d = render.load(resp([{"page_number": 1, "items": [{"type": "footnote", "md": "a Only at Screening"}]}]))
    assert "[p1_b1] a Only at Screening" in render.full_doc(d)
    assert any("unknown item type 'footnote'" in w for w in d.warnings)


def test_nulls_everywhere_do_not_crash():
    d = render.load(resp([{"page_number": 1, "items": [
        {"type": "text", "value": None, "md": None}, {"type": "heading", "level": None, "value": "Title"},
        {"type": "list", "items": None, "md": "- a"}, {"type": "table", "rows": None, "html": None, "md": None},
        None, {"type": None}]}], version=None))
    assert render.full_doc(d)
    assert any("not pinned" in w for w in d.warnings)


def test_nested_list():
    d = render.load(resp([{"page_number": 1, "items": [{"type": "list", "ordered": True, "items": [
        T("Screening"), {"type": "list", "ordered": False, "items": [T("ECG")]}]}]}]))
    assert "1. Screening\n  - ECG" in render.full_doc(d)


def test_multi_page_table_with_footnotes_after_fragment():
    table = {"type": "table", "html": "<table><tr><th colspan='2'>SCR</th></tr><tr><td>Height and weight<sup>a</sup></td><td>x</td></tr></table>",
             "rows": [["Study Week", "Week -4", "Week 0", "Week 2"], ["Height and weighta", "x", "x", "x"],
                      ["Vital signs", "x", "x", "x"], ["ECG", "x", "x", "x"], ["AE/SAE", "x", "x", "x"]],
             "md": "", "merged_from_pages": [49, 50], "merged_into_page": None,
             "parse_concerns": [{"type": "merged_cells", "details": "check header"}]}
    frag = {"type": "table", "html": "<table>…</table>", "rows": [["Telephonic follow-up", "x"]], "merged_into_page": 49}
    d = render.load(resp([
        {"page_number": 49, "items": [T("Table 3. Schedule of Assessments"), table]},
        {"page_number": 50, "items": [frag, T("a Height and body weight will be recorded at Screening."),
                                      T("Note: Week 12 pre-dose assessments attributed to TP1."), H("10.1 Informed Consent")]}]))
    tabs = render.tables(d)
    assert len(tabs) == 1                                   # fragment not counted twice
    t = tabs[0]
    assert t["id"] == "p49_b2" and t["pages"] == [49, 50] and t["is_soa"]
    assert "colspan" in t["text"] and "parser concern: merged_cells" in t["text"]
    assert "[p50_b2] a Height and body weight" in t["text"] and "[p50_b3] Note:" in t["text"]
    assert "Informed Consent" not in t["text"]               # stops at next heading
    assert "merged into the table on page 49" in render.full_doc(d)


def test_coverage_flags_lost_text():
    r = resp([{"page_number": 7, "items": [T("Visit window is plus minus three days")]}],
             text=[{"page_number": 7, "text": "Visit window is plus minus three days. Pregnancy test required at every visit."}])
    rep = render.coverage(render.load(r))
    assert rep and rep[0]["page"] == 7 and "pregnancy" in rep[0]["missing_sample"]


def test_chunks_overlap_and_cover_all_pages():
    d = render.load(resp([{"page_number": n, "items": [T(f"page {n}")]} for n in range(1, 11)]))
    cs = render.chunks(d, 4, 1)
    assert [c[0] for c in cs] == [[1, 2, 3, 4], [4, 5, 6, 7], [7, 8, 9, 10]]


HEADER = ["Study Period<br/>Visit No.", "SCR<br/>1", "TP1<br/>3", "TP1<br/>4", "TP2<br/>7"]


def test_header_repeat_continuation_grouped_with_footnotes():
    """Real BP11-301 case: Table 3 split p49/p50, header repeated, NOT merged by the parser; footnotes on p50."""
    p49 = {"type": "table", "html": "<table>p49</table>", "merged_from_pages": None, "merged_into_page": None,
           "rows": [HEADER, ["Study Day", "-28", "1", "15", "85"], ["Height and weighta", "x", "x", "", "x"],
                    ["Vital signs", "x", "x", "x", "x"], ["ECG", "x", "x", "", "x"]]}
    p50 = {"type": "table", "html": "<table>p50</table>", "merged_from_pages": None, "merged_into_page": None,
           "rows": [HEADER, ["Study Day", "-28", "1", "15", "85"], ["AE/SAE", "x", "x", "x", "x"],
                    ["Concomitant medication", "x", "x", "x", "x"]]}
    d = render.load(resp([
        {"page_number": 49, "items": [H("Table 3. Schedule of Assessments"), p49]},
        {"page_number": 50, "items": [p50, T("<sup>a</sup> Height and body weight will be recorded at Screening.")]}]))
    sched = [t for t in render.tables(d) if t["is_soa"]]
    assert len(sched) == 1 and sched[0]["parts"] == ["p49_b2", "p50_b1"] and sched[0]["pages"] == [49, 50]
    assert "<table>p49</table>" in sched[0]["text"] and "<table>p50</table>" in sched[0]["text"]
    assert "[p50_b2] <sup>a</sup> Height and body weight" in sched[0]["text"]
    assert len(render.tables(d)) == 1                         # p50 part not listed again


def test_list_of_tables_is_not_a_schedule():
    toc = {"type": "table", "html": "", "rows": [["Table 3.", "Schedule of Assessments", "49"],
                                                 ["Table 4.", "Laboratory Assessments", "60"]]}
    d = render.load(resp([{"page_number": 19, "items": [H("3.1 List of In-Text Tables"), toc]}]))
    assert [t["is_soa"] for t in render.tables(d)] == [False]


def test_caption_repeat_footnote_pages_grouped():
    """Real APD334-202 case: Table 29 merged by the parser over p163-165, then p166 repeats the caption
    + a header-only table + footnotes g..; p167 has a stamp line, caption, header-only table, footnote y."""
    hdr = ["Evaluations", "SP Day -28 to -1", "Induction W0", "W2", "W6", "W10", "W14"]
    main = {"type": "table", "html": "<table>main</table>", "merged_from_pages": [163, 164, 165], "merged_into_page": None,
            "rows": [hdr] + [[f"Assessment {k}", "x", "x", "x", "x", "x", "x"] for k in range(5)]}
    def headeronly(): return {"type": "table", "html": "<table>hdr</table>", "merged_from_pages": None,
                              "merged_into_page": None, "rows": [["Evaluations", "SP", "Induction"], ["", "", ""]]}
    cap = "Table 29: Schedule of Assessments for Substudy A – Phase 2"
    d = render.load(resp([
        {"page_number": 163, "items": [H("Appendix 1. SCHEDULES OF ASSESSMENTS"), H(cap), main]},
        {"page_number": 164, "items": [{"type": "table", "merged_into_page": 163, "rows": []}]},
        {"page_number": 165, "items": [H(cap), {"type": "table", "merged_into_page": 163, "rows": []},
                                       T("a. If a subject ends substudy participation early, ET visit ...")]},
        {"page_number": 166, "items": [H(cap), headeronly(), T("g. Blood samples for PK at FU2 only ...")]},
        {"page_number": 167, "items": [T("<u>090177e19fceded8 Approved</u>"), H(cap), headeronly(),
                                       T("y. Visit windows for PFT are described in Section 10.7.6.")]},
        {"page_number": 168, "items": [H("Table 30: Schedule of Assessments for Substudy 1"),
                                       {"type": "table", "rows": [hdr] + [["A", "x", "x", "x", "x", "x", "x"]] * 3}]}]))
    t = [x for x in render.tables(d) if x["id"] == "p163_b3"][0]
    assert t["pages"] == [163, 164, 165, 166, 167] and t["parts"] == ["p163_b3", "p166_b2", "p167_b3"]
    for fn in ("a. If a subject", "g. Blood samples", "y. Visit windows"):
        assert fn in t["text"]
    assert "Table 30" not in t["text"]                       # next table not swallowed


def test_repair_appends_page_text_when_parser_drops_text():
    """Real APD334-202 p125: parser folded section headings into a table and dropped their paragraphs."""
    r = resp([{"page_number": 125, "items": [H("Sensitivity Group"), {"type": "table", "rows": [["11.2.7. Interim Analysis", ""]]}]}],
             text=[{"page_number": 125, "text": "Sensitivity Group 11.2.7. Interim Analysis Interim analyses may be "
                    "performed periodically to monitor safety, PK, and efficacy. The objectives of the Extension "
                    "Period are to evaluate long-term safety, tolerability, and efficacy up to 52 weeks."}])
    d = render.load(r)
    rep = render.repair(d)
    assert rep[0]["page"] == 125 and rep[0].get("repaired")
    assert "[p125_raw]" in render.full_doc(d) and "Interim analyses may be performed" in render.full_doc(d)


def test_footnotes_after_parser_fragments_of_a_grouped_part():
    """Real APD334-202 Table 33: starts on p183 (our grouping), parser merged p184-186 into p184;
    footnotes sit after the fragments on p185/p186 (merged_into_page=184, not 183)."""
    hdr = ["Evaluations", "W0", "W4", "W8", "W12", "W16"]
    cap = "Table 33: Schedule of Assessments for Substudy 4"
    body = {"type": "table", "merged_from_pages": [184, 185, 186], "merged_into_page": None,
            "rows": [hdr] + [[f"A{k}", "x", "x", "x", "x", "x"] for k in range(4)]}
    d = render.load(resp([
        {"page_number": 183, "items": [H(cap), {"type": "table", "rows": [hdr, ["", "", "", "", "", ""]]}]},
        {"page_number": 184, "items": [H(cap), body]},
        {"page_number": 185, "items": [H(cap), {"type": "table", "merged_into_page": 184, "rows": []},
                                       T("a. If a subject ends study participation early ...")]},
        {"page_number": 186, "items": [H(cap), {"type": "table", "merged_into_page": 184, "rows": []},
                                       T("i. Stool samples for FCP ...")]}]))
    t = [x for x in render.tables(d) if x["id"] == "p183_b2"][0]
    assert t["pages"] == [183, 184, 185, 186]
    assert "a. If a subject" in t["text"] and "i. Stool samples" in t["text"]


def test_continued_caption_grouped_and_similar_number_not():
    hdr = ["Assessment", "Screening", "Day 1", "Week 2", "Week 4", "EOS"]
    rows = [hdr] + [[f"A{k}", "x", "x", "x", "x", "x"] for k in range(3)]
    d = render.load(resp([
        {"page_number": 10, "items": [T("Table 3."), T("Schedule of Activities"), {"type": "table", "rows": rows}]},
        {"page_number": 11, "items": [T("Table 3 (continued)"), {"type": "table", "rows": [["Assessment", "Scr", "D1"]] + rows[1:]}]},
        {"page_number": 12, "items": [T("Table 30: Pharmacokinetic Sampling"), {"type": "table", "rows": rows}]}]))
    ts = {t["id"]: t for t in render.tables(d)}
    assert ts["p10_b3"]["pages"] == [10, 11]                 # 'continued' caption, different header -> grouped
    assert "p12_b2" in ts and ts["p12_b2"]["pages"] == [12]  # Table 30 is not Table 3


def test_mark_variants_count_as_schedule():
    marks = ["x¹", "X a,b", "(x)", "√", "x*", "■", "Xc", "x 2"]
    rows = [["Assessment", "Screening", "Day 1", "Week 2", "Week 4", "Week 8", "Week 12", "EOS", "Follow-up"]]
    rows += [[f"A{k}"] + marks for k in range(2)]
    d = render.load(resp([{"page_number": 1, "items": [H("Schedule of Activities"), {"type": "table", "rows": rows}]}]))
    assert render.tables(d)[0]["is_soa"]


def test_html_character_codes_become_characters_in_text_tables_and_the_word_check():
    """PICN (2026-12-15): 266 "<" signs came through as "&#x3C;"; the model read the codes and the word check took
    "x3c" for a lost word and appended three whole pages a second time."""
    table = {"type": "table", "html": "<table><tr><td>Anemia</td><td>Hgb &#x3C;LLN - 10.0 g/dL</td></tr></table>",
             "rows": [["Anemia", "Hgb &#x3C;LLN - 10.0 g/dL"]], "md": "", "bbox": None}
    words = "Dose delay when ANC &#x3C; 1.5 or platelets &#x3C; 100; Cycle 2 &#x26; next cycles follow"
    r = resp([{"page_number": 3, "success": True, "items": [T(words), table]}],
             text=[{"page_number": 3, "text": words + " Anemia Hgb &#x3C;LLN - 10.0 g/dL"}])
    d = render.load(r)
    out = render.full_doc(d)
    assert "&#x3C;" not in out and "&#x26;" not in out
    assert "ANC < 1.5" in out and "Cycle 2 & next" in out and "Hgb <LLN - 10.0 g/dL" in out
    assert d.pages[0].blocks[1].text == "Anemia | Hgb <LLN - 10.0 g/dL"
    assert render.coverage(d) == [] and render.repair(d) == []
