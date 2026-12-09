"""Rule generation over a Condition Inventory: groups in order -> global checks -> at most N targeted
correction rounds -> reports. Every call is saved under calls/ with the prefix hash, instruction version,
model and task hash, and reused on a later run, so a resumed run never repeats a successful call."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Callable

from ...kit.llm import parse_json_tolerant
from ..conditions import usage as us
from ..conditions.client import CallError
from ..conditions.run import token_counter
from ..parse import split_pages
from . import checks as rc
from . import inventory as inv
from . import merge
from . import prompts as rp

#: Problems the correction step can act on (structural, tied to objects or requirement ids).
CORRECTABLE = {"invalid_object", "invalid_reference", "pending_in_rule", "type_mismatch", "unrecordable_input",
               "unlinked_input", "missing_input_behaviour", "untriggered_activity", "missing_action", "missing_branch",
               "missing_exception", "missing_mapping", "missing_timing", "unit_mismatch", "missing_window",
               "duplicate_input", "duplicate_rule"}


@dataclass
class Settings:
    model: str = "gpt-6-sol"
    reasoning_effort: str | None = "medium"
    cache_ttl: str = "12h"
    per_minute: int = 10
    group_target: int = 15
    group_max: int = 25
    max_rounds: int = 2
    batch_size: int = 10
    #: A live run refuses an inventory whose own run did not finish, unless this is set (tests, dry checks).
    allow_incomplete_inventory: bool = False
    #: Estimates for --plan. Output per condition is an assumption until a live run measures it; reasoning
    #: was 5% of output in the inventory run.
    est_output_per_condition: int = 380
    est_correction_share: float = 0.25
    est_correction_output: int = 2500
    est_reasoning_share: float = 0.05


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class InventoryIncomplete(RuntimeError):
    """A live run needs a finished inventory (approval, 27 November 2026)."""


class RuleGen:
    def __init__(self, step1: Path, inventory_path: Path, base_path: Path, out: Path, client: Any, settings: Settings,
                 log: Callable[[str], None] = print):
        self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
        self.inventory = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
        base = json.loads(Path(base_path).read_text(encoding="utf-8"))
        self.base_doc, self.removed = merge.prepare_base(base)
        self.pages = split_pages((self.step1 / "protocol.md").read_text(encoding="utf-8"))
        self.items = inv.items(self.inventory)
        self.groups = inv.groups(self.inventory, settings.group_target, settings.group_max)
        self.group_of = {cid: g.id for g in self.groups for cid in g.conditions}
        self.prefix = rp.prefix(self.base_doc)
        self.prefix_sha = _sha(json.dumps(self.prefix, ensure_ascii=False, sort_keys=True))
        self.count, self.counter_name = token_counter()
        self.state = merge.new_state(json.loads(json.dumps(self.base_doc)))
        for item_id, item in self.items.items():
            if item.get("mergedInto"):
                self.state.dispositions[item_id] = {"as": "same_as", "condition": item["mergedInto"], "auto": True,
                                                    "why": "merged into another condition by consolidation", "by": []}
        self.usage_records: list[dict[str, Any]] = []
        self.failures: list[dict[str, Any]] = []
        self.halted: CallError | None = None
        self.no_calls = False
        self._lock = threading.Lock()
        self._next = 0.0
        (self.out / "calls").mkdir(parents=True, exist_ok=True)
        (self.out / "reports").mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------------------------------------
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

    def call(self, stage: str, key: str, task: str) -> Any:
        path = self.out / "calls" / f"{key}.json"
        meta = {"prefixSha": self.prefix_sha, "instructions": rp.VERSION, "model": self.s.model,
                "effort": self.s.reasoning_effort, "taskSha": _sha(task)}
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
            reply = dict(self.client.call([*self.prefix, {"role": "user", "content": task}], (1,)))
        except CallError as error:
            if error.code in ("no_credits", "auth", "no_api_key", "unavailable"):
                self.halted = error
            self.failures.append({"key": key, "code": error.code, "error": str(error)[:500]})
            raise
        path.write_text(json.dumps({"meta": meta, "task": task, "reply": reply}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        self._record(key, stage, reply, reused=False)
        parsed = _parse(reply)
        if parsed is None:  # cut short or not JSON: kept for inspection, called again on the next run
            self.failures.append({"key": key, "code": reply.get("status") or "unreadable",
                                  "error": "the reply was cut short or is not readable JSON"})
        return parsed

    def _has_saved_calls(self) -> bool:
        for path in (self.out / "calls").glob("*.json"):
            if path.stem == "prewarm":
                continue
            saved = json.loads(path.read_text(encoding="utf-8"))
            if (saved.get("meta") or {}).get("prefixSha") == self.prefix_sha:
                return True
        return False

    # ----------------------------------------------------------------------------------------
    def _entry(self, cid: str) -> dict[str, Any]:
        c = self.inventory["conditions"][cid]
        ids = [i for i, it in self.items.items() if it["condition"] == cid]
        out = {"id": cid, "title": c.get("title"), "section": c.get("section"),
               **{k: c.get(k) for k in ("trigger", "population", "period", "criteria", "timing") if c.get(k)},
               "ids": {i: {k: v for k, v in self.items[i].items()
                           if k in ("kind", "text", "action", "modality", "role", "timing", "visits", "activities", "ev") and v}
                       for i in ids},
               "evidence": c.get("ev")}
        if c.get("status") != "identified":
            out["status"] = c.get("status")
        if c.get("unresolved"):
            out["unresolved"] = c["unresolved"]
        if c.get("related"):
            out["related"] = c["related"]
        return out

    def _evidence_for(self, cids: list[str]) -> tuple[dict[str, Any], dict[int, str]]:
        ev_all = self.inventory.get("evidence") or {}
        ids = set()
        for cid in cids:
            c = self.inventory["conditions"][cid]
            ev = c.get("ev") or {}
            ids |= {ev.get("primary"), *(ev.get("supporting") or [])}
            for key in ("actions", "alternatives", "exceptions", "related"):
                for x in c.get(key) or []:
                    ids |= set(x.get("ev") or [])
                    for a in x.get("actions") or []:
                        ids |= set(a.get("ev") or [])
        evidence = {e: {"page": ev_all[e].get("page"), "part": ev_all[e].get("part"), "quote": ev_all[e].get("quote")}
                    for e in sorted(i for i in ids if i in ev_all)}
        pages = {p: self.pages[p] for p in sorted({v["page"] for v in evidence.values() if v.get("page") in self.pages})}
        return evidence, pages

    def _registry(self) -> dict[str, Any]:
        facts = {fid: {"label": f.get("label"), "valueType": f.get("valueType"), "scope": f.get("scope"),
                       "fields": sorted(f.get("fields") or {}) or None, "requestedBy": (self.state.meta.get(fid) or {}).get("requestedBy")}
                 for fid, f in self.state.doc["facts"].items() if f"facts.{fid}" in self.state.generated}
        rules = {rid: {"label": r.get("label"), "trigger": (r.get("trigger") or {}).get("kind"),
                       "implements": sorted(i for i, refs in self.state.trace.items() if f"rules.{rid}" in refs)}
                 for rid, r in self.state.doc["rules"].items()}
        activities = {aid: a.get("label") for aid, a in self.state.doc["activities"].items()
                      if f"activities.{aid}" in self.state.generated and f"activities.{aid}" not in self.state.base}
        return {k: {kk: {x: y for x, y in vv.items() if y} if isinstance(vv, dict) else vv for kk, vv in v.items()}
                for k, v in {"facts": facts, "rules": rules, "activities": activities}.items() if v}

    def _context(self, group: inv.Group) -> list[dict[str, Any]]:
        out = []
        for cid in group.context:
            c = self.inventory["conditions"][cid]
            disposed = {i: d for i, d in self.state.dispositions.items() if self.items[i]["condition"] == cid}
            out.append({"id": cid, "title": c.get("title"), "group": self.group_of.get(cid),
                        **({"dispositions": disposed} if disposed else {})})
        return out

    def generate_task(self, group: inv.Group) -> str:
        entries = [self._entry(cid) for cid in group.conditions]
        evidence, pages = self._evidence_for(group.conditions)
        return rp.task_generate(group.as_dict(), entries, evidence, pages, self._context(group), self._registry())

    # ----------------------------------------------------------------------------------------
    def problems(self) -> list[rc.Problem]:
        st = self.state
        found = rc.all_problems(st.doc, self.items, st.dispositions, st.trace, self.inventory["conditions"],
                                st.generated, st.owners, base=st.base, meta=st.meta)
        for r in st.rejected:
            collection, oid = r["object"].split(".", 1)
            if oid not in (st.doc.get(collection) or {}):
                found.append(rc.Problem("invalid_object", r["object"], [i for i in r["items"] if i in self.items],
                                        f"was not kept: {r['error']}", detail={"value": r["value"]}))
        unique = {}
        for p in found:
            unique.setdefault(p.key(), p)
        return list(unique.values())

    def _closest_group(self, p: rc.Problem) -> str | None:
        """For a problem with no requirement id (an activity no rule starts): the group whose requirement texts share
        the most words with the object's label. Only decides which request it travels in."""
        collection, _, oid = p.object.partition(".")
        label = ((self.state.doc.get(collection) or {}).get(oid) or {}).get("label") or oid.replace("_", " ")
        wanted = _content_words(label)
        best, score = None, 0.0
        for item in self.items.values():
            gid = self.group_of.get(item["condition"])
            words = _content_words(f"{item.get('text') or ''} {self.inventory['conditions'][item['condition']].get('title') or ''}")
            overlap = len(wanted & words) / len(wanted) if wanted else 0.0
            if gid and overlap > score:
                best, score = gid, overlap
        return best if score >= 0.5 else None

    def _batches(self, problems: list[rc.Problem]) -> list[tuple[str, list[rc.Problem]]]:
        by_group: dict[str, list[rc.Problem]] = {}
        unplaced: list[rc.Problem] = []
        for p in problems:
            groups = sorted({self.group_of[c] for c in (self.items[i]["condition"] for i in p.items if i in self.items)
                             if c in self.group_of})
            gid = groups[0] if groups else self._closest_group(p)
            if gid:
                by_group.setdefault(gid, []).append(p)
            else:
                unplaced.append(p)
        out = []
        for gid, plist in by_group.items():
            for n in range(0, len(plist), self.s.batch_size):
                out.append((f"{gid}.{n // self.s.batch_size + 1}", plist[n:n + self.s.batch_size]))
        # problems tied to no group ride along in a request that has room, so they cost no extra call
        for p in unplaced:
            room = next((b for b in out if len(b[1]) < self.s.batch_size), None)
            if room:
                room[1].append(p)
            else:
                out.append((f"global.{sum(1 for b in out if b[0].startswith('global.')) + 1}", [p]))
        return out

    def correct_task(self, batch_id: str, problems: list[rc.Problem]) -> tuple[str, set[str], set[str]]:
        """(task, objects the reply may replace or remove, requirement ids whose dispositions it may set).
        Only what a problem names can change: the object itself, or for a requirement-level problem the objects
        implementing that requirement. A repeated original or the conditions behind an input come read only."""
        objects: dict[str, Any] = {}
        context: dict[str, Any] = {}
        refs: set[str] = set()
        scope: set[str] = set()
        mentioned: set[str] = set()

        def value_of(ref: str, p: rc.Problem | None = None) -> Any:
            collection, _, oid = ref.partition(".")
            value = (self.state.doc.get(collection) or {}).get(oid)
            if value is None and p is not None:
                value = p.detail.get("value")
            return value

        for p in problems:
            ids = {i for i in p.items if i in self.items}
            mentioned |= ids
            if p.object.startswith("item "):
                scope |= ids
                for ref in self.state.trace.get(p.object[5:], []):
                    if value_of(ref) is not None:
                        objects[ref] = value_of(ref)
                        refs.add(ref)
                continue
            if not p.object.startswith("facts."):
                scope |= ids  # a rule or activity problem may change the dispositions of what it implements
            value = value_of(p.object, p)
            if value is not None:
                objects[p.object] = value
                refs.add(p.object)
            if p.detail.get("same_as"):
                original = f"{p.object.split('.', 1)[0]}.{p.detail['same_as']}"
                if value_of(original) is not None:
                    context[original] = value_of(original)
        for ref in list(context):
            if ref in objects:
                context.pop(ref)
        cids = sorted({self.items[i]["condition"] for i in mentioned})
        entries = [self._entry(cid) for cid in cids]
        evidence, pages = self._evidence_for(cids)
        task = rp.task_correct(batch_id, [p.as_dict() for p in problems], objects, entries, evidence, pages,
                               self._registry(), context)
        return task, refs, scope

    # ----------------------------------------------------------------------------------------
    def plan(self) -> dict[str, Any]:
        prefix_tokens = sum(self.count(m["content"]) for m in self.prefix)
        calls = []
        facts_so_far = 0
        for g in self.groups:
            task = self.count(self.generate_task(g)) + 60 * facts_so_far
            calls.append({"stage": "generate", "group": g.id, "conditions": len(g.conditions), "task": task,
                          "output": self.s.est_output_per_condition * len(g.conditions)})
            facts_so_far += max(1, len(g.conditions) // 4)
        corrections = math.ceil(self.s.est_correction_share * len(self.groups))
        for n in range(corrections):
            calls.append({"stage": "correct", "group": f"~{n + 1}", "task": 4000, "output": self.s.est_correction_output})
        price_tier, rates = us.plan_rates(self.s.model)
        totals = {"calls": len(calls), "prefixTokens": prefix_tokens, "uncachedTokens": sum(c["task"] for c in calls),
                  "cachedTokens": prefix_tokens * max(0, len(calls) - 1), "cacheWriteTokens": prefix_tokens,
                  "outputTokens": sum(c["output"] for c in calls)}
        totals["reasoningTokens"] = round(totals["outputTokens"] * self.s.est_reasoning_share)
        cost = None
        if rates:
            write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]

            def usd(calls_subset):
                n = len(calls_subset)
                out = sum(c["output"] for c in calls_subset) * (1 + self.s.est_reasoning_share)
                return (sum(c["task"] for c in calls_subset) * rates["input"] + prefix_tokens * max(0, n) * rates["cached_input"]
                        + out * rates["output"]) / 1e6

            gen = [c for c in calls if c["stage"] == "generate"]
            cor = [c for c in calls if c["stage"] == "correct"]
            cost = {"generation": round(usd(gen) + prefix_tokens * (write - rates["cached_input"]) / 1e6, 4),
                    "corrections": round(usd(cor), 4)}
            cost["total"] = round(cost["generation"] + cost["corrections"], 4)
            cost["tier"] = price_tier
            cost["includes"] = "cache write, cached reads, uncached input, output and reasoning (estimated at "
            cost["includes"] += f"{self.s.est_reasoning_share:.0%} of output)"
        return {"tokenCounter": self.counter_name, "groups": len(self.groups),
                "conditions": sum(len(g.conditions) for g in self.groups),
                "requirementIds": sum(1 for i in self.items.values() if not i.get("mergedInto")),
                "totals": totals, "cost": cost, "calls": calls,
                "assumptions": {"outputPerCondition": self.s.est_output_per_condition,
                                "correctionShare": self.s.est_correction_share, "maxRounds": self.s.max_rounds}}

    # ----------------------------------------------------------------------------------------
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
        if not self.no_calls and hasattr(self.client, "prewarm"):
            pre = self.out / "calls" / "prewarm.json"
            if not self._has_saved_calls():  # a fresh run: write the shared prefix to the cache once, up front
                try:
                    reply = self.client.prewarm(self.prefix, (1,))
                except CallError as error:
                    self.failures.append({"key": "prewarm", "code": error.code, "error": str(error)[:500]})
                    reply = None
                if reply is not None:
                    pre.write_text(json.dumps({"meta": {"prefixSha": self.prefix_sha}, "reply": dict(reply)},
                                              ensure_ascii=False), encoding="utf-8")
                    self._record("prewarm", "prewarm", dict(reply), reused=False)

        group_report = {}
        for g in self.groups:
            try:
                parsed = self.call("generate", f"generate.{g.id}", self.generate_task(g))
            except CallError as error:
                group_report[g.id] = {"failed": f"{error.code}: {error}"}
                continue
            if not isinstance(parsed, dict):
                group_report[g.id] = {"failed": "no usable reply"}
                continue
            own = {i for i, item in self.items.items() if item["condition"] in g.conditions}
            result = merge.apply(self.state, parsed, self.items, self.inventory.get("evidence") or {},
                                 stage="generate", key=f"generate.{g.id}", item_scope=own)
            group_report[g.id] = {"applied": len(result["applied"]), "rejected": len(result["rejected"])}

        initial = self.problems()
        problems = initial
        rounds = []
        for round_no in range(1, self.s.max_rounds + 1):
            todo = [p for p in problems if p.critical and p.category in CORRECTABLE]
            if not todo or self.halted is not None:
                break
            round_report = {"round": round_no, "problems": len(todo), "batches": []}
            for batch_id, batch in self._batches(todo):
                task, refs, item_ids = self.correct_task(batch_id, batch)
                key = f"correct.R{round_no}.{batch_id}"
                try:
                    parsed = self.call("correct", key, task)
                except CallError as error:
                    round_report["batches"].append({"batch": batch_id, "failed": f"{error.code}: {error}"})
                    continue
                if not isinstance(parsed, dict):
                    round_report["batches"].append({"batch": batch_id, "failed": "no usable reply"})
                    continue
                result = merge.apply(self.state, parsed, self.items, self.inventory.get("evidence") or {},
                                     stage="correct", key=key, replaceable=refs, item_scope=item_ids)
                round_report["batches"].append({"batch": batch_id, "key": key, "problems": [p.key() for p in batch],
                                                "applied": result["applied"], "rejected": result["rejected"]})
            problems = self.problems()
            round_report["remaining"] = len([p for p in problems if p.critical])
            rounds.append(round_report)
        return self._write(started, plan, group_report, initial, problems, rounds)

    # ----------------------------------------------------------------------------------------
    def _write(self, started, plan, group_report, initial, final, rounds) -> dict[str, Any]:
        st = self.state
        critical = [p for p in final if p.critical]
        doc = st.doc
        n = 0
        for p in critical:
            n += 1
            doc["openItems"][f"oi_rulegen_{n:03d}"] = {
                "reason": "missing_reference",
                "description": f"Rule generation left a {p.category.replace('_', ' ')} unresolved for "
                               f"{p.object} ({', '.join(p.items) or 'no requirement id'}): {p.message}"[:2000],
                "affects": [_affects(doc, p.object)], "blocking": True}
        unsupported = {i: d for i, d in st.dispositions.items() if d.get("as") == "unsupported"}
        unresolved = {i: d for i, d in st.dispositions.items() if d.get("as") == "unresolved"}
        # A requirement that cannot be implemented stays visible and blocks approval until someone decides.
        for item_id, d in {**unresolved, **unsupported}.items():
            n += 1
            what = (f"needs an engine capability that does not exist: {d.get('capability')}"
                    if d.get("as") == "unsupported" else "could not be turned into a rule")
            doc["openItems"][f"oi_rulegen_{n:03d}"] = {
                "reason": "unsupported" if d.get("as") == "unsupported" else "ambiguous",
                "description": f"Requirement {item_id} ({(self.items[item_id].get('text') or '')[:300]}) {what}"
                               f"{': ' + d['why'] if d.get('why') else ''}"[:2000],
                "affects": [{"collection": "protocol", "id": "protocol"}], "blocking": True}
        approvable = not critical and not unresolved and not unsupported
        trace_rows = self._trace_rows(final)
        status_counts: dict[str, int] = {}
        for row in trace_rows:
            status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
        summary = us.summarize(self.usage_records, 0.8)
        all_saved = []
        for path in sorted((self.out / "calls").glob("*.json")):
            reply = (json.loads(path.read_text(encoding="utf-8")).get("reply") or {})
            counts = us.normalize(reply.get("usage"))
            all_saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts, "reused": False,
                              "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply)),
                                   "status": reply.get("status")})
        files = {
            "definition.json": doc,
            "inputs.json": self._inputs(),
            "traceability.json": trace_rows,
            "reports/coverage.json": {"statuses": status_counts, "byKind": self._by_kind(trace_rows),
                                      "groups": group_report, "approvable": approvable,
                                      "note": "Structural coverage only; it does not prove the rules are clinically correct."},
            "reports/problems-initial.json": [p.as_dict() for p in initial],
            "reports/problems-final.json": [p.as_dict() for p in final],
            "reports/corrections.json": {"rounds": rounds, "history": st.history},
            "reports/unresolved.json": {"critical": [p.as_dict() for p in critical], "disposedUnresolved": unresolved},
            "reports/unsupported.json": unsupported,
            "reports/schedule-reconciliation.json": self._reconciliation(final),
            "reports/usage.json": {"estimated": plan, "actual": us.summarize(all_saved, 0.8),
                                   "thisInvocation": summary, "failedCalls": self.failures},
        }
        for name, data in files.items():
            (self.out / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "traceability.md").write_text(_trace_md(trace_rows), encoding="utf-8")
        return {"groups": len(self.groups), "statuses": status_counts, "initialProblems": len(initial),
                "remainingCritical": len(critical), "rounds": len(rounds), "approvable": approvable,
                "unresolvedRequirements": len(unresolved), "unsupportedRequirements": len(unsupported),
                "failedCalls": self.failures, "usage": summary, "estimate": plan["cost"], "out": str(self.out),
                "started": started}

    def _trace_rows(self, final: list[rc.Problem]) -> list[dict[str, Any]]:
        st = self.state
        open_by_item: dict[str, list[str]] = {}
        for p in final:
            if p.critical:
                for i in p.items:
                    open_by_item.setdefault(i, []).append(p.category)
        rows = []
        for item_id, item in self.items.items():
            disp = st.dispositions.get(item_id) or {}
            refs = sorted(set(st.trace.get(item_id, [])) | set(disp.get("by") or []))
            rules = [r.split(".", 1)[1] for r in refs if r.startswith("rules.")]
            inputs = sorted({f for r in rules if r in st.doc["rules"] for f in rc._facts_read(st.doc["rules"][r])})
            affected = sorted({(a.get("target") or {}).get("activity") or (a.get("target") or {}).get("track") or a.get("fact")
                               for r in rules if r in st.doc["rules"] for a in st.doc["rules"][r].get("actions") or []} - {None})
            how = disp.get("as")
            if item_id in open_by_item:
                status = "open: " + ", ".join(sorted(set(open_by_item[item_id])))
            elif how in rc.IMPLEMENTED:
                status = "implemented"
            elif how:
                status = how
            else:
                status = "missing"
            rows.append({"item": item_id, "condition": item["condition"], "kind": item["kind"], "text": item.get("text"),
                         "evidence": item.get("ev"), "disposition": how, "by": refs, "inputs": inputs,
                         "rules": rules, "affects": affected, "status": status,
                         **({k: disp[k] for k in ("why", "capability", "condition") if k in disp} if disp else {})})
        return rows

    @staticmethod
    def _by_kind(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for row in rows:
            bucket = out.setdefault(row["kind"], {})
            key = "implemented" if row["status"] == "implemented" else row["status"].split(":")[0]
            bucket[key] = bucket.get(key, 0) + 1
        return out

    def _inputs(self) -> dict[str, Any]:
        st = self.state
        used = {f for r in st.doc["rules"].values() for f in rc._facts_read(r)}
        out = {}
        for fid, fact in st.doc["facts"].items():
            ref = f"facts.{fid}"
            origin = "generated" if ref in st.generated and ref not in st.base else (
                "extended" if ref in st.generated else "base")
            if origin == "base" and fid not in used:
                continue
            meta = st.meta.get(fid) or {}
            out[fid] = {"label": fact.get("label"), "valueType": fact.get("valueType"), "scope": fact.get("scope"),
                        "capture": fact.get("capture"), "roles": fact.get("captureRoles") or fact.get("approvalRoles"),
                        "fields": fact.get("fields"), "choices": fact.get("choices"), "unit": fact.get("unit"),
                        "occurrences": fact.get("occurrences"), "origin": origin,
                        "usedByRules": sorted(rid for rid, r in st.doc["rules"].items() if fid in rc._facts_read(r)),
                        "requestedBy": meta.get("requestedBy"), "description": meta.get("description"),
                        "collection": meta.get("collection"), "whenMissing": meta.get("whenMissing"),
                        "evidence": fact.get("source"),
                        "appSupport": "backend v3 engine and participant record only; no app screen reads v3 inputs yet"}
        return out

    def _reconciliation(self, final: list[rc.Problem]) -> dict[str, Any]:
        doc = self.state.doc
        pending_acts = sorted(aid for aid, a in doc["activities"].items()
                              if any(n.get("kind") == "pending" for n in rc.walk(a.get("schedule"))))
        unstated = sorted(aid for aid, a in doc["activities"].items()
                          if any(n.get("windowStatus") in ("unstated", "pending") for n in rc.walk(a.get("schedule"))))
        temporal = [p.as_dict() for p in final if p.category in ("missing_timing", "unit_mismatch", "missing_window")]
        untriggered = [p.object for p in final if p.category == "untriggered_activity"]
        patched = sorted({h["object"] for h in self.state.history if h.get("change") == "patched"})
        added = sorted(ref for ref in self.state.generated if ref.startswith("activities.") and ref not in self.state.base)
        names = {_norm(aid) for aid in doc["activities"]} | {_norm(a.get("label", "")) for a in doc["activities"].values()}
        unmatched = []
        for item_id, item in self.items.items():
            for name in [*(item.get("visits") or []), *(item.get("activities") or [])]:
                if isinstance(name, str) and _norm(name) not in names:
                    unmatched.append({"item": item_id, "names": name})
        return {"activitiesWithPendingTiming": pending_acts, "activitiesWithoutStatedWindow": unstated,
                "temporalProblemsOpen": temporal, "eventOnlyWithoutTrigger": untriggered,
                "activitiesPatched": patched, "activitiesAdded": added,
                "inventoryNamesWithoutActivity": unmatched,
                "openItemsNoLongerReferenced": sorted(
                    oid for oid in doc["openItems"] if _mentions(self.base_doc, oid) and not _mentions(doc, oid)),
                "replacedFromBase": {"rules": sorted(self.removed["rules"]), "openItems": sorted(self.removed["openItems"]),
                                     "listEntries": self.removed["listEntries"]},
                "note": "A window the protocol does not state stays unstated; only stated requirements become problems."}


AFFECTABLE = {"facts", "anchors", "tracks", "activities", "doses", "rules", "calculations"}


def _affects(doc: dict[str, Any], ref: str) -> dict[str, str]:
    collection, _, oid = ref.partition(".")
    if collection in AFFECTABLE and oid in (doc.get(collection) or {}):
        return {"collection": collection, "id": oid}
    return {"collection": "protocol", "id": "protocol"}


_STOP = {"the", "and", "for", "with", "after", "before", "from", "this", "that", "are", "all", "any", "not",
         "per", "each", "into", "onto", "when", "then", "than", "visit", "visits"}


def _content_words(text: str) -> set[str]:
    import re

    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in _STOP}


def _mentions(doc: dict[str, Any], oid: str) -> bool:
    """Whether anything outside openItems names this open item (a placeholder or precedence entry waiting on it)."""
    return f'"{oid}"' in json.dumps({k: v for k, v in doc.items() if k != "openItems"}, ensure_ascii=False)


def _norm(text: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _parse(reply: dict[str, Any]) -> Any:
    if reply.get("status") != "complete" or not (reply.get("text") or "").strip():
        return None
    try:
        return parse_json_tolerant(reply["text"])
    except Exception:  # noqa: BLE001
        return None


def _trace_md(rows: list[dict[str, Any]]) -> str:
    lines = ["# Traceability: quotation → condition → input → branch/action → rule → affected item", "",
             "| Requirement | Kind | Evidence | Inputs | Rules | Affects | Status |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        cell = lambda v: (", ".join(v) if isinstance(v, list) else str(v or "")).replace("|", "/")
        lines.append(f"| {r['item']} | {r['kind']} | {cell(r['evidence'])} | {cell(r['inputs'])} | {cell(r['rules'])} | "
                     f"{cell(r['affects'])} | {r['status']}{' — ' + cell(r.get('why')) if r.get('why') else ''} |")
    return "\n".join(lines) + "\n"
