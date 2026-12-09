"""Section-wise condition inventory over a step-1 folder (pages.json, protocol.md, source.pdf).

Order: sections (program) -> prewarm -> extract per section (parallel) -> quotation check and one repair ->
review per section -> consolidate -> reports. Every call is saved under calls/ with the prefix hash,
instruction version, model, reasoning effort and task hash; a later run reuses a saved complete reply with
the same key instead of calling again, so successful sections are never reprocessed.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

from ...kit.llm import parse_json_tolerant
from ..checks import normalize as norm_text
from . import requests as rq
from . import sections as sec_mod
from . import usage as us
from . import verify
from .client import CallError, Reply

FIELDS = ("trigger", "population", "period", "criteria", "timing")
#: The usual values. They are never a closed list (owner's rule, 2026-12-01): a value the model writes outside them
#: is kept exactly as written and listed in reports/open-values.json for the reviewer, never renamed or dropped.
STATES = {"stated", "na", "not_specified", "unresolved"}
MODALITIES = {"must", "should", "may", "must_not", "may_not", "unstated"}
ROLES = {"required", "additional"}
STATUSES = {"identified", "ambiguous", "unresolved"}
RELATIONS = {"requires", "defined_by", "threshold_for", "resumes_after", "follows", "exception_to", "modifies",
             "reporting_for", "alternative_to", "conflicts_with", "other", "related"}
#: Condition keys the program reads; anything else the model writes on a condition is kept under "more".
CONDITION_KEYS = {"id", "title", *FIELDS, "actions", "alternatives", "exceptions", "related", "ev", "status",
                  "unresolved", "more"}
VERIFIED = {"exact", "part_corrected", "page_corrected", "split"}


class StopRun(RuntimeError):
    pass


@dataclass
class Settings:
    model: str = "gpt-6-sol"
    reasoning_effort: str | None = "medium"
    cache_ttl: str = "12h"
    parallel: int = 4
    per_minute: int = 10
    full_text_max_tokens: int = 255_000
    allow_long_context: bool = False
    model_max_input: int = 922_000
    target_copy: bool = True
    max_section_tokens: int = 8_000
    min_section_tokens: int = 800
    hit_rate_floor: float = 0.8
    #: Instructions version (requests.VERSIONS) and switches (requests.OPTIONS) for the run.
    instructions: str = rq.INSTRUCTIONS_VERSION
    options: tuple[str, ...] = ()
    #: "explicit": a cache breakpoint after each shared block, so the varying task is billed as ordinary input;
    #: "implicit": the provider chooses (it then writes each whole request, task included, to the cache).
    cache_mode: str = "explicit"
    #: Output per call and conditions per section, measured on the first NCT01852942 run (2026-11-27):
    #: extraction 8.5k tokens per section on average (up to 24k), review 2.3k, repair 0.4k, 22 conditions per section.
    est_output: dict[str, int] = field(default_factory=lambda: {
        "extract": 8500, "review": 2500, "repair": 1500, "consolidate": 8000, "outline": 1500})
    est_conditions_per_section: int = 22


def token_counter() -> tuple[Callable[[str], int], str]:
    try:
        import tiktoken

        enc = tiktoken.get_encoding("o200k_base")
        return (lambda text: len(enc.encode(text, disallowed_special=()))), "o200k_base (local estimate)"
    except ImportError:  # pragma: no cover - tiktoken is in requirements
        return (lambda text: math.ceil(len(text) / 4)), "characters / 4 (rough)"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Run:
    def __init__(self, step1: Path, out: Path, client: Any, settings: Settings, log: Callable[[str], None] = print):
        self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
        self.pages_doc = json.loads((self.step1 / "pages.json").read_text(encoding="utf-8"))
        self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
        reply_path = self.step1 / "llamaparse.json"
        self.reply = json.loads(reply_path.read_text(encoding="utf-8")).get("reply") if reply_path.is_file() else None
        self.pdf_bytes = (self.step1 / "source.pdf").read_bytes()
        self.records = {r["page"]: r for r in self.pages_doc["pages"]}
        self.index = verify.PageIndex(self.pages_doc)
        self.prefix = rq.prefix(self.markdown, settings.instructions, tuple(settings.options))
        self.prefix_sha = rq.prefix_sha(self.prefix)
        self.instructions_id = rq.instructions_id(settings.instructions, tuple(settings.options))
        self.count, self.counter_name = token_counter()
        self.usage_records: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._next_start = 0.0
        self.sections: list[sec_mod.Section] = []
        self.section_report: dict[str, Any] = {}
        self.results: dict[str, dict[str, Any]] = {}
        self.halted: CallError | None = None
        self.failures: list[dict[str, Any]] = []
        self.no_calls = False  # build everything from saved replies only (reports after a code change; free)
        (self.out / "calls").mkdir(parents=True, exist_ok=True)
        (self.out / "reports").mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------------------------------------
    # Calls

    def _throttle(self) -> None:
        interval = 60.0 / max(self.s.per_minute, 1)
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_start)
            self._next_start = start + interval
        if start > now:
            time.sleep(start - now)

    def _meta(self, task: str, shared: dict[str, Any] | None = None) -> dict[str, Any]:
        """What a saved reply must match to be reused (the cache mode is left out: it changes billing, not
        the answer). ci-1 calls keep exactly the keys they were saved with."""
        meta = {"prefixSha": self.prefix_sha, "instructions": self.instructions_id, "model": self.s.model,
                "effort": self.s.reasoning_effort, "taskSha": _sha(task)}
        if shared is not None:
            meta["sharedSha"] = _sha(shared["content"])
        return meta

    def _record(self, key: str, stage: str, section: str, attempt: int, reply: dict[str, Any], reused: bool) -> None:
        counts = us.normalize(reply.get("usage"))
        record = {"key": key, "stage": stage, "section": section, "attempt": attempt, "model": self.s.model,
                  "effort": self.s.reasoning_effort, "ttl": self.s.cache_ttl, "prefixSha": self.prefix_sha,
                  "usage": counts, "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply)),
                  "latency": reply.get("latency"), "status": reply.get("status"), "reused": reused}
        with self._lock:
            self.usage_records.append(record)

    def call(self, stage: str, section: str, attempt: int, task: str,
             shared: dict[str, Any] | None = None) -> tuple[Any, dict[str, Any]]:
        """One request: the run's prefix, an optional second shared block (identical for every call of a
        stage, cached after the first), then the task. Breakpoints follow the protocol and the shared block."""
        key = f"{stage}.{section}.{attempt}"
        path = self.out / "calls" / f"{key}.json"
        meta = self._meta(task, shared)
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("meta") == meta and (saved.get("reply") or {}).get("status") == "complete":
                self._record(key, stage, section, attempt, saved["reply"], reused=True)
                return self._parse(saved["reply"]), saved["reply"]
        if self.halted is not None:
            raise CallError(self.halted.code, f"not called after an earlier failure: {self.halted}")
        if self.no_calls:
            self.failures.append({"key": key, "code": "no_calls", "error": "no saved reply; --no-calls was given"})
            raise CallError("no_calls", "no saved reply for this call and --no-calls was given")
        messages = rq.with_task(self.prefix + ([shared] if shared else []), task)
        if rq.prefix_sha(messages) != self.prefix_sha:  # pragma: no cover - guards future edits
            raise StopRun("A request's shared prefix differs from the run's prefix; it would miss the cache.")
        breakpoints = (1, 2) if shared else (1,)
        self._throttle()
        self.log(f"  calling the model: {key}")
        try:
            reply = dict(self.client.call(messages, breakpoints))
        except CallError as error:
            if error.code in ("no_credits", "auth", "no_api_key", "unavailable"):
                self.halted = error
            self.failures.append({"key": key, "code": error.code, "error": str(error)[:500]})
            raise
        path.write_text(json.dumps({"meta": meta, "task": task, "reply": reply}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        self._record(key, stage, section, attempt, reply, reused=False)
        return self._parse(reply), reply

    @staticmethod
    def _parse(reply: dict[str, Any]) -> Any:
        if reply.get("status") != "complete" or not (reply.get("text") or "").strip():
            return None
        try:
            return parse_json_tolerant(reply["text"])
        except Exception:  # noqa: BLE001 - any unreadable reply is handled as "no usable reply"
            return None

    # ----------------------------------------------------------------------------------------
    # Plan (no calls)

    def build_sections(self, allow_ai_outline: bool = True) -> None:
        from ...kit.pdf_input import open_pdf

        def outline(candidates: list[dict[str, Any]]) -> list[int]:
            parsed, _ = self.call("outline", "all", 0, rq.task_outline(candidates))
            return [int(x) for x in (parsed or {}).get("headings") or [] if isinstance(x, (int, str)) and str(x).isdigit()]

        with open_pdf(self.pdf_bytes) as doc:
            self.sections, self.section_report = sec_mod.build(
                self.pages_doc, doc, self.reply, count=self.count, max_tokens=self.s.max_section_tokens,
                min_tokens=self.s.min_section_tokens, outline=outline if allow_ai_outline else None)
        problems = sec_mod.check_ownership(self.sections, self.pages_doc)
        if problems:
            raise StopRun("Not every page is owned by exactly one section: " + "; ".join(problems[:5]))

    def check_size(self) -> int:
        text_tokens = self.count(self.markdown)
        limit = self.s.full_text_max_tokens
        if text_tokens > limit and not self.s.allow_long_context:
            raise StopRun(f"The protocol text is {text_tokens:,} tokens, above full_text_max_tokens ({limit:,}). "
                          "Raise the limit, or allow long-context pricing with --allow-long-context.")
        if text_tokens > self.s.model_max_input - 30_000:
            raise StopRun(f"The protocol text is {text_tokens:,} tokens; with instructions and the task it would "
                          f"exceed the model's input limit ({self.s.model_max_input:,}).")
        return text_tokens

    def plan(self) -> dict[str, Any]:
        """Every planned call with locally counted input tokens and the assumed output; cost from the price table."""
        prefix_tokens = self.count(self.prefix[0]["content"]) + self.count(self.prefix[1]["content"])
        n = len(self.sections)
        # est_output was measured on indented ci-1 replies; ci-2 asks for compact JSON, which was 79% of those
        # tokens when the same replies were minified.
        factor = 1.0 if self.s.instructions == "ci-1" else 0.79

        def out(stage: str) -> int:
            return round(self.s.est_output[stage] * factor)
        calls: list[dict[str, Any]] = [{"stage": "prewarm", "section": "all", "input": prefix_tokens, "task": 0, "output": 0}]
        est_total_conditions = self.s.est_conditions_per_section * n
        shared_titles = self.s.instructions != "ci-1"
        titles_tokens = 15 * est_total_conditions  # the list of all conditions (shared block for reviews)
        for sec in self.sections:
            copy = sec_mod.target_text(sec, self.records) if self.s.target_copy else None
            extract_task = self.count(rq.task_extract(sec.as_dict(), copy))
            calls.append({"stage": "extract", "section": sec.id, "input": prefix_tokens + extract_task,
                          "task": extract_task, "output": out("extract")})
            review_task = (self.count(rq.task_review(sec.as_dict(), [], None if shared_titles else [], copy))
                           + 60 * self.s.est_conditions_per_section)
            if not shared_titles:
                review_task += titles_tokens
            calls.append({"stage": "review", "section": sec.id, "task": review_task,
                          "shared": titles_tokens if shared_titles else 0,
                          "input": prefix_tokens + review_task + (titles_tokens if shared_titles else 0),
                          "output": out("review")})
        for i in range(math.ceil(0.25 * n)):
            calls.append({"stage": "repair", "section": f"~{i + 1}", "input": prefix_tokens + 1500, "task": 1500,
                          "output": out("repair")})
        consolidate_task = 60 * est_total_conditions + 500
        calls.append({"stage": "consolidate", "section": "all", "input": prefix_tokens + consolidate_task,
                      "task": consolidate_task, "output": out("consolidate")})
        table = us.prices()["models"].get(self.s.model)
        reviews = [c for c in calls if c["stage"] == "review"]
        shared_total = sum(c.get("shared", 0) for c in reviews)
        task_tokens = sum(c["task"] for c in calls[1:])
        explicit = self.s.cache_mode == "explicit"
        # Explicit: the prefix and the shared titles block are written once and read afterwards; each task is
        # ordinary input. Implicit (seen on 2026-11-27): the provider also writes each task to the cache.
        total = {"calls": len(calls) - 1, "inputTokens": sum(c["input"] for c in calls[1:]),
                 "cacheWriteTokens": prefix_tokens + (reviews[0].get("shared", 0) if reviews else 0)
                 + (0 if explicit else task_tokens),
                 "cachedTokens": prefix_tokens * (len(calls) - 1) + max(0, shared_total - (reviews[0].get("shared", 0) if reviews else 0)),
                 "uncachedTokens": task_tokens if explicit else 0,
                 "outputTokens": sum(c["output"] for c in calls)}
        cost = None
        if table:
            long_tier = max(c["input"] for c in calls) > table["long_context_above"]
            price_tier, rates = us.plan_rates(self.s.model, long=long_tier)
            rates = rates or table["long" if long_tier else "standard"]
            write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
            cost = {
                "cacheWrite": round(total["cacheWriteTokens"] * write / 1e6, 4),
                "cached": round(total["cachedTokens"] * rates["cached_input"] / 1e6, 4),
                "uncached": round(total["uncachedTokens"] * rates["input"] / 1e6, 4),
                "output": round(total["outputTokens"] * rates["output"] / 1e6, 4),
                "longContext": long_tier,
            }
            cost["total"] = round(sum(v for k, v in cost.items() if k != "longContext"), 4)
            cost["withoutCaching"] = round(total["inputTokens"] * rates["input"] / 1e6 + cost["output"], 4)
            cost["outputIfReasoningDoublesIt"] = round(cost["total"] + cost["output"], 4)
            cost["tier"] = price_tier
        return {"tokenCounter": self.counter_name, "prefixTokens": prefix_tokens, "sections": n, "totals": total,
                "cost": cost, "calls": calls, "assumptions": {
                    "outputPerCall": self.s.est_output, "conditionsPerSection": self.s.est_conditions_per_section,
                    "repairs": "one for every fourth section",
                    "cache": (f"{self.s.cache_mode} mode, {self.s.cache_ttl} writes: prefix written once"
                              + (", the review titles block once, tasks billed as ordinary input" if explicit
                                 else ", and every task written to the cache")),
                    "instructions": self.instructions_id,
                    "reasoning": "not included in output; billed as output tokens"}}

    # ----------------------------------------------------------------------------------------
    # Extraction

    def _section_dict(self, sec: sec_mod.Section) -> dict[str, Any]:
        return sec.as_dict()

    def _copy(self, sec: sec_mod.Section) -> str | None:
        return sec_mod.target_text(sec, self.records) if self.s.target_copy else None

    def extract(self, sec: sec_mod.Section, attempt: int = 0, problems: list[str] | None = None) -> dict[str, Any]:
        task = rq.task_extract(self._section_dict(sec), self._copy(sec))
        if problems:
            task += "\nYOUR PREVIOUS REPLY FOR THIS TASK HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n" + \
                    "\n".join(f"- {p}" for p in problems)
        parsed, reply = self.call("extract", sec.id, attempt, task)
        if reply.get("status") == "cut_short":
            return {"cutShort": True}
        if not isinstance(parsed, dict):
            if attempt == 0:
                return self.extract(sec, 1, ["The reply was not one complete, valid JSON object."])
            return {"failed": f"no usable reply (status {reply.get('status')})", "conditions": {}, "evidence": {}}
        shape = shape_problems(parsed)
        if shape and attempt == 0:
            return self.extract(sec, 1, shape)
        conditions, evidence = clean_reply(parsed, sec.id, "extract")
        quote_report = self.verify_and_repair(sec, conditions, evidence, "repair")
        return {"conditions": conditions, "evidence": evidence, "none": parsed.get("none"), "quotes": quote_report,
                "shapeProblems": shape}

    def verify_and_repair(self, sec: sec_mod.Section, conditions: dict[str, Any], evidence: dict[str, Any],
                          stage: str) -> dict[str, Any]:
        failed = self._verify(conditions, evidence)
        repaired = 0
        if failed:
            parsed, _ = self.call(stage, sec.id, 0, rq.task_repair(self._section_dict(sec), failed))
            fixes = (parsed or {}).get("evidence") if isinstance(parsed, dict) else None
            for key, fix in (fixes or {}).items():
                if key not in evidence or not isinstance(fix, dict):
                    continue
                if fix.get("drop"):
                    evidence[key]["check"] = {"state": "dropped_by_model", "page": evidence[key].get("page")}
                    continue
                evidence[key].update({k: fix[k] for k in ("page", "part", "quote") if k in fix})
                evidence[key]["repaired"] = True
                repaired += 1
            still = self._verify(conditions, {k: evidence[k] for k in failed if k in evidence})
            failed = still
        states: dict[str, int] = {}
        for ev in evidence.values():
            state = (ev.get("check") or {}).get("state", "unchecked")
            states[state] = states.get(state, 0) + 1
        for condition in conditions.values():
            primary = evidence.get((condition.get("ev") or {}).get("primary") or "")
            condition["sourceVerified"] = bool(primary and (primary.get("check") or {}).get("state") in VERIFIED)
        return {"states": states, "repaired": repaired, "unverified": sorted(failed)}

    def _verify(self, conditions: dict[str, Any], evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
        failed: dict[str, dict[str, Any]] = {}
        for key in list(evidence):
            ev = evidence[key]
            if (ev.get("check") or {}).get("state") == "dropped_by_model":
                continue
            result = verify.check(ev, self.index)
            if result["state"] == "split":
                first, second = result["split"]
                ev.update(first)
                ev["check"] = {"state": "split", "page": first["page"], "note": result.get("note")}
                new_key = f"{key}_p{second['page']}"
                evidence[new_key] = {**second, "check": {"state": "split", "page": second["page"], "splitFrom": key}}
                _add_split_reference(conditions, key, new_key)
                continue
            if result["state"] in ("part_corrected", "page_corrected"):
                ev["check"] = {"state": result["state"], "from": {"page": ev.get("page"), "part": ev.get("part")},
                               "note": result.get("note")}
                ev["page"], ev["part"] = result["page"], result["part"]
                continue
            ev["check"] = {"state": result["state"], **({"note": result["note"]} if result.get("note") else {})}
            if result["state"] != "exact":
                failed[key] = {**ev, "problem": result.get("note") or result["state"]}
        return failed

    def _split_section(self, sec: sec_mod.Section) -> list[sec_mod.Section]:
        """Two halves of a section whose reply was cut short (by spans; a single span is split at a line)."""
        spans = list(sec.spans)
        if len(spans) == 1:
            s = spans[0]
            text = sec_mod.page_text(self.records[s["page"]])[s["start"]:s["end"]]
            middle = text.find("\n", len(text) // 2)
            if middle <= 0:
                raise StopRun(f"Section {sec.id} is a single line too large for one reply.")
            spans = [{"page": s["page"], "start": s["start"], "end": s["start"] + middle + 1},
                     {"page": s["page"], "start": s["start"] + middle + 1, "end": s["end"]}]
            halves = [[spans[0]], [spans[1]]]
        else:
            sizes = [self.count(sec_mod.page_text(self.records[s["page"]])[s["start"]:s["end"]]) for s in spans]
            running, cut = 0, 1
            for i, size in enumerate(sizes):
                running += size
                if running >= sum(sizes) / 2:
                    cut = max(1, min(i + 1, len(spans) - 1))
                    break
            halves = [spans[:cut], spans[cut:]]
        pages0 = {s["page"] for s in halves[0]}
        pages1 = {s["page"] for s in halves[1]}
        extras_by_half: list[list[dict[str, Any]]] = [[], []]
        for extra in sec.extras:
            page = extra["page"]
            if page in pages1:          # its page is in the second half (or shared by both: tables follow text)
                half = 1
            elif page in pages0:
                half = 0
            else:                       # a page without text: the half holding the nearest earlier page
                half = 1 if page > max(pages0) else 0
            extras_by_half[half].append(extra)
        out = []
        for n, part in enumerate(halves):
            child = sec_mod.Section(f"{sec.id}{'ab'[n]}", f"{sec.title} ({'first' if n == 0 else 'second'} half)",
                                    sec.headings, part, extras_by_half[n], source="split_after_cut_short")
            child.tokens = self.count(sec_mod.target_text(child, self.records))
            out.append(child)
        return out

    def run_section(self, sec: sec_mod.Section) -> list[tuple[sec_mod.Section, dict[str, Any]]]:
        try:
            result = self.extract(sec)
        except CallError as error:
            return [(sec, {"failed": f"{error.code}: {error}", "conditions": {}, "evidence": {}})]
        if result.get("cutShort"):
            self.log(f"  {sec.id}: reply cut short, splitting the section")
            out = []
            for half in self._split_section(sec):
                out += self.run_section(half)
            return out
        return [(sec, result)]

    # ----------------------------------------------------------------------------------------
    # Whole run

    def execute(self) -> dict[str, Any]:
        started = time.strftime("%Y-%m-%dT%H:%M:%S")
        text_tokens = self.check_size()
        self.build_sections()
        plan = self.plan()
        (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        self.log(f"{len(self.sections)} sections; estimate {plan['totals']['calls']} calls, "
                 f"{plan['cost']['total'] if plan['cost'] else 'unknown'} USD (excluding reasoning tokens)")

        # Prewarm unless every extraction is already saved.
        prewarmed = False
        if not self.no_calls and not all((self.out / "calls" / f"extract.{s.id}.0.json").is_file() for s in self.sections):
            path = self.out / "calls" / "prewarm.all.0.json"
            if path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("prefixSha") == self.prefix_sha:
                prewarmed = True
            else:
                self._throttle()
                reply = self.client.prewarm(self.prefix, (1,))
                if reply is not None:
                    reply = dict(reply)
                    path.write_text(json.dumps({"meta": {"prefixSha": self.prefix_sha}, "reply": reply}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
                    self._record("prewarm.all.0", "prewarm", "all", 0, reply, reused=False)
                    prewarmed = True

        done: dict[str, list[tuple[sec_mod.Section, dict[str, Any]]]] = {}
        queue = list(self.sections)
        if not prewarmed and queue:
            first = queue.pop(0)
            done[first.id] = self.run_section(first)  # writes the cache before the parallel calls
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, self.s.parallel)) as pool:
            futures = {pool.submit(self.run_section, sec): sec for sec in queue}
            for future in concurrent.futures.as_completed(futures):
                done[futures[future].id] = future.result()
        final_sections: list[sec_mod.Section] = []
        for sec in self.sections:
            for part, result in done[sec.id]:
                final_sections.append(part)
                self.results[part.id] = result

        conditions, evidence = self._assign_ids(final_sections)
        links: list[dict[str, Any]] = []

        # Review per section.
        review_report: dict[str, Any] = {}
        # ci-2 and later: the titles of all conditions are one shared block, identical for every review call,
        # cached after the first; ci-1 put each section's "other titles" in its task (kept so a ci-1 run can be
        # finished from its saved replies).
        shared = None
        if self.s.instructions != "ci-1":
            shared = rq.titles_message([f"{cid} ({c['section']}): {c['title']}" for cid, c in conditions.items()])

        def review(sec: sec_mod.Section) -> tuple[str, Any]:
            own = [rq.compact(cid, c, evidence) for cid, c in conditions.items() if c["section"] == sec.id]
            others = None if shared else [f"{cid} ({c['section']}): {c['title']}" for cid, c in conditions.items()
                                          if c["section"] != sec.id]
            try:
                parsed, reply = self.call("review", sec.id, 0,
                                          rq.task_review(self._section_dict(sec), own, others, self._copy(sec)), shared)
            except CallError as error:
                return sec.id, (None, {"status": "failed", "error": f"{error.code}: {error}"})
            return sec.id, (parsed, reply)

        reviews: dict[str, Any] = {}
        rest = list(final_sections)
        if shared and rest:
            first_id, first_result = review(rest.pop(0))  # writes the shared block before the parallel calls
            reviews[first_id] = first_result
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, self.s.parallel)) as pool:
            reviews.update(dict(pool.map(review, rest)))
        for sec in final_sections:
            parsed, reply = reviews[sec.id]
            review_report[sec.id] = self._apply_review(sec, parsed, reply, conditions, evidence, links)

        # Consolidation.
        links += program_links(conditions, evidence)
        consolidation = self._consolidate(conditions, evidence, links)

        finished = time.strftime("%Y-%m-%dT%H:%M:%S")
        incomplete = [f["key"] for f in self.failures]
        return self._write_reports(final_sections, conditions, evidence, links, consolidation, review_report, plan,
                                   {"started": started, "finished": finished, "protocolTokens": text_tokens,
                                    "prewarm": prewarmed, "clientNotes": list(getattr(self.client, "notes", [])),
                                    "complete": not incomplete, "failedCalls": self.failures})

    def _assign_ids(self, final_sections: list[sec_mod.Section]) -> tuple[dict[str, Any], dict[str, Any]]:
        conditions: dict[str, Any] = {}
        evidence: dict[str, Any] = {}
        for sec in final_sections:
            result = self.results[sec.id]
            mapping = {}
            for key, ev in (result.get("evidence") or {}).items():
                gid = f"E{len(evidence) + 1:04d}"
                mapping[key] = gid
                evidence[gid] = {**ev, "section": sec.id}
            for local, condition in (result.get("conditions") or {}).items():
                cid = f"C{len(conditions) + 1:03d}"
                conditions[cid] = _remap(condition, mapping) | {"localId": local, "section": sec.id,
                                                                 "provenance": "extract"}
        return conditions, evidence

    def _apply_review(self, sec: sec_mod.Section, parsed: Any, reply: dict[str, Any], conditions: dict[str, Any],
                      evidence: dict[str, Any], links: list[dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(parsed, dict):
            return {"failed": reply.get("error") or f"no usable reply (status {reply.get('status')})"}
        new_conditions, new_evidence = clean_reply(parsed, sec.id, "review")
        try:
            return self._apply_review_checked(sec, parsed, new_conditions, new_evidence, conditions, evidence, links)
        except CallError as error:  # the review's quotation repair could not be called
            return {"failed": f"{error.code}: {error}"}

    def _apply_review_checked(self, sec, parsed, new_conditions, new_evidence, conditions, evidence, links):
        adds = [a for a in parsed.get("add") or [] if isinstance(a, dict) and a.get("to") in conditions]
        holder = dict(new_conditions)
        for i, add in enumerate(adds):  # check the evidence of additions with the new conditions
            holder[f"__add{i}"] = {"ev": {"supporting": _evidence_ids(add)}}
        quote_report = self.verify_and_repair(sec, holder, new_evidence, "review_repair")
        mapping = {}
        for key, ev in new_evidence.items():
            gid = f"E{len(evidence) + 1:04d}"
            mapping[key] = gid
            evidence[gid] = {**ev, "section": sec.id, "provenance": "review"}
        added = []
        for local, condition in new_conditions.items():
            cid = f"C{len(conditions) + 1:03d}"
            conditions[cid] = _remap(condition, mapping) | {"localId": local, "section": sec.id, "provenance": "review"}
            added.append(cid)
        extended = []
        for add in adds:
            target = conditions[add["to"]]
            for key in ("actions", "alternatives", "exceptions"):
                raw = [x for x in add.get(key) or [] if isinstance(x, dict)]
                if key == "actions":  # cleaned exactly like extracted actions
                    raw = [a for a in (_clean_action(x) for x in raw) if a]
                elif key == "alternatives":
                    raw = [{**alt, "actions": [a for a in (_clean_action(x) for x in alt.get("actions") or []) if a]}
                           for alt in raw]
                items = [_remap(x, mapping) | {"provenance": "review"} for x in raw]
                if items:
                    target.setdefault(key, []).extend(items)
                    extended.append(add["to"])
        for rel in parsed.get("related") or []:
            if isinstance(rel, dict) and rel.get("a") in conditions and rel.get("b") in conditions:
                links.append({**_relation(rel), "a": rel["a"], "b": rel["b"],
                              "ev": [mapping.get(e, e) for e in rel.get("ev") or []], "source": "review"})
        return {"added": added, "extended": sorted(set(extended)), "quotes": quote_report}

    def _consolidate(self, conditions: dict[str, Any], evidence: dict[str, Any], links: list[dict[str, Any]]) -> dict[str, Any]:
        lines = [rq.compact(cid, c, evidence) for cid, c in conditions.items()]
        candidates = duplicate_candidates(conditions, evidence)
        report: dict[str, Any] = {"candidates": [list(c) for c in candidates], "duplicates": [], "conflicts": [], "failed": None}
        try:
            parsed, reply = self.call("consolidate", "all", 0, rq.task_consolidate(lines, [f"{a} ~ {b}: {why}" for a, b, why in candidates]))
        except CallError as error:
            report["failed"] = f"{error.code}: {error}"
            return report
        if not isinstance(parsed, dict):
            report["failed"] = f"no usable reply (status {reply.get('status')})"
            return report
        for dup in parsed.get("duplicates") or []:
            keep = dup.get("keep") if isinstance(dup, dict) else None
            if keep not in conditions or conditions[keep].get("mergedInto"):
                continue
            for other in dup.get("merge") or []:
                if other in conditions and other != keep and not conditions[other].get("mergedInto"):
                    conditions[other]["mergedInto"] = keep
                    conditions[keep].setdefault("mergedFrom", []).append({"id": other, "why": dup.get("why")})
                    report["duplicates"].append({"keep": keep, "merged": other, "why": dup.get("why")})
        for rel in parsed.get("related") or []:
            if isinstance(rel, dict) and rel.get("a") in conditions and rel.get("b") in conditions:
                links.append({**_relation(rel), "a": rel["a"], "b": rel["b"], "source": "consolidate"})
        for conflict in parsed.get("conflicts") or []:
            if isinstance(conflict, dict) and conflict.get("a") in conditions and conflict.get("b") in conditions:
                report["conflicts"].append({"a": conflict["a"], "b": conflict["b"], "why": conflict.get("why")})
        return report

    # ----------------------------------------------------------------------------------------
    # Reports

    def _write_reports(self, final_sections, conditions, evidence, links, consolidation, review_report, plan, run_info):
        summary = us.summarize(self.usage_records, self.s.hit_rate_floor)
        earlier = [r for r in self.usage_records if r["reused"]]
        all_saved = []
        for path in sorted((self.out / "calls").glob("*.json")):
            saved = json.loads(path.read_text(encoding="utf-8"))
            reply = saved.get("reply") or {}
            counts = us.normalize(reply.get("usage"))
            all_saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts,
                              "status": reply.get("status"), "reused": False,
                              "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply))})
        usage_report = {
            "estimated": plan,
            "actual": us.summarize(all_saved, self.s.hit_rate_floor),
            "actualNote": "every call saved in this output folder, across all invocations (each billed once)",
            "thisInvocation": summary,
            "reusedFromEarlierRuns": {"calls": len(earlier), "note": "saved replies reused; not billed in this run"},
            "calls": self.usage_records,
            "prices": {"read": us.prices().get("read"), "sources": us.prices().get("sources")},
        }
        quote_states: dict[str, int] = {}
        for ev in evidence.values():
            state = (ev.get("check") or {}).get("state", "unchecked")
            quote_states[state] = quote_states.get(state, 0) + 1
        unresolved = []
        for cid, c in conditions.items():
            for field_name in FIELDS:
                value = c.get(field_name) or {}
                if value.get("s") == "unresolved":
                    unresolved.append({"condition": cid, "field": field_name, "what": value.get("v")})
            for what in c.get("unresolved") or []:
                unresolved.append({"condition": cid, "field": None, "what": what})
            if not c.get("sourceVerified"):
                unresolved.append({"condition": cid, "field": "evidence", "what": "primary quotation not verified"})
        page_owner = {}
        for sec in final_sections:
            for s in sec.spans:
                page_owner.setdefault(s["page"], []).append(sec.id)
        coverage = {
            "pages": len(self.records),
            "pageSections": {str(p): sorted(set(v)) for p, v in sorted(page_owner.items())},
            "pagesWithoutSection": [p for p in self.records if p not in page_owner and sec_mod.page_text(self.records[p]).strip()],
            "sections": [{**sec.as_dict(), "spans": len(sec.spans),
                          "conditions": len((self.results.get(sec.id) or {}).get("conditions") or {}),
                          "none": (self.results.get(sec.id) or {}).get("none"),
                          "failed": (self.results.get(sec.id) or {}).get("failed"),
                          "review": review_report.get(sec.id)} for sec in final_sections],
            "sectionMap": self.section_report,
            "note": "Every page belongs to a section and every quotation was checked; that does not prove every "
                    "condition was found.",
        }
        inventory = {
            "inventoryVersion": "1.0",
            "source": {"sha256": self.pages_doc.get("sourceSha256"), "pages": len(self.records)},
            "run": {"model": self.s.model, "reasoningEffort": self.s.reasoning_effort, "cacheTtl": self.s.cache_ttl,
                    "instructions": self.instructions_id, "cacheMode": self.s.cache_mode,
                    "prefixSha256": self.prefix_sha, **run_info},
            "sections": [sec.as_dict() for sec in final_sections],
            "conditions": conditions, "evidence": evidence, "links": links,
            "duplicates": consolidation.get("duplicates"), "conflicts": consolidation.get("conflicts"),
            "unresolved": unresolved,
        }
        files = {
            "inventory.json": inventory,
            "reports/open-values.json": open_values(conditions, links),
            "reports/quotes.json": {"states": quote_states,
                                    "failures": {k: v for k, v in evidence.items() if (v.get("check") or {}).get("state") not in VERIFIED}},
            "reports/duplicates-conflicts.json": consolidation,
            "reports/unresolved.json": unresolved,
            "reports/coverage.json": coverage,
            "reports/usage.json": usage_report,
        }
        for name, data in files.items():
            (self.out / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "inventory.md").write_text(inventory_markdown(inventory), encoding="utf-8")
        active = [c for c in conditions.values() if not c.get("mergedInto")]
        return {"complete": run_info.get("complete", True), "failedCalls": run_info.get("failedCalls", []),
                "sections": len(final_sections), "conditions": len(active), "merged": len(conditions) - len(active),
                "reviewAdded": sum(len((r or {}).get("added") or []) for r in review_report.values()),
                "quoteStates": quote_states, "unresolved": len(unresolved), "usage": summary,
                "usageAllInvocations": usage_report["actual"], "estimate": plan["cost"],
                "out": str(self.out)}


# --------------------------------------------------------------------------------------------
# Reply handling (program)

def shape_problems(parsed: dict[str, Any]) -> list[str]:
    problems = []
    conditions = parsed.get("conditions")
    evidence = parsed.get("evidence") or {}
    if not isinstance(conditions, list):
        return ['"conditions" must be a list.']
    if not isinstance(evidence, dict):
        return ['"evidence" must be an object keyed by evidence id.']
    for i, c in enumerate(conditions):
        if not isinstance(c, dict):
            problems.append(f"conditions[{i}] is not an object.")
            continue
        primary = (c.get("ev") or {}).get("primary")
        if not primary or primary not in evidence:
            problems.append(f"condition {c.get('id', i)}: ev.primary must name an entry of \"evidence\".")
        for key in _evidence_ids(c):
            if key not in evidence:
                problems.append(f"condition {c.get('id', i)}: evidence id {key} is not in \"evidence\".")
    for key, ev in evidence.items():
        if not isinstance(ev, dict) or not isinstance(ev.get("page"), int) or not isinstance(ev.get("quote"), str):
            problems.append(f"evidence {key} needs an integer page and a quote.")
    return problems[:30]


def _evidence_ids(node: Any) -> list[str]:
    out: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "ev":
                if isinstance(value, list):
                    out += [v for v in value if isinstance(v, str)]
                elif isinstance(value, dict):
                    if isinstance(value.get("primary"), str):
                        out.append(value["primary"])
                    out += [v for v in value.get("supporting") or [] if isinstance(v, str)]
            else:
                out += _evidence_ids(value)
    elif isinstance(node, list):
        for value in node:
            out += _evidence_ids(value)
    return out


def _written(value: Any, missing: str) -> str:
    """The model's value as written; ``missing`` only when it wrote none. Never replaced by a listed value."""
    if value in (None, "") or isinstance(value, (dict, list)) and not value:
        return missing
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _clean_field(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"s": "unresolved", "v": str(value)} if value not in (None, "") else {"s": "not_specified"}
    state = _written(value.get("s"), "stated" if value.get("v") not in (None, "") else "not_specified")
    out: dict[str, Any] = {"s": state}
    for key, item in value.items():  # everything else the model wrote on the field is kept
        if key not in ("s", "ev") and item not in (None, ""):
            out[key] = item
    if value.get("ev"):
        out["ev"] = [e for e in value["ev"] if isinstance(e, str)]
    return out


