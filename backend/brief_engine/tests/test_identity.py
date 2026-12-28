"""Which protocol, version and date a file is (identity.py), and the answers shown again with a saved schedule."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import identity  # noqa: E402
import resolve  # noqa: E402
from test_render import H, T, resp  # noqa: E402

GOLD = ROOT / "gold" / "BP11-301.brief.json"
PAGES = [{"page_number": 1, "success": True, "items": [H("A Study of ABC Tablets"), T("Sponsor: Sample Pharma Ltd."), T("Protocol ABC-301, Phase 2/3"),
                                                       {"type": "footer", "md": "Amendment 2, 01/09/2019", "items": []}]},
         *[{"page_number": n, "success": True, "items": [T(f"page {n} text")]} for n in range(2, 9)]]


class Fake:
    def __init__(self, **got):
        self.got, self.sent = got, []

    async def call(self, *, stage, model, payload, out, **_):
        self.sent.append((stage, model, payload))
        return out(**{k: self.got.get(k) for k in out.model_fields})


def test_one_small_call_on_the_first_pages_and_nothing_made_up(tmp_path):
    (tmp_path / "01_parse.json").write_text(json.dumps(resp(PAGES)), encoding="utf-8")
    llm = Fake(id="ABC-301", title="A Study of ABC Tablets", sponsor="Sample Pharma", version="Amendment 2", version_date="01/09/2019", phase="Phase 2/3")
    got = identity.read(tmp_path, llm)
    assert got == {"id": "ABC-301", "title": "A Study of ABC Tablets", "sponsor": "Sample Pharma", "version": "Amendment 2",
                   "version_date": "01/09/2019", "phase": "Phase 2/3"}
    (stage, model, payload), = llm.sent
    from llm import CHEAP
    assert (stage, model) == ("identity", CHEAP) and "01/09/2019" in payload and "page 5 text" in payload and "page 6 text" not in payload
    assert identity.read(tmp_path, llm) == got and len(llm.sent) == 1           # saved: never paid twice


def test_a_value_with_a_word_that_is_not_printed_is_dropped():
    got = identity.Identity(id="ABC-301", title=None, sponsor="Sample Pharma", version="Amendment 3", version_date="1 September 2019", phase=" ")
    assert identity.printed(got, "ABC-301 Sample Pharma Amendment 2 01/09/2019") == {
        "id": "ABC-301", "title": None, "sponsor": "Sample Pharma", "version": None, "version_date": None, "phase": None}


def test_answered_questions_come_with_their_answers_and_a_change_drops_the_schedule(tmp_path):
    (tmp_path / resolve.BRIEF).write_text(GOLD.read_text(encoding="utf-8"), encoding="utf-8")
    first, *rest = resolve.questions(tmp_path)
    assert resolve.answered(tmp_path) == []
    resolve.apply(tmp_path, {first["id"]: {"option": 1}, rest[0]["id"]: {"text": "Our own words"}})
    got = resolve.answered(tmp_path)
    assert got == [first | {"answer": {"option": 1}}, rest[0] | {"answer": {"text": "Our own words"}}]
    (tmp_path / "template").mkdir()
    (tmp_path / "template" / "schedule.py").write_text("old")
    resolve.apply(tmp_path, {first["id"]: {"option": 0}})
    assert not (tmp_path / "template").exists() and resolve.answered(tmp_path)[0]["answer"] == {"option": 0}
