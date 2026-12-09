"""Stage C: draw a protocol's flow map from its Condition Inventory, check it, correct it, and report.

The order:
1. **frame:** the base schedule, lanes, inputs and conventions;
2. **one request per group of conditions**, in section order;
3. **independent tests** for every code tool, from a request that does not see the code;
4. **the checker** (`check_map`) and the traceability checks;
5. **at most `max_rounds` correction rounds**, on blocking problems only, each change limited to the items named;
6. **optional test participants** with hand-checked expected dates;
7. **reports**, including the proof numbers.

Every call is saved under `calls/` with the prefix hash, instruction version, model and task hash, and is reused on a
later run, so a resumed run never repeats a successful call. `--plan` estimates the cost with no call; `--no-calls`
rebuilds from saved replies only.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Callable

from ...kit.llm import parse_json_tolerant
from ...protocol_v3.conditions import usage as us
from ...protocol_v3.conditions.client import CallError
from ...protocol_v3.conditions.run import token_counter
from ...protocol_v3.parse import split_pages
from ...protocol_v3.rulegen import inventory as inv
from ..check import check_map
from ..follow import follow
from ..library import expand
from . import merge
from . import prompts as fp

SELF_CORRECTED_WARNINGS = {"value_not_in_quote", "anchor_can_be_stopped", "before_its_anchor", "latest_entry_only",
                           "field_not_read"}


@dataclass
class Settings:
    model: str = "gpt-6-sol"
    reasoning_effort: str | None = "medium"
    cache_ttl: str = "12h"
    per_minute: int = 10
    group_target: int = 15
    group_max: int = 25
    max_rounds: int = 2
    batch_size: int = 12
    allow_incomplete_inventory: bool = False
    #: Count tokens with the real tokenizer (False: characters / 4, e.g. in tests or when memory is short).
    exact_tokens: bool = True
    # Estimates for --plan. They are assumptions until a live run measures them.
    est_frame_output: int = 14_000
    est_output_per_condition: int = 450
    est_map_tokens_per_condition: int = 25  # the compact map index grows by about this much per condition
    est_correction_share: float = 0.3
    est_correction_output: int = 3_000
    est_tests_calls: int = 3
    est_tests_output: int = 900
    est_reasoning_share: float = 0.05


class InventoryIncomplete(RuntimeError):
    """A live run needs a finished inventory."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _counter(exact: bool) -> tuple[Callable[[str], int], str]:
    """The real tokenizer when it loads; otherwise a rough count. Only the --plan estimate uses it."""
    if exact:
        try:
            return token_counter()
        except Exception as exc:  # e.g. MemoryError while loading the vocabulary
            return (lambda text: math.ceil(len(text) / 4)), f"characters / 4 (tokenizer unavailable: {type(exc).__name__})"
    return (lambda text: math.ceil(len(text) / 4)), "characters / 4 (rough)"


def _parse(reply: dict[str, Any]) -> Any:
    if reply.get("status") not in (None, "complete", "completed"):
        return None
    try:
        return parse_json_tolerant(reply.get("text") or "")
    except Exception:
        return None


