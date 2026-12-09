"""Step 3: the protocol as code, written from the step-2 rule book and checked against an independent reading.

Order:
1. **TESTS** (one call): a request that sees the protocol and only the visit and input ids and names writes the tests.
   The program checks their quotations (one repair call), their ids and their numbers, and works out every expected
   date itself. About a quarter are hidden from the program writer.
2. **WRITE** (one call): with the protocol, the rule book and the shown tests, the AI writes the program and declares
   its settings (what the protocol does not state).
3. **Check** (program, free): every test (shown and hidden), and the checks that hold for every protocol: the same
   record gives the same result, entered facts are kept, an entry never changes what came before it.
4. **COVER** (once, one call): the rules no result cites are given back to the test writer as protocol passages (never
   as rule-book wording), for more tests.
5. **JUDGE** (one call per round): each failed expectation goes to a judge, which decides from the protocol who is wrong:
   the program, the test (the test is rejected), the rule book (the program must follow the protocol; the rule book is
   reported) or nobody can tell (the test is put on hold and its question goes to a person). The program is never
   pushed to agree with a test the judge found wrong.
6. **FIX** (at most ``max_rounds`` calls): what the judge put on the program, every failed check that holds for every
   protocol, and every rule still cited by no result. Then back to 3.

Output (``<step-1>/schedule``): schedule.py (the program), settings.json (what it needs a person to answer, and the
answers), tests.json (every test, its status and outcome), report.json and report.md, plan.json, calls/. Every call is
saved and reused, so ``--no-calls`` rebuilds everything for free, and ``--check`` reruns the tests after a setting is
answered, with no AI at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable

from ..conditions import requests as crq
from ..conditions import sections as sec_mod
from ..conditions import usage as us
from ..conditions import verify
from ..conditions.client import CallError
from ..conditions.run import VERIFIED, Run, Settings, StopRun, token_counter
from . import cases as cs
from . import checks
from . import program as prog
from . import requests as srq


@dataclass
class ScheduleSettings(Settings):
    instructions: str = srq.INSTRUCTIONS_VERSION
    #: FIX calls after the first program.
    max_rounds: int = 3
    max_failures_sent: int = 60
    max_judged: int = 40
    #: Not measured yet: the first live run's usage report gives the real sizes.
    est_output: dict[str, int] = field(default_factory=lambda: {
        "tests": 16000, "cover": 6000, "write": 14000, "fix": 14000, "judge": 4000, "repair": 1500})


class ScheduleRun(Run):
    def __init__(self, step1: Path, out: Path, client: Any, settings: ScheduleSettings,
                 visits_path: Path | None = None, log: Callable[[str], None] = print):
        self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
        self.pages_doc = json.loads((self.step1 / "pages.json").read_text(encoding="utf-8"))
        self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
        self.records = {r["page"]: r for r in self.pages_doc["pages"]}
        self.index = verify.PageIndex(self.pages_doc)
        self.visits_path = Path(visits_path) if visits_path else self.step1 / "visits" / "visits.json"
        if not self.visits_path.is_file():
            raise StopRun(f"No rule book at {self.visits_path}: build it first (python -m app.protocol_v3.visits).")
        self.vmap = json.loads(self.visits_path.read_text(encoding="utf-8"))
        if self.vmap.get("visitInventoryVersion") != "2.0" or "rules" not in self.vmap:
            raise StopRun("Step 3 reads the schedule rule book (step 2, instructions vi-2); this is an older visit map. "
                          "Rebuild it: python -m app.protocol_v3.visits <step-1 folder>.")
        if not (self.vmap.get("run") or {}).get("callsComplete", True):
            raise StopRun("The rule book is unfinished (some of its calls failed); finish it first.")
        self.prefix = srq.prefix(self.markdown, settings.instructions)
        self.prefix_sha = crq.prefix_sha(self.prefix)
        self.instructions_id = settings.instructions
        self.count, self.counter_name = token_counter()
        self.usage_records: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._next_start = 0.0
        self.halted: CallError | None = None
        self.failures: list[dict[str, Any]] = []
        self.no_calls = False

        def ids(kind: str) -> set[str]:
            return {k for k, v in (self.vmap.get(kind) or {}).items() if not v.get("removed")}
        self.visit_ids, self.input_ids, self.rule_ids = ids("visits"), ids("inputs"), ids("rules")
        self.names = {vid: v.get("name") or "" for vid, v in (self.vmap.get("visits") or {}).items()}
        self.vocab = srq.vocabulary(self.vmap)
        self.shared = srq.shared_rule_book(self.vmap)
        self.tests: list[dict[str, Any]] = []
        self.evidence: dict[str, Any] = {}
        self.missing: list[dict[str, Any]] = []
        self.verdicts: list[dict[str, Any]] = []
        self.asked_uncited: set[str] = set()
        (self.out / "calls").mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------------------------------------
    def whole(self) -> sec_mod.Section:
        pages = sorted(self.records)
        return sec_mod.Section("all", "Whole protocol", ["whole protocol"],
                               [{"page": pages[0], "start": 0, "end": 0}, {"page": pages[-1], "start": 0, "end": 0}])

    def plan(self) -> dict[str, Any]:
        """Every planned call with locally counted input tokens and the assumed output (no call is made)."""
        prefix_tokens = self.count(self.prefix[0]["content"]) + self.count(self.prefix[1]["content"])
        shared = self.count(self.shared["content"])
        tests_task = self.count(srq.task_tests(self.vocab))
        est = self.s.est_output
        shown_tests = round(0.75 * est["tests"])
        fixes = min(2, self.s.max_rounds)
        calls = [{"stage": "tests", "task": tests_task, "shared": 0, "output": est["tests"]},
                 {"stage": "cover", "task": tests_task + 3000, "shared": 0, "output": est["cover"]},
                 {"stage": "write", "task": shown_tests, "shared": shared, "output": est["write"]}]
        calls += [{"stage": "judge", "task": 6000, "shared": shared, "output": est["judge"]} for _ in range(fixes)]
        calls += [{"stage": "fix", "task": est["write"] + 3000, "shared": shared, "output": est["fix"]}
                  for _ in range(fixes)]
        for c in calls:
            c["input"] = prefix_tokens + c["shared"] + c["task"]
        with_shared = [c for c in calls if c["shared"]]
        explicit = self.s.cache_mode == "explicit"
        task_tokens = sum(c["task"] for c in calls)
        total = {"calls": len(calls), "inputTokens": sum(c["input"] for c in calls),
                 "cacheWriteTokens": prefix_tokens + (shared if with_shared else 0) + (0 if explicit else task_tokens),
                 "cachedTokens": prefix_tokens * (len(calls) - 1) + shared * max(0, len(with_shared) - 1),
                 "uncachedTokens": task_tokens if explicit else 0,
                 "outputTokens": sum(c["output"] for c in calls)}
        cost = None
        table = us.prices()["models"].get(self.s.model)
        if table:
            long_tier = max(c["input"] for c in calls) > table["long_context_above"]
            tier, rates = us.plan_rates(self.s.model, long=long_tier)
            rates = rates or table["long" if long_tier else "standard"]
            write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
            cost = {"cacheWrite": round(total["cacheWriteTokens"] * write / 1e6, 4),
                    "cached": round(total["cachedTokens"] * rates["cached_input"] / 1e6, 4),
                    "uncached": round(total["uncachedTokens"] * rates["input"] / 1e6, 4),
                    "output": round(total["outputTokens"] * rates["output"] / 1e6, 4), "tier": tier}
            cost["total"] = round(sum(v for k, v in cost.items() if k != "tier"), 4)
            cost["outputIfReasoningDoublesIt"] = round(cost["total"] + cost["output"], 4)
        return {"tokenCounter": self.counter_name, "prefixTokens": prefix_tokens, "ruleBookTokens": shared,
                "totals": total, "cost": cost, "calls": calls,
                "assumptions": {"outputPerCall": est, "fixRounds": f"{fixes} of at most {self.s.max_rounds}",
                                "judgeRounds": fixes, "note": "sizes are not measured yet",
                                "instructions": self.instructions_id}}

    # ------------------------------------------------------------------------------------------------
    # The calls

    def _json(self, stage: str, task: str, shared: dict[str, Any] | None = None) -> Any:
        """A JSON reply, asked again once when it is not one object; None when the call failed."""
        try:
            parsed, reply = self.call(stage, "all", 0, task, shared)
            if not isinstance(parsed, dict):
                self.log(f"  {stage}: the reply was not one JSON object ({reply.get('status')}); asking again")
                parsed, reply = self.call(stage, "all", 1, task + "\nYOUR PREVIOUS REPLY WAS NOT ONE COMPLETE JSON "
                                          "OBJECT; REPLY AGAIN IN FULL.", shared)
        except CallError:
            return None
        if not isinstance(parsed, dict):
            self.failures.append({"key": f"{stage}.all", "code": "unusable_reply", "error": "not one JSON object"})
            return None
        return parsed

    def _get_tests(self, stage: str, task: str) -> list[dict[str, Any]]:
        """New tests from a TESTS or COVER reply: quotations checked (one repair call), then each test validated."""
        parsed = self._json(stage, task)
        if parsed is None:
            return []
        evidence = {f"{stage}:{k}": {kk: v[kk] for kk in ("page", "part", "quote") if kk in v}
                    for k, v in (parsed.get("evidence") or {}).items() if isinstance(v, dict)}
        new = cs.clean(parsed, len(self.tests) + 1, stage)
        for test in new:
            test["ev"] = [f"{stage}:{e}" for e in test["ev"]]
        missing = [{**m, "ev": [f"{stage}:{e}" for e in m.get("ev") or []]} for m in parsed.get("missing") or []
                   if isinstance(m, dict)]
        holder = {t["id"]: {"ev": {"primary": None, "supporting": t["ev"]}} for t in new}
        for i, m in enumerate(missing):
            holder[f"missing{i}"] = {"ev": {"primary": None, "supporting": m["ev"]}}
        try:
            self.verify_and_repair(self.whole(), holder, evidence, f"{stage}_repair")
        except CallError:
            pass  # the quotations stay unverified; the tests that rely on them are unusable
        self.evidence.update(evidence)
        verified = {k for k, v in evidence.items() if (v.get("check") or {}).get("state") in VERIFIED}
        out = []
        for test in new:
            bad = [e for e in test["ev"] if e not in verified]
            test["ev"] = [e for e in test["ev"] if e in verified]
            checked = cs.validate(test, self.visit_ids, self.input_ids, self.evidence)
            if bad:
                checked = {**checked, "unusable": True,
                           "problems": (checked.get("problems") or []) + [f"quotation(s) {', '.join(bad)} not found on "
                                                                         "their page"]}
            out.append(checked)
        self.missing += [{**m, "source": stage, "verified": all(e in verified for e in m["ev"])} for m in missing]
        return out

    def _program(self, stage: str, task: str, attempt: int) -> tuple[str | None, list[dict[str, Any]], list[str]]:
        try:
            _, reply = self.call(stage, "all", attempt, task, self.shared)
        except CallError as error:
            return None, [], [f"{error.code}: {error}"]
        if reply.get("status") != "complete":
            return None, [], [f"the reply was {reply.get('status')}"]
        return prog.extract(reply.get("text"))

    def _judge(self, rnd: int, failures: list[dict[str, Any]], results: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Verdicts by failure key. A failure the judge did not answer stays the program's."""
        by_test = {t["id"]: t for t in self.tests}
        book = srq.rule_book(self.vmap)
        visits = {v["id"]: v for v in book.get("visits") or []}
        rules = {r["id"]: r for r in book.get("rules") or []}
        cases, keys = [], {}
        for n, f in enumerate(failures, 1):
            fid = f"F{n:02d}"
            keys[fid] = checks.failure_key(f)
            test = by_test.get(f["test"]) or {}
            value = (results.get(f["test"]) or {}).get("result") or {}
            entries = [e for e in value.get("visits") or [] if e.get("visit") == f.get("visit")] if f.get("visit") \
                else [value.get("ended")]
            cited = {r for e in entries if isinstance(e, dict) for r in e.get("rules") or []}
            cases.append({"failure": fid, "problem": f["message"], "test": test.get("id"), "about": test.get("about"),
                          "record": test.get("record"),
                          "expect": (test.get("expect") or {}).get(f["visit"]) if f.get("visit") else
                          {"ended": test.get("ended")},
                          "quotations": [{"page": (self.evidence.get(e) or {}).get("page"),
                                          "quote": (self.evidence.get(e) or {}).get("quote")} for e in test.get("ev") or []],
                          "programGave": entries,
                          "ruleBook": {"visit": visits.get(f.get("visit")),
                                       "rules": [rules[r] for r in sorted(cited) if r in rules]}})
        try:
            parsed, _ = self.call("judge", "all", rnd, srq.task_judge(cases), self.shared)
        except CallError:
            return {}
        out: dict[str, dict[str, Any]] = {}
        for v in (parsed or {}).get("verdicts") or [] if isinstance(parsed, dict) else []:
            if isinstance(v, dict) and v.get("failure") in keys:
                verdict = {**v, "round": rnd, "key": keys[v["failure"]],
                           "test": failures[int(v["failure"][1:]) - 1]["test"],
                           "message": failures[int(v["failure"][1:]) - 1]["message"]}
                out[keys[v["failure"]]] = verdict
                self.verdicts.append(verdict)
        return out

    # ------------------------------------------------------------------------------------------------
    def execute(self) -> dict[str, Any]:
        started = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.check_size()
        plan = self.plan()
        (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        self.log(f"estimate {plan['totals']['calls']} calls, {(plan['cost'] or {}).get('total', 'unknown')} USD")
        answers = prog.load_settings(self.out)

        # 1. Independent tests.
        self.tests = self._get_tests("tests", srq.task_tests(self.vocab))
        usable = [t for t in self.tests if not t.get("unusable")]
        self.log(f"  tests: {len(usable)} usable of {len(self.tests)} ({sum(t['hidden'] for t in usable)} hidden)")

        # 2. The program, from the rule book and the shown tests.
        def shown() -> list[str]:
            return [cs.compact(t) for t in self.tests if not t.get("unusable") and not t.get("rejected")
                    and not t.get("onHold") and not t["hidden"]]
        code, declared, problems = self._program("write", srq.task_write(shown()), 0)
        rounds: list[dict[str, Any]] = [{"round": 0, "stage": "write", "replyProblems": problems}]
        judged: dict[str, dict[str, Any]] = {}
        covered = False
        result: dict[str, Any] = {}
        for rnd in range(self.s.max_rounds + 1):
            result = checks.check_all(code, answers, self.tests, self.names, self.visit_ids, self.rule_ids)
            # 4. Once: tests for the rules no result cites, from their protocol passages.
            if not covered and code and not prog.source_problems(code) and self.rule_ids - result["cited"]:
                covered = True
                passages = cs.uncovered_passages(self.vmap, result["cited"])
                if passages:
                    have = [f"{t['id']}: {t.get('about')}" for t in self.tests]
                    self.tests += self._get_tests("cover", srq.task_cover(self.vocab, passages, have))
                    result = checks.check_all(code, answers, self.tests, self.names, self.visit_ids, self.rule_ids)
            # 5. The judge: who is wrong, for each failed expectation not judged before.
            open_failures = [f for f in result["failures"] if f["kind"] == "expect"
                             and checks.failure_key(f) not in judged]
            if open_failures:
                judged.update(self._judge(rnd, open_failures[:self.s.max_judged], result["results"]))
                self._apply_verdicts(judged)
            fix = self._what_to_fix(result, judged)
            rounds[-1].update({"passed": result["passed"], "of": result["of"], "hidden": result["hidden"],
                               "toFix": len(fix)})
            self.log(f"  round {rnd}: {result['passed']}/{result['of']} tests pass; {len(fix)} things to fix")
            if not fix or rnd == self.s.max_rounds or self.halted:
                break
            # 6. Fix what is the program's.
            new_code, new_declared, problems = self._program(
                "fix", srq.task_fix(code, declared, fix[:self.s.max_failures_sent]), rnd + 1)
            rounds.append({"round": rnd + 1, "stage": "fix", "replyProblems": problems})
            if new_code:
                code, declared = new_code, new_declared or declared
        final = checks.check_all(code, answers, self.tests, self.names, self.visit_ids, self.rule_ids)
        return self._write(code, declared, answers, final, rounds, plan, started)

    def _apply_verdicts(self, judged: dict[str, dict[str, Any]]) -> None:
        by_test = {t["id"]: t for t in self.tests}
        for verdict in judged.values():
            test = by_test.get(verdict.get("test"))
            if not test:
                continue
            if verdict.get("verdict") == "test_wrong":
                test["rejected"] = {"why": verdict.get("why"), "round": verdict.get("round")}
            elif verdict.get("verdict") == "unclear":
                test["onHold"] = {"question": verdict.get("question") or verdict.get("why"), "round": verdict.get("round")}

    def _what_to_fix(self, result: dict[str, Any], judged: dict[str, dict[str, Any]]) -> list[str]:
        """Everything the program must change: every failed check that holds for every protocol, every failed
        expectation the judge put on the program (or did not answer), and every rule no result cites."""
        out: list[str] = []
        held = {t["id"] for t in self.tests if t.get("rejected") or t.get("onHold")}
        for f in result["failures"]:
            if f.get("test") in held:
                continue
            verdict = judged.get(checks.failure_key(f))
            if f["kind"] != "expect" or verdict is None:
                out.append(f["message"])
            elif verdict.get("verdict") in ("program_wrong", "rule_book_wrong"):
                note = " (the rule book misreads the protocol here: follow the protocol)" \
                    if verdict["verdict"] == "rule_book_wrong" else ""
                out.append(f"{f['message']} Judge: {verdict.get('why')}{note}")
        if result.get("of"):
            # Asked once per rule: if the tests never trigger it, asking again would only repeat a paid call. A rule
            # still cited by no result at the end is reported as not exercised (the run is not complete).
            for rid in sorted(self.rule_ids - result["cited"] - self.asked_uncited):
                rule = (self.vmap.get("rules") or {}).get(rid) or {}
                self.asked_uncited.add(rid)
                out.append(f"{rid} ({rule.get('name')}) is cited by no result of any test: check that the program "
                           "applies it, and list it in \"rules\" on every entry it decides.")
        return out

    # ------------------------------------------------------------------------------------------------
    def _write(self, code, declared, answers, final, rounds, plan, started) -> dict[str, Any]:
        from .report import report_markdown

        all_saved = []
        for path in sorted((self.out / "calls").glob("*.json")):
            reply = (json.loads(path.read_text(encoding="utf-8")).get("reply") or {})
            counts = us.normalize(reply.get("usage"))
            all_saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts, "reused": False,
                              "status": reply.get("status"),
                              "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply))})
        calls_ok = not self.failures
        uncited = sorted(self.rule_ids - final["cited"]) if final.get("of") else sorted(self.rule_ids)
        unanswered = [s for s in declared if s.get("name") not in answers]
        rejected = [t for t in self.tests if t.get("rejected")]
        on_hold = [t for t in self.tests if t.get("onHold")]
        book_wrong = [v for v in self.verdicts if v.get("verdict") == "rule_book_wrong"]
        complete = bool(calls_ok and code and final["of"] and not final["failures"] and not uncited)
        questions = [{"from": "setting", "name": s.get("name"), "question": s.get("question"), "choices": s.get("choices"),
                      "why": s.get("why"), "ask": s.get("ask")} for s in unanswered]
        questions += [{"from": "judge", "test": t["id"], "question": t["onHold"].get("question")} for t in on_hold]
        report = {
            "scheduleVersion": "2.0", "instructions": self.instructions_id, "model": self.s.model, "started": started,
            "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), "ruleBook": str(self.visits_path),
            "complete": complete, "readyForUse": complete and not unanswered and not on_hold and not book_wrong,
            "callsComplete": calls_ok, "failedCalls": self.failures,
            "tests": {"passed": final["passed"], "of": final["of"], "hidden": final["hidden"],
                      "written": len(self.tests), "unusable": sum(bool(t.get("unusable")) for t in self.tests),
                      "rejected": len(rejected), "onHold": len(on_hold)},
            "rounds": rounds, "failuresLeft": [f["message"] for f in final["failures"]],
            "rulesNotExercised": uncited, "ruleBookWrong": book_wrong, "verdicts": self.verdicts,
            "settings": {"declared": declared, "answered": answers, "unanswered": [s.get("name") for s in unanswered]},
            "questions": questions, "missingFromRuleBook": self.missing,
            "usage": {"estimated": plan, "actual": us.summarize(all_saved, self.s.hit_rate_floor),
                      "thisInvocation": us.summarize(self.usage_records, self.s.hit_rate_floor)},
        }
        if code:
            (self.out / "schedule.py").write_text(code, encoding="utf-8")
        (self.out / "settings.json").write_text(json.dumps({"declared": declared, "answers": answers},
                                                           ensure_ascii=False, indent=1), encoding="utf-8")
        tests_out = [{**t, "outcome": final["results"].get(t["id"])} for t in self.tests]
        (self.out / "tests.json").write_text(json.dumps({"tests": tests_out, "evidence": self.evidence},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "report.md").write_text(report_markdown(report, tests_out, self.names), encoding="utf-8")
        return {**report, "out": str(self.out)}


def check_saved(step1: Path, out: Path | None = None) -> dict[str, Any]:
    """Run every saved test on the saved program with the current answers: no AI, no cost. Use it after a person has
    answered a setting in settings.json."""
    step1 = Path(step1)
    out = Path(out) if out else step1 / "schedule"
    vmap = json.loads((step1 / "visits" / "visits.json").read_text(encoding="utf-8"))
    code = (out / "schedule.py").read_text(encoding="utf-8") if (out / "schedule.py").is_file() else None
    saved = json.loads((out / "tests.json").read_text(encoding="utf-8"))
    tests = [{k: v for k, v in t.items() if k != "outcome"} for t in saved["tests"]]

    def ids(kind: str) -> set[str]:
        return {k for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}
    names = {vid: v.get("name") or "" for vid, v in (vmap.get("visits") or {}).items()}
    result = checks.check_all(code, prog.load_settings(out), tests, names, ids("visits"), ids("rules"))
    return {"passed": result["passed"], "of": result["of"], "hidden": result["hidden"],
            "failures": [f["message"] for f in result["failures"]],
            "rulesNotExercised": sorted(ids("rules") - result["cited"])}


def dates_for(step1: Path, record: dict[str, Any], out: Path | None = None) -> dict[str, Any]:
    """One participant's dates from the protocol's saved program and its answered settings."""
    step1 = Path(step1)
    vmap = json.loads((step1 / "visits" / "visits.json").read_text(encoding="utf-8"))

    def ids(kind: str) -> set[str]:
        return {k for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}
    return prog.dates_for(Path(out) if out else step1 / "schedule", record, ids("visits"), ids("rules"))