def _clean_action(action: Any) -> dict[str, Any] | None:
    if not isinstance(action, dict) or not action.get("text"):
        return None
    out = dict(action)
    out["modality"] = _written(action.get("modality"), "unstated")
    out["role"] = _written(action.get("role"), "unstated")
    out["timing"] = _clean_field(action.get("timing"))  # always explicit, like the condition's own fields
    return out


def _relation(rel: dict[str, Any]) -> dict[str, Any]:
    """A relation as the model named it (before 2026-12-01 an unlisted name became "other")."""
    return {**rel, "rel": _written(rel.get("rel"), "not_named")}


def _more(raw: dict[str, Any]) -> dict[str, Any]:
    """What the model wrote on a condition beyond the keys the program reads, kept whole."""
    more = dict(raw["more"]) if isinstance(raw.get("more"), dict) else (
        {} if raw.get("more") in (None, "", []) else {"more": raw["more"]})
    for key, value in raw.items():
        if key not in CONDITION_KEYS and value not in (None, "", [], {}):
            more.setdefault(key, value)
    return more


def open_values(conditions: dict[str, Any], links: list[dict[str, Any]]) -> dict[str, Any]:
    """Every value outside the usual lists, and every kept extra field, with where it is: for the reviewer, and to
    see which new values keep appearing across protocols."""
    found: dict[str, dict[str, list[str]]] = {}

    def note(kind: str, value: Any, where: str) -> None:
        found.setdefault(kind, {}).setdefault(str(value), []).append(where)

    for cid, c in conditions.items():
        if c.get("status") not in STATUSES:
            note("status", c.get("status"), cid)
        for name in FIELDS:
            if (c.get(name) or {}).get("s") not in STATES:
                note("fieldState", (c.get(name) or {}).get("s"), f"{cid}.{name}")
        actions = list(c.get("actions") or []) + [a for alt in c.get("alternatives") or [] for a in alt.get("actions") or []]
        for i, a in enumerate(actions):
            if a.get("modality") not in MODALITIES:
                note("modality", a.get("modality"), f"{cid}.action{i + 1}")
            if a.get("role") not in ROLES:
                note("role", a.get("role"), f"{cid}.action{i + 1}")
        for r in c.get("related") or []:
            if r.get("rel") not in RELATIONS:
                note("relation", r.get("rel"), cid)
        for key in c.get("more") or {}:
            note("extraField", key, cid)
    for link in links:
        if link.get("rel") not in RELATIONS:
            note("relation", link.get("rel"), f"{link.get('a')}~{link.get('b')}")
    return {kind: {value: {"count": len(where), "where": where} for value, where in sorted(values.items())}
            for kind, values in sorted(found.items())}