class Drawer:
    def __init__(self, step1: Path, inventory_path: Path, out: Path, client: Any, settings: Settings,
                 log: Callable[[str], None] = print, participants: Path | None = None):
        self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
        self.participants = participants
        self.inventory = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
        markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
        self.pages = split_pages(markdown)
        self.items = inv.items(self.inventory)
        # The condition's trigger, when the protocol states one: a rule drawn only on items every participant gets must
        # say that its trigger is a fixed point of the schedule (merge._rule_problem).
        self.triggers = {cid: str(c["trigger"]["v"]) for cid, c in self.inventory["conditions"].items()
                         if isinstance(c.get("trigger"), dict) and c["trigger"].get("s") == "stated"
                         and c["trigger"].get("v")}
        self.groups = inv.groups(self.inventory, settings.group_target, settings.group_max)
        self.group_of = {cid: g.id for g in self.groups for cid in g.conditions}
        self.prefix = fp.prefix(markdown)
        self.prefix_sha = _sha(json.dumps(self.prefix, ensure_ascii=False, sort_keys=True))
        self.count, self.counter_name = _counter(settings.exact_tokens)
        self.state = merge.new_state()
        self.done_ids: set[str] = set()
        for rid, item in self.items.items():
            if item.get("mergedInto"):
                self.state.dispositions[rid] = {"as": "same_as", "id": item["mergedInto"], "auto": True}
        self.usage_records: list[dict[str, Any]] = []
        self.failures: list[dict[str, Any]] = []
        self.halted: CallError | None = None
        self.no_calls = False
        self._lock = threading.Lock()
        self._next = 0.0
        (self.out / "calls").mkdir(parents=True, exist_ok=True)
        (self.out / "reports").mkdir(parents=True, exist_ok=True)

    # ----- calls -----

    def _throttle(self) -> None:
        interval = 60.0 / max(self.s.per_minute, 1)
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + interval
        if start > now:
            time.sleep(start - now)

    def _record(self, key: str, stage: str, reply: dict[str, Any], reused: bool) -> None:
        counts = us.normalize(reply.get("usage"))
        self.usage_records.append({"key": key, "stage": stage, "usage": counts, "reused": reused,
                                   "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply)),
                                   "status": reply.get("status")})

    def call(self, stage: str, key: str, task: str, shared: str | None = None) -> Any:
        """One model request. `shared`: a block several requests send unchanged (a correction round's map summary);
        it goes after the protocol with its own cache breakpoint, so it is billed in full once and cached after."""
        path = self.out / "calls" / f"{key}.json"
        meta = {"prefixSha": self.prefix_sha, "instructions": fp.VERSION, "model": self.s.model,
                "effort": self.s.reasoning_effort, "taskSha": _sha(task)}
        if shared is not None:
            meta["sharedSha"] = _sha(shared)
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            parsed = _parse(saved.get("reply") or {})
            if saved.get("meta") == meta and parsed is not None:
                self._record(key, stage, saved["reply"], reused=True)
                return parsed
        if self.halted is not None:
            raise CallError(self.halted.code, f"not called after an earlier failure: {self.halted}")
        if self.no_calls:
            self.failures.append({"key": key, "code": "no_calls", "error": "no saved reply; --no-calls was given"})
            raise CallError("no_calls", "no saved reply and --no-calls was given")
        self._throttle()
        self.log(f"  calling the model: {key}")
        try:
            if shared is None:
                reply = dict(self.client.call([*self.prefix, {"role": "user", "content": task}], (1,)))
            else:
                reply = dict(self.client.call([*self.prefix, {"role": "user", "content": shared},
                                               {"role": "user", "content": task}], (1, 2)))
        except CallError as error:
            if error.code in ("no_credits", "auth", "no_api_key", "unavailable"):
                self.halted = error
            self.failures.append({"key": key, "code": error.code, "error": str(error)[:500]})
            raise
        path.write_text(json.dumps({"meta": meta, "task": task, "reply": reply}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        self._record(key, stage, reply, reused=False)
        parsed = _parse(reply)
        if parsed is None:
            self.failures.append({"key": key, "code": reply.get("status") or "unreadable",
                                  "error": "the reply was cut short or is not readable JSON"})
        return parsed

    def _has_saved_calls(self) -> bool:
        for path in (self.out / "calls").glob("*.json"):
            if path.stem == "prewarm":
                continue
            if (json.loads(path.read_text(encoding="utf-8")).get("meta") or {}).get("prefixSha") == self.prefix_sha:
                return True
        return False

    # ----- task material -----

    def sections(self) -> list[dict[str, Any]]:
        return [{k: s.get(k) for k in ("id", "title", "pages", "startPage", "endPage") if s.get(k) is not None}
                for s in self.inventory.get("sections") or []]

    def _entry(self, cid: str) -> dict[str, Any]:
        c = self.inventory["conditions"][cid]
        ids = {i: {k: v for k, v in it.items() if k in ("kind", "text", "action", "modality", "role", "timing",
                                                         "visits", "activities", "ev") and v}
               for i, it in self.items.items() if it["condition"] == cid}
        out = {"id": cid, "title": c.get("title"),
               **{k: c.get(k) for k in ("trigger", "population", "period", "criteria", "timing") if c.get(k)},
               "ids": ids, "evidence": c.get("ev")}
        for key in ("unresolved", "related"):
            if c.get(key):
                out[key] = c[key]
        return out

    def _evidence(self, cids: list[str]) -> dict[str, Any]:
        ev_all = self.inventory.get("evidence") or {}
        wanted: set[str] = set()
        for cid in cids:
            c = self.inventory["conditions"][cid]
            ev = c.get("ev") or {}
            wanted |= {e for e in (ev.get("primary"), *(ev.get("supporting") or [])) if isinstance(e, str)}
            for key in ("actions", "alternatives", "exceptions"):
                for x in c.get(key) or []:
                    wanted |= set(x.get("ev") or [])
                    for a in x.get("actions") or []:
                        wanted |= set(a.get("ev") or [])
        return {e: {"page": ev_all[e].get("page"), "quote": ev_all[e].get("quote")}
                for e in sorted(i for i in wanted if i in ev_all)}

    def _own_ids(self, cids: list[str]) -> set[str]:
        return {i for i, it in self.items.items() if it["condition"] in cids and not it.get("mergedInto")}

    def frame_task(self) -> str:
        return fp.task_frame(self.sections())

    def map_index(self) -> dict[str, Any]:
        """The map so far, compact: what exists and where, without every detail (the task stays small). Arrows show
        what fires them and what they change, steps what they count from, and lanes and steps whether they apply to
        some participants only, so a later group can wire its cases to what exists instead of redrawing it."""
        fmap = self.state.map
        index: dict[str, Any] = {"conventions": sorted(fmap.get("conventions") or {})}
        for coll in merge.COLLECTIONS:
            rows = []
            for i in fmap.get(coll, []):
                if not isinstance(i, dict):
                    continue
                row = {k: v for k, v in (("id", merge.item_id(i)), ("kind", i.get("kind")), ("name", i.get("name")),
                                         ("lane", i.get("lane")), ("text", i.get("text"))) if v is not None}
                if coll == "arrows":
                    row.update({k: i[k] for k in ("from", "to", "with") if i.get(k)})
                    if i.get("condition") is not None:
                        row["if"] = True
                    if i.get("branches"):
                        row["cases"] = [b.get("id") for b in i["branches"] if isinstance(b, dict)]
                elif coll in ("steps", "lanes"):
                    # Real field names in their real shapes only: the model copies what it sees here. It once copied
                    # this index's "from" and "onlyIf" onto its own steps, where nothing reads them (2026-11-30).
                    if coll == "steps" and isinstance((i.get("timing") or {}).get("anchor"), dict):
                        row["timing"] = {"anchor": i["timing"]["anchor"]}
                    for key in (("start", "startEach") if coll == "lanes" else ()):
                        if i.get(key) is not None:
                            row[key] = i[key]
                    if i.get("appliesTo") is not None:
                        row["appliesTo"] = i["appliesTo"]
                    if i.get("activation"):
                        row["activation"] = i["activation"]
                elif coll == "inputs" and i.get("fields"):
                    row["fields"] = sorted(i["fields"])
                rows.append(row)
            if rows:
                index[coll] = rows
        return index

    def linked(self, group: inv.Group) -> list[dict[str, Any]]:
        """Conditions in other groups that this group's conditions are linked to, in brief (read only)."""
        out = []
        for cid in group.context:
            c = self.inventory["conditions"].get(cid) or {}
            trigger = (c.get("trigger") or {}).get("v") if isinstance(c.get("trigger"), dict) else None
            out.append({k: v for k, v in (("id", cid), ("title", c.get("title")), ("when", trigger),
                                          ("group", self.group_of.get(cid)),
                                          ("drawnBy", sorted({t for r, it in self.items.items()
                                                              if it["condition"] == cid
                                                              for t in self.state.implements.get(r, [])}) or None))
                        if v})
        return out

    def group_task(self, group: inv.Group) -> str:
        yours = sorted(r for r, owner in self.state.owner.items() if owner == f"group.{group.id}")
        return fp.task_group(group.as_dict(), [self._entry(c) for c in group.conditions],
                             self._evidence(group.conditions), self.map_index(), yours, self.linked(group))

    # ----- checks -----

    def apply_answers(self) -> None:
        """Reviewer and staff answers (`<out>/answers.json`: question id → {text, by, date}) go onto the questions."""
        answers = json.loads((self.out / "answers.json").read_text(encoding="utf-8")) \
            if (self.out / "answers.json").is_file() else {}
        for q in self.state.map["questions"]:
            if q.get("id") in answers:
                q["answer"] = answers[q["id"]]

    def problems(self) -> list[dict[str, Any]]:
        from ..check import _scan_map

        found = [p.as_dict() for p in check_map(self.state.map)]
        answered = {q["id"]: q["answer"] for q in self.state.map["questions"]
                    if str((q.get("answer") or {}).get("text") or "").strip()}
        for qid, path in _scan_map(self.state.map).pending:
            if qid in answered:  # the reviewer answered: the correction replaces the pending value with the answer
                found.append({"code": "answered_question", "where": ".".join(path.split(".")[:2]), "path": path,
                              "blocking": True,
                              "message": f"The reviewer answered {qid}: “{answered[qid]['text']}”. Replace the pending "
                                         "value with what the answer states, quoting the protocol where it applies."})
        return found + merge.trace_problems(self.state, self.done_ids, self.items, answered, self.triggers)

    def _batches(self, problems: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
        """One batch per owner (the group or frame that made the items); traceability problems go to their group."""
        by_owner: dict[str, list[dict[str, Any]]] = {}
        for p in problems:
            if p.get("requirement"):
                owner = self.group_of.get(self.items.get(p["requirement"], {}).get("condition", ""), "frame")
            else:
                ref = ".".join(str(p.get("where", "")).split(".")[:2])
                owner = (self.state.owner.get(ref) or "frame").replace("group.", "").replace("frame.", "") or "frame"
            by_owner.setdefault(owner, []).append(p)
        batches = []
        for owner, items in sorted(by_owner.items()):
            for n in range(0, len(items), self.s.batch_size):
                batches.append((f"{owner}.{n // self.s.batch_size + 1}", items[n:n + self.s.batch_size]))
        return batches

    def correct_task(self, batch_id: str, problems: list[dict[str, Any]]) -> tuple[str, set[str], set[str]]:
        refs: set[str] = set()
        rids: set[str] = set()
        for p in problems:
            if p.get("requirement"):
                rids.add(p["requirement"])
                refs |= set(self.state.implements.get(p["requirement"], []))
                # A change that was refused earlier may now be made, in this correction only.
                refs |= {r for r in p.get("refs") or [] if merge.find(self.state.map, r) is not None}
            else:
                ref = ".".join(str(p.get("where", "")).split(".")[:2])
                if merge.find(self.state.map, ref) is not None:
                    refs.add(ref)
        refs = {merge.base_ref(self.state.map, r) for r in refs}  # a BRANCH case is changed through its fork
        for rid, targets in self.state.implements.items():
            if refs & {merge.base_ref(self.state.map, t) for t in targets}:
                rids.add(rid)
        objects = {r: merge.find(self.state.map, r) for r in sorted(refs)}
        cids = sorted({self.items[r]["condition"] for r in rids if r in self.items})
        # The map summary is not in the task: the round sends it once as a shared cached block (fp.map_so_far).
        task = fp.task_correct(batch_id, problems, objects, [self._entry(c) for c in cids])
        return task, refs, rids

    # ----- independent tests for code tools -----

    def _tests_for_code_tools(self) -> None:
        for tool in self.state.map["codeTools"]:
            if tool.get("testsWrittenBy") == "independent" and len(tool.get("tests") or []) >= 2:
                continue
            try:
                parsed = self.call("tests", f"tests.{tool['id']}", fp.task_tests(tool))
            except CallError:
                continue
            tests = (parsed or {}).get("tests") if isinstance(parsed, dict) else None
            if isinstance(tests, list) and tests:
                tool["tests"] = tests
                tool["testsWrittenBy"] = "independent"

    # ----- plan -----

    def plan(self) -> dict[str, Any]:
        prefix_tokens = sum(self.count(m["content"]) for m in self.prefix)
        calls = [{"stage": "frame", "group": "base", "task": self.count(self.frame_task()),
                  "output": self.s.est_frame_output}]
        map_tokens = self.s.est_frame_output // 5  # the frame's items, as the compact index
        for g in self.groups:
            entries = [self._entry(c) for c in g.conditions]
            task = self.count(json.dumps(entries, ensure_ascii=False)) + self.count(json.dumps(self._evidence(g.conditions)))
            calls.append({"stage": "group", "group": g.id, "conditions": len(g.conditions), "task": task + map_tokens,
                          "output": self.s.est_output_per_condition * len(g.conditions)})
            map_tokens += self.s.est_map_tokens_per_condition * len(g.conditions)
        for n in range(self.s.est_tests_calls):
            calls.append({"stage": "tests", "group": f"~{n + 1}", "task": 600, "output": self.s.est_tests_output})
        for n in range(math.ceil(self.s.est_correction_share * len(self.groups))):
            calls.append({"stage": "correct", "group": f"~{n + 1}", "task": 5000, "shared": map_tokens,
                          "output": self.s.est_correction_output})
        price_tier, rates = us.plan_rates(self.s.model)
        corrections = [c for c in calls if c["stage"] == "correct"]
        shared_write = corrections[0]["shared"] if corrections else 0  # the round's map summary: written once
        totals = {"calls": len(calls), "prefixTokens": prefix_tokens, "uncachedTokens": sum(c["task"] for c in calls),
                  "cachedTokens": prefix_tokens * max(0, len(calls) - 1)
                  + sum(c["shared"] for c in corrections[1:]),
                  "cacheWriteTokens": prefix_tokens + shared_write,
                  "outputTokens": sum(c["output"] for c in calls)}
        totals["reasoningTokens"] = round(totals["outputTokens"] * self.s.est_reasoning_share)
        cost = None
        if rates:
            write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
            out = totals["outputTokens"] * (1 + self.s.est_reasoning_share)
            total = (totals["uncachedTokens"] * rates["input"] + totals["cachedTokens"] * rates["cached_input"]
                     + totals["cacheWriteTokens"] * write + out * rates["output"]) / 1e6
            cost = {"total": round(total, 4), "tier": price_tier,
                    "includes": "cache write, cached reads, uncached input, output and "
                                f"reasoning (estimated at {self.s.est_reasoning_share:.0%} of output)"}
        return {"tokenCounter": self.counter_name, "groups": len(self.groups),
                "conditions": sum(len(g.conditions) for g in self.groups),
                "requirementIds": sum(1 for i in self.items.values() if not i.get("mergedInto")),
                "totals": totals, "cost": cost, "calls": calls,
                "assumptions": {k: getattr(self.s, k) for k in self.s.__dataclass_fields__ if k.startswith("est_")}}

    # ----- run -----

    def execute(self) -> dict[str, Any]:
        started = time.strftime("%Y-%m-%dT%H:%M:%S")
        plan = self.plan()
        (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        run_info = self.inventory.get("run") or {}
        if not self.no_calls and not self.s.allow_incomplete_inventory and run_info.get("complete") is False:
            failed = ", ".join(f["key"] for f in run_info.get("failedCalls") or [])
            raise InventoryIncomplete(f"the condition inventory is not finished (missing: {failed or 'unknown'}); "
                                      "finish it first, or rebuild from saved replies with --no-calls")
        self.log(f"{len(self.groups)} groups, {plan['requirementIds']} requirement ids; estimate "
                 f"{(plan['cost'] or {}).get('total')} USD")
        if not self.no_calls and hasattr(self.client, "prewarm") and not self._has_saved_calls():
            try:
                reply = self.client.prewarm(self.prefix, (1,))
            except CallError as error:
                self.failures.append({"key": "prewarm", "code": error.code, "error": str(error)[:500]})
                reply = None
            if reply is not None:
                (self.out / "calls" / "prewarm.json").write_text(
                    json.dumps({"meta": {"prefixSha": self.prefix_sha}, "reply": dict(reply)}, ensure_ascii=False),
                    encoding="utf-8")
                self._record("prewarm", "prewarm", dict(reply), reused=False)

        report: dict[str, Any] = {}
        try:
            frame = self.call("frame", "frame.base", self.frame_task())
            report["frame"] = merge.apply(self.state, frame, "frame.base", set(), frame=True) \
                if isinstance(frame, dict) else {"failed": "no usable reply"}
        except CallError as error:
            report["frame"] = {"failed": f"{error.code}: {error}"}
        for g in self.groups:
            own = self._own_ids(g.conditions)
            self.done_ids |= own
            try:
                parsed = self.call("group", f"group.{g.id}", self.group_task(g))
            except CallError as error:
                report[g.id] = {"failed": f"{error.code}: {error}"}
                continue
            if not isinstance(parsed, dict):
                report[g.id] = {"failed": "no usable reply"}
                continue
            result = merge.apply(self.state, parsed, f"group.{g.id}", own)
            report[g.id] = {k: len(v) for k, v in result.items()}
        self._tests_for_code_tools()
        self.apply_answers()

        initial = self.problems()
        problems = initial
        rounds = []
        for round_no in range(1, self.s.max_rounds + 1):
            # Blocking problems, plus the warnings that mean the map itself is likely wrong (a number its quote does
            # not show, a date that can never be reached, a branch read from the wrong entry). They do not block
            # approval, but the model gets the same bounded rounds to fix them before a reviewer sees them.
            todo = [p for p in problems if p.get("blocking") or p.get("code") in SELF_CORRECTED_WARNINGS]
            if not todo or self.halted is not None:
                break
            round_report: dict[str, Any] = {"round": round_no, "problems": len(todo), "batches": []}
            # One summary for the whole round, sent as a cached block (22,600 tokens for NCT02365467's map: billed in
            # full in each of 59 requests per round before this). Each batch changes only its own items.
            shared = fp.map_so_far(self.map_index())
            for batch_id, batch in self._batches(todo):
                task, refs, rids = self.correct_task(batch_id, batch)
                key = f"correct.R{round_no}.{batch_id}"
                try:
                    parsed = self.call("correct", key, task, shared=shared)
                except CallError as error:
                    round_report["batches"].append({"batch": batch_id, "failed": f"{error.code}: {error}"})
                    continue
                if not isinstance(parsed, dict):
                    round_report["batches"].append({"batch": batch_id, "failed": "no usable reply"})
                    continue
                result = merge.apply(self.state, parsed, key, rids, replaceable=refs)
                round_report["batches"].append({"batch": batch_id, "key": key,
                                                **{k: v for k, v in result.items() if v}})
            self._tests_for_code_tools()
            problems = self.problems()
            round_report["remaining"] = len([p for p in problems if p.get("blocking")])
            rounds.append(round_report)
        return self._write(started, plan, report, initial, problems, rounds)

    # ----- participants -----

    def _participants(self) -> list[dict[str, Any]]:
        if not self.participants:
            return []
        results = []
        for path in sorted(Path(self.participants).glob("*.json")):
            case = json.loads(path.read_text(encoding="utf-8"))
            got = {o["key"]: o for o in follow(self.state.map, case.get("record", {}), case["asOf"], case.get("site"),
                                                case.get("study")).get("occurrences", [])}
            checks = []
            for key, expected in (case.get("expect") or {}).items():
                actual = got.get(key) or {}
                for field_name, want in expected.items():
                    checks.append({"key": key, "field": field_name, "expected": want, "actual": actual.get(field_name),
                                   "match": actual.get(field_name) == want})
            results.append({"name": case.get("name", path.stem), "checks": checks,
                            "matched": sum(c["match"] for c in checks), "total": len(checks)})
        return results

    # ----- outputs -----

    def _write(self, started, plan, report, initial, final, rounds) -> dict[str, Any]:
        st = self.state
        trace = self._trace_rows()
        pdf = self.step1 / "source.pdf"
        if pdf.is_file():
            # What to do at each visit, from the protocol's own schedule tables (no model call), and the rules the
            # map links to each visit. A table that cannot be read leaves the map as drawn.
            from ..activities import attach, read_tables
            try:
                st.map = attach(st.map, read_tables(pdf), trace)
                final = [*final, *(p.as_dict() for p in check_map(st.map) if p.code.startswith("table_"))]
            except Exception as error:  # noqa: BLE001 - activities are an addition; never lose the drawn map
                self.log(f"activities: schedule tables not read ({error})")
        fmap = st.map
        (self.out / "map.json").write_text(json.dumps(fmap, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "traceability.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "traceability.md").write_text(_trace_md(trace), encoding="utf-8")
        for name, data in (("problems-initial", initial), ("problems-final", final), ("corrections", rounds),
                           ("groups", report), ("merge-log", st.log)):
            (self.out / "reports" / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                                               encoding="utf-8")
        usage = us.summarize(self.usage_records, 0.0)
        (self.out / "reports" / "usage.json").write_text(json.dumps({"estimated": plan, "actual": usage,
                                                                     "records": self.usage_records},
                                                                    ensure_ascii=False, indent=1), encoding="utf-8")
        participants = self._participants()
        proof = self._proof(trace, final, participants)
        blocking = [p for p in final if p.get("blocking")]
        result = {"started": started, "out": str(self.out), "groups": len(self.groups), "proof": proof,
                  "initialProblems": len(initial), "remainingBlocking": len(blocking), "rounds": len(rounds),
                  "failedCalls": self.failures, "approvable": not blocking and not self.failures,
                  "estimate": plan.get("cost"), "usage": usage}
        (self.out / "reports" / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
        (self.out / "report.md").write_text(_report_md(result, proof, participants, blocking, trace),
                                            encoding="utf-8")
        return result

    def _trace_rows(self) -> list[dict[str, Any]]:
        rows = []
        for rid, item in self.items.items():
            row = {"requirement": rid, "condition": item["condition"], "kind": item["kind"], "text": item.get("text")}
            if rid in self.state.implements:
                row.update(status="implemented", by=self.state.implements[rid])
                if self.state.cases.get(rid):
                    row["case"] = self.state.cases[rid]
                if self.triggers.get(item["condition"]):
                    row["when"] = self.triggers[item["condition"]]
            elif rid in self.state.dispositions:
                d = self.state.dispositions[rid]
                row.update(status=d["as"], why=d.get("why") or d.get("question") or d.get("id"))
            else:
                row["status"] = "missing"
            rows.append(row)
        return rows

    def _proof(self, trace, final, participants) -> dict[str, Any]:
        expanded, _ = expand(self.state.map)
        kinds = Counter()
        for coll in ("lanes", "steps", "arrows", "inputs", "asks"):
            for item in expanded.get(coll, []):
                kinds[item.get("kind")] += 1
        statuses = Counter(r["status"] for r in trace)
        carriers = merge.case_carriers(self.state.map)
        cases = [r for r in trace if r["kind"] in merge.CASE_KINDS]
        drawn = [r for r in cases if r["status"] == "implemented" and merge.carries_case(r.get("by") or [], carriers)]
        pieces_used = sum(1 for coll in ("steps", "arrows", "lanes") for i in expanded.get(coll, []) if i.get("fromPiece"))
        return {
            "requirements": dict(statuses),
            "scheduleRules": sum(1 for r in trace if r.get("case") == "schedule"),
            "cases": {"total": len(cases), "drawnAsPaths": len(drawn),
                      "disposed": sum(1 for r in cases if r["status"] in ("not_scheduling", "same_as")),
                      "unclear": sum(1 for r in cases if r["status"] == "unclear"),
                      "notDrawn": len(cases) - len(drawn) - sum(1 for r in cases if r["status"] in
                                                                ("not_scheduling", "same_as", "unclear"))},
            "builtInKeywordUses": sum(kinds.values()),
            "byKind": dict(kinds.most_common()),
            "libraryPiecesUsed": pieces_used,
            "combinedPiecesMade": len(self.state.map.get("pieces", [])),
            "formulas": len(self.state.map.get("formulas", [])),
            "codeTools": len(self.state.map.get("codeTools", [])),
            "reviewerQuestions": len(self.state.map.get("questions", [])),
            "staffAsks": len(self.state.map.get("asks", [])),
            "newKeywordRequests": len(self.state.map.get("newKeywordRequests", [])),
            "blockingProblemsLeft": len([p for p in final if p.get("blocking")]),
            "participantChecks": {"matched": sum(p["matched"] for p in participants),
                                  "total": sum(p["total"] for p in participants)},
        }


def _trace_md(rows: list[dict[str, Any]]) -> str:
    lines = ["# Traceability: requirement → map", "", "| Requirement | Kind | Status | Map items / reason |",
             "|---|---|---|---|"]
    for r in rows:
        detail = ", ".join(r.get("by") or []) or str(r.get("why") or "")
        lines.append(f"| {r['requirement']} | {r['kind']} | {r['status']} | {detail.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def _report_md(result, proof, participants, blocking, trace=None) -> str:
    req = proof["requirements"]
    cases = proof.get("cases") or {}
    lines = [
        "# Flow map drawing report", "",
        f"- Approvable: **{result['approvable']}** ({result['remainingBlocking']} blocking problems left after "
        f"{result['rounds']} correction round(s); {len(result['failedCalls'])} failed calls)",
        f"- Requirements: {req}",
        f"- Cases (branches, their actions, exceptions): {cases.get('total', 0)}; drawn as paths "
        f"{cases.get('drawnAsPaths', 0)}, disposed {cases.get('disposed', 0)}, unclear {cases.get('unclear', 0)}, "
        f"not drawn {cases.get('notDrawn', 0)}",
        f"- Built-in keyword uses: {proof['builtInKeywordUses']}; library pieces used: {proof['libraryPiecesUsed']}; "
        f"combined pieces made: {proof['combinedPiecesMade']}; formulas: {proof['formulas']}; code tools: "
        f"{proof['codeTools']}; new keyword requests: {proof['newKeywordRequests']}",
        f"- Questions: reviewer {proof['reviewerQuestions']}; staff asks (judgments) {proof['staffAsks']}",
        f"- Test participants: {proof['participantChecks']['matched']} of {proof['participantChecks']['total']} "
        "expected values matched",
        f"- Estimated cost: {(result['estimate'] or {}).get('total')} USD; actual this run: "
        f"{(result['usage'].get('cost') or {}).get('total')} USD",
    ]
    if blocking:
        lines += ["", "## Blocking problems left", ""] + [f"- `{p.get('where')}` {p.get('code')}: {p.get('message')}"
                                                           for p in blocking[:200]]
    fixed = [r for r in trace or [] if r.get("case") == "schedule" and r.get("when")]
    if fixed:
        lines += ["", f"## Rules drawn on every participant's schedule ({len(fixed)})", "",
                  "The drawing says each trigger below is a fixed point of everyone's schedule. Check that none of "
                  "them is really a case (an event, a finding, a choice) that only some participants have.", ""]
        lines += [f"- {r['requirement']} when “{str(r['when'])[:120]}” → {', '.join(r.get('by') or [])}"
                  for r in fixed[:300]]
    outside = [r for r in trace or [] if r["status"] in ("unclear", "missing")]
    if outside:
        lines += ["", f"## Not in the schedule yet ({len(outside)})", "",
                  "Requirements no map item carries. Answering the question redraws them.", ""]
        lines += [f"- {r['requirement']} ({r['status']}{', ' + str(r['why']) if r.get('why') else ''}): "
                  f"{str(r.get('text') or '').replace(chr(10), ' ')[:200]}" for r in outside[:300]]
    for p in participants:
        bad = [c for c in p["checks"] if not c["match"]]
        if bad:
            lines += ["", f"## {p['name']}: {len(bad)} mismatches", ""] + [
                f"- {c['key']}.{c['field']}: expected {c['expected']}, got {c['actual']}" for c in bad]
    return "\n".join(lines) + "\n"
