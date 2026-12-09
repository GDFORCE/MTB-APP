"""Write docs/schedule-pipeline-code-<date>.md: every line of the protocol-to-schedule pipeline's code, in reading order,
for a person to read line by line. Generated from the files themselves, so it is exactly the code that runs; rerun it
after any change.

python scripts/pipeline_code_document.py [--out <file>]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import time

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent

PARTS = [
    ("1. The whole pipeline in one command", [
        ("app/flowmap/pipeline.py", "Runs every stage in order: pages, conditions, visits and paths, schedule program, "
                                    "then the older flow map. Paid calls only with --live."),
    ]),
    ("2. Step 1: pages", [
        ("app/protocol_v3/__main__.py", "Command line of step 1: reads the PDF into page records (--pages-only)."),
        ("app/protocol_v3/parse.py", "Every physical page kept exactly: PDF text, LlamaParse tables and picture text."),
        ("app/protocol_v3/checks.py", "Text normalisation used by every quotation check."),
        ("app/protocol_v3/document.py", "Is the PDF the whole document? Read from its printed 'Page N of M'."),
    ]),
    ("3. Step 2: the condition list (every 'if X happens, Y changes')", [
        ("app/protocol_v3/conditions/__main__.py", "Command line of the condition list."),
        ("app/protocol_v3/conditions/requests.py", "The AI instructions (ci-1, ci-2 kept word for word; ci-3 default) and tasks."),
        ("app/protocol_v3/conditions/run.py", "The run: sections, calls, quotation checks, review, consolidation. Its Run "
                                              "class is also the base of the visits and schedule stages."),
        ("app/protocol_v3/conditions/sections.py", "Splits the protocol into sections from its own headings."),
        ("app/protocol_v3/conditions/verify.py", "Checks every quotation is on its page; fixes page/part mistakes."),
        ("app/protocol_v3/conditions/client.py", "The OpenAI client: cached prefix, Flex tier, retries."),
        ("app/protocol_v3/conditions/usage.py", "Token counts and cost."),
    ]),
    ("4. Step 2b: visits, links and complete paths", [
        ("app/protocol_v3/visits/__init__.py", "What the package holds."),
        ("app/protocol_v3/visits/tables.py", "The program's own reading of ruled schedule tables (a second reader)."),
        ("app/protocol_v3/visits/requests.py", "The AI instructions (vi-1): FRAME, DETAIL, REPAIR, REVIEW."),
        ("app/protocol_v3/visits/model.py", "How each AI reply is cleaned and merged; nothing is dropped or renamed."),
        ("app/protocol_v3/visits/paths.py", "Every check, and the complete paths built by the program."),
        ("app/protocol_v3/visits/run.py", "The run: frame, detail per section, checks, review, checks, reports."),
        ("app/protocol_v3/visits/report.py", "visits.md with the paths as one flowchart."),
        ("app/protocol_v3/visits/__main__.py", "Command line of the visits stage."),
    ]),
    ("5. Step 3: the schedule program (dates)", [
        ("app/protocol_v3/schedule/__init__.py", "What the package holds."),
        ("app/protocol_v3/schedule/cases.py", "The test cases, made by the program from the visit map (no AI)."),
        ("app/protocol_v3/schedule/requests.py", "The AI instructions (sp-1): WRITE and FIX."),
        ("app/protocol_v3/schedule/program.py", "Taking the program out of a reply; running it on a record; its result."),
        ("app/protocol_v3/schedule/checks.py", "Runs the program on every case and says what does not match."),
        ("app/protocol_v3/schedule/run.py", "The run: write, check, fix (up to 3 times), save; one participant's dates."),
        ("app/protocol_v3/schedule/__main__.py", "Command line of the schedule stage (and --record for one participant)."),
    ]),
    ("6. Where the generated program runs", [
        ("app/flowmap/sandbox.py", "The existing sandbox: checked source, separate process, time limit."),
    ]),
    ("7. Test tools (not part of the pipeline)", [
        ("scripts/visit_path_score.py", "Scores a visit map against an answer key."),
        ("scripts/step2_dry_run.py", "Dry run of steps 1 and 2 over a folder of PDFs, no paid call."),
    ]),
]

NOT_PRINTED = [
    ("app/kit/pdf_input.py", "kit's PDF reader, shared and unchanged here. Used: open_pdf (resets cropped pages), "
                             "schedule_tables (ruled tables found by PyMuPDF), link_continued_tables (tables running over "
                             "pages), mark_word, table_marks and merge_letter_footnotes (what counts as a mark)."),
    ("app/kit/llm.py", "parse_json_tolerant: reads an AI reply as JSON."),
    ("tests/test_protocol_v3_visits.py, tests/test_protocol_v3_schedule.py, tests/test_visit_path_score.py, "
     "tests/test_protocol_v3_conditions.py, tests/test_flowmap_pipeline.py", "the tests (scripted model, no cost)."),
]


def status_of() -> dict[str, str]:
    """new / changed for files git sees as untracked or modified (paths relative to the repo)."""
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=REPO, capture_output=True,
                         text=True, encoding="utf-8").stdout
    found = {}
    for line in out.splitlines():
        code, path = line[:2], line[3:].strip().strip('"')
        found[path] = "new" if "?" in code or "A" in code else "changed"
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    today = time.strftime("%Y-%m-%d")
    out = args.out or REPO / "docs" / f"schedule-pipeline-code-{today}.md"
    states = status_of()
    files = [(title, path, why) for title, items in PARTS for path, why in items]
    total = sum(len((BACKEND / p).read_text(encoding="utf-8").splitlines()) for _, p, _ in files)
    lines = [f"# Protocol to schedule: all the pipeline's code ({today})", "",
             "Generated by `backend/scripts/pipeline_code_document.py` from the files themselves, so it is exactly the "
             "code that runs. Rerun it after any change. Line numbers match the files.", "",
             "## How it fits together", "", "```",
             "protocol PDF",
             " └─ 1  pages ............ every page kept exactly (PDF text; LlamaParse tables and picture text)",
             " └─ 2  conditions ....... AI, per section: every 'if X happens, Y changes', with quotes checked on the page",
             " └─ 2b visits and paths . AI: every visit, event, branch, link (quoted); the PROGRAM checks them and builds",
             "                          every complete path",
             " └─ 3  schedule program . the PROGRAM makes test cases from the visit map; the AI writes one program for the",
             "                          protocol; the PROGRAM runs it on every case and sends failures back (up to 3 fixes)",
             " └─ patient dates ....... the saved program run on a participant's record (sandbox), recomputed each time",
             "```", "",
             "**Reading order:** part 5 (the new step 3) is the shortest and the newest; part 4 feeds it; part 3 is the base "
             "class every AI stage reuses (`Run`: calls, caching, saved replies, quotation checks).", "",
             f"**Size:** {len(files)} files, {total:,} lines. Status from git, against the last commit: **new** (not "
             "committed yet), **changed** (differs from the last commit; this includes earlier uncommitted work, e.g. the "
             "Flex tier in client.py and usage.py from 30 November), **unchanged** (reused as committed).", "",
             "## Contents", ""]
    for title, items in PARTS:
        lines.append(f"- {title}")
        for path, why in items:
            anchor = path.replace("/", "").replace(".", "").replace("_", "").lower()
            state = states.get(f"backend/{path}", "unchanged")
            lines.append(f"  - [{path}](#{anchor}) ({state}) — {why}")
    lines += ["", "Reused but not printed:", ""] + [f"- `{p}`: {why}" for p, why in NOT_PRINTED] + [""]
    for title, items in PARTS:
        lines += [f"## {title}", ""]
        for path, why in items:
            text = (BACKEND / path).read_text(encoding="utf-8")
            code = text.splitlines()
            state = states.get(f"backend/{path}", "unchanged")
            width = len(str(len(code)))
            lines += [f"### {path}", "", f"*{state}, {len(code)} lines.* {why}", "", "```python"]
            lines += [f"{n:>{width}}  {line}" for n, line in enumerate(code, 1)]
            lines += ["```", ""]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out} ({len(files)} files, {total:,} lines of code)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