def clean_reply(parsed: dict[str, Any], section: str, provenance: str) -> tuple[dict[str, Any], dict[str, Any]]:
    evidence: dict[str, Any] = {}
    for key, ev in (parsed.get("evidence") or {}).items():
        if isinstance(ev, dict):
            evidence[str(key)] = {k: ev[k] for k in ("page", "part", "quote", "interpreted") if k in ev}
    conditions: dict[str, Any] = {}
    for i, c in enumerate(parsed.get("conditions") or []):
        if not isinstance(c, dict):
            continue
        local = str(c.get("id") or f"c{i + 1}")
        while local in conditions:
            local += "_"
        item: dict[str, Any] = {"title": c.get("title") or "", "section": section, "provenance": provenance}
        for name in FIELDS:
            item[name] = _clean_field(c.get(name))
        item["actions"] = [a for a in (_clean_action(x) for x in c.get("actions") or []) if a]
        item["alternatives"] = [{**alt, "actions": [a for a in (_clean_action(x) for x in alt.get("actions") or []) if a]}
                                for alt in c.get("alternatives") or [] if isinstance(alt, dict)]
        item["exceptions"] = [x for x in c.get("exceptions") or [] if isinstance(x, dict)]
        item["related"] = [_relation(r) for r in c.get("related") or [] if isinstance(r, dict)]
        ev = c.get("ev") if isinstance(c.get("ev"), dict) else {}
        item["ev"] = {"primary": ev.get("primary"), "supporting": [e for e in ev.get("supporting") or [] if isinstance(e, str)]}
        # No status written means the model raised no doubt about the condition; a status it wrote is kept as written.
        item["status"] = _written(c.get("status"), "identified")
        item["unresolved"] = [str(x) for x in c.get("unresolved") or []]
        more = _more(c)
        if more:
            item["more"] = more
        conditions[local] = item
    return conditions, evidence


