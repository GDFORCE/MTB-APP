"""Visit and path inventory over a step-1 folder and its finished condition list.

Order: document check and table reading (program) -> prewarm -> FRAME (one call: every visit, event and branch of
the whole protocol, numbered) -> DETAIL per section (parallel; timing, windows, anchors, repeats, activities, links,
every condition of the section accounted for) -> checks and paths (program) -> REVIEW per section (what is missing
or wrong, every problem answered) -> checks and paths again -> reports.

Each request carries the complete protocol as a cached prefix (its own instructions, so its own cache, written once).
The current map, the program's table reading and every condition's title are a second shared block, identical for
every call of a stage. Replies are merged in section order, so ids are the same on every rebuild, and every call is
saved: a later run reuses a saved reply with the same key and never pays twice (``--no-calls`` rebuilds for free).
The machinery (client, cache keys, quotation check and repair, splitting a section whose reply was cut short, usage
and cost) is the condition list's, reused unchanged.

**The rule book (vi-2, the default)** merges the condition list into this step: no condition list is read or needed.
The program cuts the protocol into sections itself (the condition list's own section code, from the protocol's
headings), the shared block holds the current rule book and the table reading only, and the output adds inputs,
rules, conventions, questions (the rule book's and the program's) and excluded requirements. A vi-1 run
(``--instructions vi-1``) still needs the finished condition list and works exactly as before.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Callable

from ..conditions import requests as crq
from ..conditions import sections as sec_mod
from ..conditions import usage as us
from ..conditions import verify
from ..conditions.client import CallError
from ..conditions.run import Run, Settings, StopRun, token_counter
from ..document import printed_pages
from . import model as mdl
from . import requests as vrq
from .paths import BLOCKING, REVIEW, Checker
from .tables import read_tables, tables_text


@dataclass
class VisitSettings(Settings):
    instructions: str = vrq.INSTRUCTIONS_VERSION
    #: Not measured yet (no live run): the first run's reports/usage.json gives the real sizes.
    est_output: dict[str, int] = field(default_factory=lambda: {
        "frame": 8000, "detail": 5000, "review": 3000, "repair": 1500})
    #: The rule book also writes every rule in full (the condition list measured 8.5k tokens per section for that
    #: alone, 21% less as compact JSON). Not measured yet.
    est_output_rule_book: dict[str, int] = field(default_factory=lambda: {
        "frame": 10000, "detail": 10000, "review": 4000, "repair": 1500})


class VisitRun(Run):
    def __init__(self, step1: Path, out: Path, client: Any, settings: VisitSettings,
                 conditions_path: Path | None = None, log: Callable[[str], None] = print, plan_only: bool = False):
        """``plan_only``: an estimate only. A vi-1 estimate may be made before the condition list exists; a vi-1 run
        may not. A rule-book run (vi-2) never reads a condition list."""
        self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
        self.legacy = not vrq.is_rule_book(settings.instructions)
        self.pages_doc = json.loads((self.step1 / "pages.json").read_text(encoding="utf-8"))
        self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
        pdf = self.step1 / "source.pdf"
        self.pdf_bytes = pdf.read_bytes() if pdf.is_file() else b""
        reply_path = self.step1 / "llamaparse.json"
        self.reply = json.loads(reply_path.read_text(encoding="utf-8")).get("reply") if reply_path.is_file() else None
        self.records = {r["page"]: r for r in self.pages_doc["pages"]}
        self.index = verify.PageIndex(self.pages_doc)
        self.conditions_path = Path(conditions_path) if conditions_path else self.step1 / "conditions" / "inventory.json"
        if self.legacy:
            self.inventory = json.loads(self.conditions_path.read_text(encoding="utf-8")) \
                if self.conditions_path.is_file() else None
            problem = (f"No condition list at {self.conditions_path}: build it first (python -m app.protocol_v3.conditions)."
                       if self.inventory is None else
                       "The condition list is unfinished (run.complete is false); finish it first, so every condition can "
                       "be accounted for." if (self.inventory.get("run") or {}).get("complete") is False else None)
            if problem and not plan_only:
                raise StopRun(problem)
        else:
            self.inventory, problem = None, None  # the rule book finds the conditions itself
        self.plan_note = problem
        self.inventory = self.inventory or {"conditions": {}, "sections": []}
        self.prefix = vrq.prefix(self.markdown, settings.instructions)
        self.prefix_sha = crq.prefix_sha(self.prefix)
        self.instructions_id = settings.instructions
        self.count, self.counter_name = token_counter()
        self.usage_records: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._next_start = 0.0
        self.sections = [sec_mod.Section(s["id"], s["title"], list(s.get("headings") or []), list(s["spans"]),
                                         list(s.get("extras") or []), int(s.get("tokens") or 0), s.get("source") or "outline")
                         for s in self.inventory.get("sections") or [] if s.get("spans")]
        self.section_report = {"source": "the condition list's own sections", "count": len(self.sections)}
        if not self.sections and plan_only:
            # The same sections a run will build (program outline only; no AI outline in a dry run).
            self.build_sections(allow_ai_outline=False)
            self.section_report = {**self.section_report, "source": "built by the program for the estimate"}
        if not self.sections and self.legacy:
            raise StopRun("The condition list has no sections with their page spans; rebuild it with the current code.")
        # A rule-book run builds its sections when it starts (execute), after --no-calls is known: an AI outline is
        # then reused from its saved reply, never called without leave.
        self.results: dict[str, dict[str, Any]] = {}
        self.halted: CallError | None = None
        self.failures: list[dict[str, Any]] = []
        self.no_calls = False
        self.store = mdl.new_store()
        self.tables: dict[str, Any] = {"tables": [], "note": "not read yet"}
        self.document: dict[str, Any] = {}
        self.stage_reports: dict[str, Any] = {}
        self.coverage_missing: list[str] = []
        (self.out / "calls").mkdir(parents=True, exist_ok=True)
        (self.out / "reports").mkdir(parents=True, exist_ok=True)

    @property
    def global_section(self) -> str:
        """The section that gets the problems with no section of their own (no entry visit, a partial document)."""
        return self.sections[0].id

    def ensure_sections(self) -> None:
        """A rule-book run cuts the protocol into sections itself, with the condition list's own section code (the
        protocol's headings; an AI outline only when they cannot be used, reused from its saved reply)."""
        if self.sections:
            return
        try:
            self.build_sections(allow_ai_outline=True)
            source = "built by the program from the protocol's headings"
        except CallError:  # --no-calls with no saved outline, or no credit: the program's outline alone
            self.failures = [f for f in self.failures if not str(f.get("key")).startswith("outline.")]
            self.build_sections(allow_ai_outline=False)
            source = "built by the program from the protocol's headings (no AI outline: the call was not possible)"
        self.section_report = {**self.section_report, "source": source, "count": len(self.sections)}
        if not self.sections:
            raise StopRun("No sections could be built from the protocol.")

    # ------------------------------------------------------------------------------------------------
    def condition_lines(self) -> list[str]:
        if not self.legacy:
            return []
        return [f"{cid} ({c.get('section')}): {c.get('title')}" for cid, c in (self.inventory.get("conditions") or {}).items()
                if not c.get("mergedInto")]

    def own_conditions(self, sec: sec_mod.Section) -> list[str]:
        if not self.legacy:
            return []
        base = sec.id.rstrip("ab") if sec.source == "split_after_cut_short" else sec.id
        out = []
        for cid, c in (self.inventory.get("conditions") or {}).items():
            if c.get("mergedInto") or c.get("section") not in (sec.id, base):
                continue
            actions = "; ".join(f"{a.get('modality')} {a.get('text')}" for a in c.get("actions") or [])
            out.append(f"{cid}: {c.get('title')} | when: {(c.get('trigger') or {}).get('v') or ''} | {actions}")
        return out

    def whole(self) -> sec_mod.Section:
        pages = sorted(self.records)
        return sec_mod.Section("all", "Whole protocol", ["whole protocol"],
                               [{"page": pages[0], "start": 0, "end": 0}, {"page": pages[-1], "start": 0, "end": 0}])

    def page_sections(self) -> dict[int, str]:
        out: dict[int, str] = {}
        for sec in self.sections:
            for s in sec.spans:
                out.setdefault(s["page"], sec.id)
            for e in sec.extras:
                out.setdefault(e["page"], sec.id)
        return out

    # The tasks of this run's instructions: vi-1 carries the condition list, the rule book (vi-2) does not.
    def _task_frame(self, tables: str) -> str:
        return vrq.task_frame(tables, self.condition_lines()) if self.legacy else vrq.task_frame_v2(tables)

    def _task_detail(self, sec: sec_mod.Section, copy: str | None, problems: list[str] | None = None) -> str:
        if self.legacy:
            return vrq.task_detail(sec.as_dict(), copy, self.own_conditions(sec), problems)
        return vrq.task_detail_v2(sec.as_dict(), copy, problems)

    def _task_review(self, sec: sec_mod.Section, own_items: list[str], problems: list[str],
                     unaccounted: list[str]) -> str:
        if self.legacy:
            return vrq.task_review(sec.as_dict(), self._copy(sec), own_items, problems, unaccounted)
        return vrq.task_review_v2(sec.as_dict(), self._copy(sec), own_items, problems)

    def _shared(self, title: str, tables: str) -> dict[str, Any]:
        map_text = "\n".join(mdl.map_lines(self.store))
        if self.legacy:
            return vrq.shared_block(title, map_text, tables, self.condition_lines())
        return vrq.shared_block_v2(title, map_text, tables)

    def read_inputs(self) -> None:
        self.document = printed_pages(self.pages_doc)
        self.tables = read_tables(self.pdf_bytes) if self.pdf_bytes else {
            "tables": [], "note": "No source.pdf in the step-1 folder; the program could not read the tables."}

    # ------------------------------------------------------------------------------------------------
    # Plan (no calls)

    def plan(self) -> dict[str, Any]:
        prefix_tokens = self.count(self.prefix[0]["content"]) + self.count(self.prefix[1]["content"])
        tables = self.count(tables_text(self.tables))
        conds = self.count("\n".join(self.condition_lines()))
        n = len(self.sections)
        est = self.s.est_output if self.legacy else self.s.est_output_rule_book
        # The map's compact lines; the rule book also carries inputs and rules. Measured on the first run.
        est_map = (120 if self.legacy else 220) * max(10, 3 * n)
        shared = est_map + tables + conds
        calls: list[dict[str, Any]] = [{"stage": "prewarm", "section": "all", "input": prefix_tokens, "task": 0, "output": 0}]
        calls.append({"stage": "frame", "section": "all", "task": tables + conds,
                      "input": prefix_tokens + tables + conds, "output": est["frame"]})
        for sec in self.sections:
            copy = self._copy(sec) or ""
            task = self.count(self._task_detail(sec, copy))
            calls.append({"stage": "detail", "section": sec.id, "task": task, "shared": shared,
                          "input": prefix_tokens + shared + task, "output": est["detail"]})
            review = task + 1500
            calls.append({"stage": "review", "section": sec.id, "task": review, "shared": shared,
                          "input": prefix_tokens + shared + review, "output": est["review"]})
        for i in range(math.ceil(0.25 * (n + 1))):
            calls.append({"stage": "repair", "section": f"~{i + 1}", "task": 1500, "input": prefix_tokens + 1500,
                          "output": est["repair"]})
        table = us.prices()["models"].get(self.s.model)
        made = calls[1:]
        explicit = self.s.cache_mode == "explicit"
        task_tokens = sum(c["task"] for c in made)
        shared_calls = [c for c in made if c.get("shared")]
        total = {"calls": len(made), "inputTokens": sum(c["input"] for c in made),
                 "cacheWriteTokens": prefix_tokens + 2 * shared + (0 if explicit else task_tokens),
                 "cachedTokens": prefix_tokens * len(made) + max(0, shared * (len(shared_calls) - 2)),
                 "uncachedTokens": task_tokens if explicit else 0,
                 "outputTokens": sum(c["output"] for c in calls)}
        cost = None
        if table:
            long_tier = max(c["input"] for c in calls) > table["long_context_above"]
            tier, rates = us.plan_rates(self.s.model, long=long_tier)
            rates = rates or table["long" if long_tier else "standard"]
            write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
            cost = {"cacheWrite": round(total["cacheWriteTokens"] * write / 1e6, 4),
                    "cached": round(total["cachedTokens"] * rates["cached_input"] / 1e6, 4),
                    "uncached": round(total["uncachedTokens"] * rates["input"] / 1e6, 4),
                    "output": round(total["outputTokens"] * rates["output"] / 1e6, 4), "longContext": long_tier}
            cost["total"] = round(sum(v for k, v in cost.items() if k != "longContext"), 4)
            cost["outputIfReasoningDoublesIt"] = round(cost["total"] + cost["output"], 4)
            cost["tier"] = tier
        return {"tokenCounter": self.counter_name, "prefixTokens": prefix_tokens, "sections": n, "totals": total,
                "cost": cost, "calls": calls,
                "beforeConditionList": self.plan_note,
                "assumptions": {"outputPerCall": est, "mapTokens": est_map,
                                "note": "output sizes are not measured yet; the first run's usage report gives them",
                                "repairs": "one for every fourth call", "instructions": self.instructions_id}}

    # ------------------------------------------------------------------------------------------------
    # One reply: shape, quotations, retry

    def _ask(self, stage: str, sec: sec_mod.Section, task: Callable[[list[str] | None], str],
             shared: dict[str, Any] | None) -> dict[str, Any]:
        """A reply checked for shape (one retry with the problems) and quotations (one repair call)."""
        problems: list[str] | None = None
        for attempt in (0, 1):
            parsed, reply = self.call(stage, sec.id, attempt, task(problems), shared)
            if reply.get("status") == "cut_short":
                return {"cutShort": True}
            shape = mdl.shape_problems(parsed)
            if not shape:
                break
            problems = shape
            if attempt == 1:
                return {"failed": f"reply unusable after a retry: {shape[:3]}", "parsed": None}
        assert isinstance(parsed, dict)
        evidence = {str(k): {kk: v[kk] for kk in ("page", "part", "quote", "interpreted") if kk in v}
                    for k, v in (parsed.get("evidence") or {}).items() if isinstance(v, dict)}
        holder: dict[str, Any] = {}
        for kind in (*mdl.KINDS, "unplaced", *mdl.NOTES):
            for i, item in enumerate(parsed.get(kind) or []):
                if isinstance(item, dict):
                    holder[f"{kind}:{i}"] = {"ev": {"primary": None, "supporting": mdl._evidence_ids(item)}}
        if isinstance(parsed.get("conventions"), dict):
            holder["conventions"] = {"ev": {"primary": None, "supporting": mdl._evidence_ids(parsed["conventions"])}}
        quotes = self.verify_and_repair(sec, holder, evidence, f"{stage}_repair")
        return {"parsed": parsed, "evidence": evidence, "quotes": quotes}

    def _detail(self, sec: sec_mod.Section, shared: dict[str, Any]) -> list[tuple[sec_mod.Section, dict[str, Any]]]:
        try:
            result = self._ask("detail", sec, lambda p: self._task_detail(sec, self._copy(sec), p), shared)
        except CallError as error:
            return [(sec, {"failed": f"{error.code}: {error}"})]
        if result.get("cutShort"):
            self.log(f"  {sec.id}: reply cut short, splitting the section")
            out = []
            for half in self._split_section(sec):
                out += self._detail(half, shared)
            return out
        return [(sec, result)]

    def _review(self, sec: sec_mod.Section, shared: dict[str, Any], problems: list[dict[str, Any]]) -> dict[str, Any]:
        pages = self.page_sections()
        mine = {iid for kind in mdl.KINDS for iid, item in mdl.active(self.store, kind).items()
                if sec.id in (item.get("sections") or []) or mdl.home_section(item, self.store["evidence"], pages) == sec.id}
        own_items = mdl.map_lines(self.store, mine)
        # A problem with no section of its own (no entry visit, a partial document) goes to the first review.
        own_problems = [f"{p['id']} [{p['level']}] {p['message']}" for p in problems
                        if p["level"] in (BLOCKING, REVIEW)
                        and (p["section"] == sec.id or (p["section"] is None and sec.id == self.global_section))]
        unaccounted = [line for line in self.own_conditions(sec)
                       if line.split(":")[0] in set(self.coverage_missing)]
        try:
            return self._ask("review", sec, lambda p: self._task_review(
                sec, own_items, own_problems + [f"(reply) {x}" for x in p or []], unaccounted), shared)
        except CallError as error:
            return {"failed": f"{error.code}: {error}"}

    # ------------------------------------------------------------------------------------------------
    def check(self) -> dict[str, Any]:
        result = Checker(self.store, self.inventory, self.tables, self.document, self.page_sections(),
                         rule_book=not self.legacy).run()
        self.coverage_missing = result["conditionCoverage"]["notAccounted"]
        return result

    def _parallel(self, fn: Callable[[sec_mod.Section], Any], sections: list[sec_mod.Section], first_alone: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        rest = list(sections)
        if first_alone and rest:  # writes the shared block to the cache before the parallel calls
            first = rest.pop(0)
            out[first.id] = fn(first)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, self.s.parallel)) as pool:
            futures = {pool.submit(fn, sec): sec for sec in rest}
            for future in concurrent.futures.as_completed(futures):
                out[futures[future].id] = future.result()
        return out

    def _prewarm(self) -> bool:
        if self.no_calls:
            return False
        path = self.out / "calls" / "prewarm.all.0.json"
        if path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("prefixSha") == self.prefix_sha:
            return True
        if all((self.out / "calls" / f"detail.{s.id}.0.json").is_file() for s in self.sections):
            return False
        self._throttle()
        reply = self.client.prewarm(self.prefix, (1,))
        if reply is None:
            return False
        reply = dict(reply)
        path.write_text(json.dumps({"meta": {"prefixSha": self.prefix_sha}, "reply": reply}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        self._record("prewarm.all.0", "prewarm", "all", 0, reply, reused=False)
        return True

    def execute(self) -> dict[str, Any]:
        started = time.strftime("%Y-%m-%dT%H:%M:%S")
        text_tokens = self.check_size()
        self.ensure_sections()
        self.read_inputs()
        plan = self.plan()
        (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        self.log(f"{len(self.sections)} sections; estimate {plan['totals']['calls']} calls, "
                 f"{(plan['cost'] or {}).get('total', 'unknown')} USD (excluding reasoning tokens)")
        prewarmed = self._prewarm()
        tables = tables_text(self.tables)

        # 1. Frame: every visit, event and branch (and, in the rule book, input), numbered once for the whole run.
        try:
            frame = self._ask("frame", self.whole(), lambda p: self._task_frame(tables)
                              + ("\nYOUR PREVIOUS REPLY HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n"
                                 + "\n".join(f"- {x}" for x in p) if p else ""), None)
        except CallError as error:
            frame = {"failed": f"{error.code}: {error}"}
        if frame.get("parsed") is not None:
            self.stage_reports["frame"] = {**mdl.merge_reply(self.store, frame["parsed"], frame["evidence"], "frame",
                                                             "frame", frame=True), "quotes": frame["quotes"]}
        else:
            self.stage_reports["frame"] = {"failed": frame.get("failed") or ("cut short" if frame.get("cutShort") else "no reply")}
            if not any(f["key"].startswith("frame.") for f in self.failures):
                self.failures.append({"key": "frame.all", "code": "frame", "error": self.stage_reports["frame"]["failed"]})

        # 2. Detail per section, merged in section order (ids are the same on every rebuild).
        shared = self._shared("after the frame", tables)
        details = self._parallel(lambda sec: self._detail(sec, shared), self.sections, first_alone=True)
        final_sections: list[sec_mod.Section] = []
        detail_report: dict[str, Any] = {}
        for sec in self.sections:
            for part, result in details[sec.id]:
                final_sections.append(part)
                if result.get("parsed") is not None:
                    detail_report[part.id] = {**mdl.merge_reply(self.store, result["parsed"], result["evidence"],
                                                                part.id, "detail"), "quotes": result["quotes"]}
                else:
                    detail_report[part.id] = {"failed": result.get("failed")}
                    if not any(f["key"].startswith(f"detail.{part.id}.") for f in self.failures):
                        self.failures.append({"key": f"detail.{part.id}", "code": "detail", "error": result.get("failed")})
        self.stage_reports["detail"] = detail_report

        # 3. Checks, then the review per section answers them.
        first = self.check()
        shared_review = self._shared("after every section's details", tables)
        reviews = self._parallel(lambda sec: self._review(sec, shared_review, first["problems"]), final_sections,
                                 first_alone=True)
        review_report: dict[str, Any] = {}
        for sec in final_sections:
            result = reviews[sec.id]
            if result.get("parsed") is not None:
                review_report[sec.id] = {**mdl.merge_reply(self.store, result["parsed"], result["evidence"], sec.id,
                                                           "review"), "quotes": result["quotes"]}
            else:
                review_report[sec.id] = {"failed": result.get("failed")}
                if not any(f["key"].startswith(f"review.{sec.id}.") for f in self.failures):
                    self.failures.append({"key": f"review.{sec.id}", "code": "review", "error": result.get("failed")})
        self.stage_reports["review"] = review_report

        # 4. Final checks and paths.
        final = self.check()
        finished = time.strftime("%Y-%m-%dT%H:%M:%S")
        return self._write(final_sections, final, first, plan, {
            "started": started, "finished": finished, "protocolTokens": text_tokens, "prewarm": prewarmed,
            "clientNotes": list(getattr(self.client, "notes", [])), "callsComplete": not self.failures,
            "failedCalls": self.failures})

    # ------------------------------------------------------------------------------------------------
    def _write(self, final_sections, final, first, plan, run_info) -> dict[str, Any]:
        from .report import inventory_markdown

        summary = us.summarize(self.usage_records, self.s.hit_rate_floor)
        all_saved = []
        for path in sorted((self.out / "calls").glob("*.json")):
            saved = json.loads(path.read_text(encoding="utf-8"))
            reply = saved.get("reply") or {}
            counts = us.normalize(reply.get("usage"))
            all_saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts, "reused": False,
                              "status": reply.get("status"),
                              "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply))})
        usage = {"estimated": plan, "actual": us.summarize(all_saved, self.s.hit_rate_floor),
                 "actualNote": "every call saved in this output folder, across all invocations (each billed once)",
                 "thisInvocation": summary, "calls": self.usage_records}
        problems = final["problems"]
        blocking = [p for p in problems if p["level"] == BLOCKING]
        open_items = [p for p in problems if p["level"] in (BLOCKING, REVIEW)]
        quote_states: dict[str, int] = {}
        for ev in self.store["evidence"].values():
            state = (ev.get("check") or {}).get("state", "unchecked")
            quote_states[state] = quote_states.get(state, 0) + 1
        complete = run_info["callsComplete"] and not blocking
        counts = {"visits": len(mdl.active(self.store, "visits")), "events": len(mdl.active(self.store, "events")),
                  "branches": len(mdl.active(self.store, "branches")), "links": len(mdl.active(self.store, "links")),
                  "paths": len(final["paths"]["paths"]), "overlays": len(final["paths"]["overlays"]),
                  "unplaced": len(self.store["unplaced"]), "blocking": len(blocking),
                  "review": sum(p["level"] == REVIEW for p in problems),
                  "blockingBeforeReview": sum(p["level"] == BLOCKING for p in first["problems"])}
        if not self.legacy:
            counts.update({"inputs": len(mdl.active(self.store, "inputs")), "rules": len(mdl.active(self.store, "rules")),
                           "questions": len(final["questions"]), "excluded": len(self.store["excluded"]),
                           "conventions": len(self.store["conventions"])})
        inventory = {
            "visitInventoryVersion": "1.0" if self.legacy else "2.0",
            "source": {"sha256": self.pages_doc.get("sourceSha256"), "pages": len(self.records)},
            "document": self.document,
            "run": {"model": self.s.model, "reasoningEffort": self.s.reasoning_effort, "cacheTtl": self.s.cache_ttl,
                    "cacheMode": self.s.cache_mode, "instructions": self.instructions_id, "prefixSha256": self.prefix_sha,
                    **run_info, "complete": complete},
            "conditionList": {"path": str(self.conditions_path), "conditions": len(self.condition_lines()),
                              "instructions": (self.inventory.get("run") or {}).get("instructions")}
            if self.legacy else None,
            "sections": [s.as_dict() for s in final_sections], "sectionSource": self.section_report.get("source"),
            "visits": self.store["visits"], "events": self.store["events"], "branches": self.store["branches"],
            "links": self.store["links"], "unplaced": self.store["unplaced"], "accounts": self.store["accounts"],
            "paths": final["paths"]["paths"], "overlays": final["paths"]["overlays"],
            "pathsTruncated": final["paths"]["truncated"],
            "tableCheck": final["tableCheck"], "conditionCoverage": final["conditionCoverage"],
            "labels": final["labels"], "conflicts": self.store["conflicts"], "removed": self.store["removed"],
            "answers": self.store["answers"], "renamed": self.store["renamed"],
            "problems": problems, "evidence": self.store["evidence"],
            "counts": counts,
        }
        if not self.legacy:  # the rule book's own parts
            inventory.update({"inputs": self.store["inputs"], "rules": self.store["rules"],
                              "conventions": self.store["conventions"], "questions": final["questions"],
                              "excluded": self.store["excluded"]})
        files = {
            "visits.json": inventory,
            "reports/problems.json": problems,
            "reports/open-items.json": open_items,
            **({} if self.legacy else {"reports/questions.json": final["questions"]}),
            "reports/tables.json": self.tables,
            "reports/coverage.json": {"conditions": final["conditionCoverage"], "tables": final["tableCheck"],
                                      "document": self.document,
                                      "stages": self.stage_reports},
            "reports/labels.json": final["labels"],
            "reports/quotes.json": {"states": quote_states,
                                    "failures": {k: v for k, v in self.store["evidence"].items()
                                                 if (v.get("check") or {}).get("state") not in
                                                 {"exact", "part_corrected", "page_corrected", "split"}}},
            "reports/usage.json": usage,
        }
        for name, data in files.items():
            (self.out / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "visits.md").write_text(inventory_markdown(inventory), encoding="utf-8")
        return {"complete": complete, "callsComplete": run_info["callsComplete"], "failedCalls": self.failures,
                "counts": inventory["counts"], "quoteStates": quote_states, "usage": summary,
                "usageAllInvocations": usage["actual"], "estimate": plan["cost"], "document": self.document,
                "out": str(self.out)}
