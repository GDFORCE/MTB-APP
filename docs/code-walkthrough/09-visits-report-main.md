# Part 9. The readable report and the command line of stage 2b

## `visits.md` — `app/protocol_v3/visits/report.py`

{{code app/protocol_v3/visits/report.py::doc}}

{{code app/protocol_v3/visits/report.py::imports}}

{{code app/protocol_v3/visits/report.py::_cell}}

Makes a value safe inside a Markdown table cell (no `|`, no line breaks).

{{code app/protocol_v3/visits/report.py::_label}}

Makes a short label for the flowchart: one line, at most 48 characters, without the characters that would break the
Mermaid chart syntax (quotes and brackets).

{{code app/protocol_v3/visits/report.py::_f}}

An F value in words: the value when stated (plus any other value another section stated: "also stated: …"),
otherwise the state in brackets, for example "(not_specified)".

{{code app/protocol_v3/visits/report.py::_active}}

The items of one kind that were not removed.

### The flowchart of all paths

{{code app/protocol_v3/visits/report.py::mermaid}}

**What it does:** draws every path as one flowchart (Mermaid, which GitHub and many viewers show as a picture).

**Line by line:**
- `node(...)`: each item is drawn once: a visit as a box, a branch as a diamond, an end as a rounded box, an overlay
  as a flag.
- `edge(...)`: each arrow is drawn once, even if several paths use it.
- For each path: if it has decisions made at "start" (a cohort), it begins at a "Start" node, then the branch, then
  the first visit, with the option's label on the arrow. Then it walks the path's visits in order. After a visit where
  a branch is decided, it goes through that branch's diamond, and the next arrow carries the chosen option's label.
- At the end of each path, an end node says how it ends ("end of participation", "ends here", "repeats until …", or
  "NO END STATED").
- Each overlay is a flag linked by a dotted arrow ("can happen") from the first visit of its span.

### The whole report

{{code app/protocol_v3/visits/report.py::inventory_markdown}}

**What it does:** writes `visits.md` in this order:
1. the model, instructions, pages and number of conditions;
2. a warning if the PDF is only part of the protocol;
3. one line: complete or not, how many visits, events, branches, links, paths and overlays, and how many blocking and
   review items are open (and how many were blocking before the review);
4. failed calls, if any (the first 5, then "and N more");
5. **Paths:** the flowchart, then a table of paths (decisions, visits, end, overlays that can reach it);
6. **Visits:** a table (name and aliases, kind, entry/end, who, counted from, offset, window, repeat and until,
   activities, conditions);
7. events, branches (each option with what it adds, removes or ends, and what it requires), links;
8. the table check (marks carried per table, columns with no visit);
9. conditions (on the map, not about visits, not accounted for);
10. the labels the AI used;
11. every open item, and every unplaced finding.

{{code app/protocol_v3/visits/report.py::_seq}}

A visit's time order (the same helper as in the other files).

## The command line — `app/protocol_v3/visits/__main__.py`

{{code app/protocol_v3/visits/__main__.py::doc}}

{{code app/protocol_v3/visits/__main__.py::imports}}

{{code app/protocol_v3/visits/__main__.py::BACKEND}}

The `backend/` folder, to find `backend/.env`.

{{code app/protocol_v3/visits/__main__.py::main}}

**What it does:** reads the options, builds the settings and the AI client, and runs the stage.

**Line by line:**
- The options: the step-1 folder, `--out`, `--conditions`, `--plan`, `--no-calls`, the model and its settings, the
  limits (`--parallel`, `--per-minute`, `--full-text-max-tokens`), and the instructions version.
- `load_dotenv(BACKEND / ".env")`: reads the API keys from `backend/.env`.
- `model = args.model or os.getenv(...)`: the model from the option, or the environment, or `gpt-6-sol`.
- `if client is None and not args.plan and not args.no_calls`: the real AI client is made only for a real run. A
  test passes its own fake client; `--plan` and `--no-calls` never need one.
- `VisitRun(..., plan_only=args.plan)`: an estimate may run without the condition list.
- **`--plan`:** checks the size, reads the document and the tables, writes `plan.json` and the table reading, and
  prints the estimate. No call is made.
- Otherwise `run.execute()`, then it prints: a warning for a partial PDF, any failed calls, the counts, the open
  items (blocking before and after the review), quote states, and the estimated and actual cost.
- `except StopRun`: a planned stop (no condition list, protocol too long) prints its reason and exits with 2.

{{code app/protocol_v3/visits/__main__.py::main-guard}}