def _add_split_reference(conditions: dict[str, Any], old: str, new: str) -> None:
    for condition in conditions.values():
        ev = condition.get("ev") or {}
        if old in [ev.get("primary"), *(ev.get("supporting") or [])] and new not in (ev.get("supporting") or []):
            ev.setdefault("supporting", []).append(new)


def _remap(node: Any, mapping: dict[str, str]) -> Any:
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key == "ev":
                if isinstance(value, list):
                    out[key] = [mapping.get(v, v) for v in value]
                elif isinstance(value, dict):
                    out[key] = {"primary": mapping.get(value.get("primary"), value.get("primary")),
                                "supporting": [mapping.get(v, v) for v in value.get("supporting") or []]}
                else:
                    out[key] = value
            else:
                out[key] = _remap(value, mapping)
        return out
    if isinstance(node, list):
        return [_remap(v, mapping) for v in node]
    return node


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> float:
    if a.get("page") != b.get("page"):
        return 0.0
    x, y = set(norm_text(a.get("quote", "")).split()), set(norm_text(b.get("quote", "")).split())
    if not x or not y:
        return 0.0
    return len(x & y) / min(len(x), len(y))


def program_links(conditions: dict[str, Any], evidence: dict[str, Any]) -> list[dict[str, Any]]:
    """A condition whose supporting or related evidence is another condition's main passage is linked to it."""
    primaries = {cid: evidence.get((c.get("ev") or {}).get("primary") or "") for cid, c in conditions.items()}
    links = []
    for cid, c in conditions.items():
        related_ev = {e: r.get("rel") for r in c.get("related") or [] for e in r.get("ev") or []}
        for key in [*(c.get("ev") or {}).get("supporting", []), *related_ev]:
            ev = evidence.get(key)
            if not ev:
                continue
            for other, primary in primaries.items():
                if other != cid and primary and _overlap(ev, primary) >= 0.6:
                    links.append({"a": cid, "b": other, "rel": related_ev.get(key) or "related", "ev": [key],
                                  "source": "program"})
    unique = {(l["a"], l["b"], l["rel"]): l for l in links}
    return list(unique.values())


def duplicate_candidates(conditions: dict[str, Any], evidence: dict[str, Any]) -> list[tuple[str, str, str]]:
    ids = list(conditions)
    out = []
    for i, a in enumerate(ids):
        pa = evidence.get((conditions[a].get("ev") or {}).get("primary") or "") or {}
        ta = norm_text(conditions[a].get("title", ""))
        for b in ids[i + 1:]:
            pb = evidence.get((conditions[b].get("ev") or {}).get("primary") or "") or {}
            if pa and pb and _overlap(pa, pb) >= 0.6:
                out.append((a, b, f"same passage p{pa.get('page')}"))
            elif ta and ta == norm_text(conditions[b].get("title", "")):
                out.append((a, b, "same title"))
    return out


def inventory_markdown(inventory: dict[str, Any]) -> str:
    evidence = inventory["evidence"]
    lines = [f"# Protocol condition inventory", "",
             f"Model {inventory['run']['model']} (reasoning {inventory['run']['reasoningEffort']}), "
             f"instructions {inventory['run']['instructions']}, {inventory['source']['pages']} pages.", ""]
    by_section: dict[str, list[tuple[str, Any]]] = {}
    for cid, c in inventory["conditions"].items():
        by_section.setdefault(c["section"], []).append((cid, c))
    for sec in inventory["sections"]:
        items = by_section.get(sec["id"], [])
        lines += [f"## {sec['id']} — {sec['title']} (pages {sec['pages'][0]}–{sec['pages'][-1]})", ""]
        if not items:
            lines += ["No condition found.", ""]
            continue
        lines += ["| Id | Condition | When | Actions | Pages | Notes |", "|---|---|---|---|---|---|"]
        for cid, c in items:
            pages = sorted({evidence[e]["page"] for e in [c["ev"].get("primary"), *c["ev"].get("supporting", [])]
                            if e in evidence and isinstance(evidence[e].get("page"), int)})
            actions = "<br>".join(f"{a['modality']}: {a['text']}" for a in c.get("actions") or [])
            notes = []
            if c.get("mergedInto"):
                notes.append(f"merged into {c['mergedInto']}")
            if c.get("provenance") == "review":
                notes.append("found by review")
            if not c.get("sourceVerified"):
                notes.append("quotation not verified")
            if c.get("status") != "identified":
                notes.append(c["status"])
            cell = lambda s: str(s or "").replace("|", "/").replace("\n", " ")
            lines.append(f"| {cid} | {cell(c['title'])} | {cell((c.get('trigger') or {}).get('v'))} | {cell(actions)} | "
                         f"{', '.join(map(str, pages))} | {cell('; '.join(notes))} |")
        lines.append("")
    return "\n".join(lines) + "\n"
