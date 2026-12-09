# Part 6. Cleaning and merging the AI's replies — `app/protocol_v3/visits/model.py`

The AI answers in many replies: one FRAME, one DETAIL per section, one REVIEW per section. This file puts them all
into one **store** (the visit map being built). Its rules:

- nothing the AI writes is dropped or renamed;
- each new item gets a global id (V01, E01, B01, L001), and every reference to it is rewritten;
- when two sections say different things about the same field, both are kept and the difference is recorded;
- an item the review says is wrong is marked "removed" with the reason, never deleted.

{{code app/protocol_v3/visits/model.py::doc}}

{{code app/protocol_v3/visits/model.py::imports}}

`_clean_field` and `_evidence_ids` come from the condition list (Part 2), so an F value is cleaned the same way in
both stages.

## Constants

{{code app/protocol_v3/visits/model.py::KINDS}}

The four kinds of item and the letter of their ids.

{{code app/protocol_v3/visits/model.py::WIDTH}}

How many digits an id has: V01 (2), L001 (3; there are more links than visits).

{{code app/protocol_v3/visits/model.py::LISTS}}

Fields that are lists of words; when two replies give them, the lists are joined.

{{code app/protocol_v3/visits/model.py::TIMING_READ}}

The parts of a visit's timing the program reads. Any other part the AI writes (for example "dayNumbering") is kept and
counted in the labels report.

## The store

{{code app/protocol_v3/visits/model.py::new_store}}

An empty visit map: the four kinds of item, plus unplaced findings, condition accounts, evidence (quotes), removed
items, conflicts, answers to problems, and ids that were renamed.

{{code app/protocol_v3/visits/model.py::active}}

The items of one kind that were not removed. Every check and the path builder use only active items.

{{code app/protocol_v3/visits/model.py::_next_id}}

The next free id of a kind: count + 1, moving on if that id is taken. Example: with V01–V06 taken, the next is V07.

## Reading values the AI wrote

{{code app/protocol_v3/visits/model.py::as_field}}

Turns a value into an F value. If the AI already wrote `{"s": ..., "v": ...}` it is cleaned. If it wrote a plain value
(for example `"offset": "1 month"` instead of `{"s": "stated", "v": "1 month"}`), that is what it states. Empty means
"not specified".

{{code app/protocol_v3/visits/model.py::stated}}

True when a field is stated and has a value. Used by many checks.

{{code app/protocol_v3/visits/model.py::_ev}}

Puts evidence references into one shape, `{"primary": ..., "supporting": [...]}`, whatever shape the AI used (a dict,
a list, or one id).

{{code app/protocol_v3/visits/model.py::_strings}}

A list of non-empty strings, from a list or a single value.

## Cleaning one item

{{code app/protocol_v3/visits/model.py::clean_item}}

**What it does:** makes an item's known fields one shape, and **keeps every other key as written**.

**Line by line:**
- `item = dict(raw)`: start from everything the AI wrote.
- For a visit: each timing part becomes an F value (`more` is kept as it is); a timing written as plain text is kept
  as `asWritten`; `mode` becomes an F value; activities and table references are cleaned.
- For a branch: each option is cleaned; `otherwise` gets the id "otherwise".
- For a link: `changes` becomes a list of words; an `if` written as text becomes `{"text": ...}`.

{{code app/protocol_v3/visits/model.py::_clean_activity}}

An activity written as plain text becomes `{"name": ...}`. Its conditions and evidence become lists. Other keys stay.

{{code app/protocol_v3/visits/model.py::_clean_option}}

An option gets an id (`o1`, `o2` if missing). Its `then` keeps everything, with `adds`, `removes` and `keeps` as lists.
`requires` and `requiresAny` become lists.

## Is the reply usable at all?

{{code app/protocol_v3/visits/model.py::shape_problems}}

**What it does:** finds problems that make a reply unusable, before anything is merged: not a JSON object; a list
field that is not a list; an item that is not an object; an evidence id used by an item but missing from `evidence`;
evidence without an integer page or a quote. The run sends these back once ("your previous reply had these
problems"). At most 30 problems are listed.

## Rewriting references

{{code app/protocol_v3/visits/model.py::_remap_ev}}

Each reply numbers its quotes e1, e2... The store numbers all quotes Q0001, Q0002... This rewrites every `ev` in the
reply from local to global numbers.

{{code app/protocol_v3/visits/model.py::_FREE_TEXT}}

Fields that hold free text (quotes, explanations, names). References are never rewritten inside them, so a sentence
that happens to contain "new:V1" stays as written.

{{code app/protocol_v3/visits/model.py::_remap_refs}}

**What it does:** rewrites every reference to a new item. Example: the AI wrote a new visit `new:V1` and a link `to:
"new:V1/CT scan"`. If `new:V1` became `V07`, the link now says `V07/CT scan`. It also handles option references like
`new:B1.o2` → `B07.o2`.

{{code app/protocol_v3/visits/model.py::_norm}}

Text in a normal form (lower case, spaces, quotes and dashes the same), so "±7 days" and "± 7 Days" compare equal.

## Merging values from two sections

{{code app/protocol_v3/visits/model.py::merge_field}}

**What it does:** decides what to keep when a field already has a value and a new reply gives one.

- Old not stated, new stated: take the new one (from "na", the old one is kept as `before`).
- New not stated: keep the old one.
- Same value: keep it and join the evidence.
- Different values: **keep the old one, put the new one beside it in `also`, and record a conflict.** The checker
  turns every conflict into a review item ("one place states ±7 days, section S05 states ±5 days; both are kept").

{{code app/protocol_v3/visits/model.py::_merge_activities}}

Joins two lists of activities. Two activities are the same if they have the same name and the same `if`. The same
activity from two sections keeps one entry with both sets of conditions and evidence.

{{code app/protocol_v3/visits/model.py::_merge_option}}

Joins two versions of one branch option: `adds`, `removes` and `keeps` are joined; a different `ends` (or other value)
is a conflict; `requires`, conditions and evidence lists are joined.

{{code app/protocol_v3/visits/model.py::merge_item}}

**What it does:** joins a new version of an item into the one already in the store, field by field:

- `ev`: the first primary quote stays primary; the others are added as supporting.
- word lists (`aliases`, `conditions`, `unresolved`): joined.
- `name` of a visit or event: a different name is added to `aliases` (one visit, several names).
- `activities`, `table`, `timing` (part by part, with `merge_field`), any F value, `options`, `otherwise`, `more`:
  each merged by its own rule above.
- any other field: set if empty; if different, a conflict (both kept).
- `sections`: records every section that stated this item.

## `merge_reply`: one whole reply into the store

{{code app/protocol_v3/visits/model.py::merge_reply}}

**What it does:** the main function of this file. Takes one checked reply and adds it to the store.

**Line by line:**
1. **Evidence:** each quote gets a global id (`Q0001`...) and remembers its section; `_remap_ev` rewrites the reply to
   use them.
2. **New ids:** for each item in the reply:
   - an id already in the store means "add to that item";
   - in the FRAME reply, an id like `V07` not in the store is accepted as given (the frame numbers the map);
   - after the frame, an unknown id is **treated as new**, even if it looks like `V40`. Two sections could otherwise
     invent the same id for two different visits. It is recorded in `renamed` (shown as an info item).
   - `store[kind].setdefault(gid, {"id": gid})`: the id is reserved at once, so the next new item gets the next id.
3. `parsed = _remap_refs(parsed, ids)`: every reference to a new item is rewritten.
4. Each item is cleaned (`clean_item`) and either added (new) or merged (`merge_item`).
5. **Unplaced findings** are added with their section.
6. **Accounts:** for each condition, the items that carry it, or the reason it is not about visits.
7. **remove** (only in REVIEW replies): the item is marked `removed` with the reason and section. It stays in the
   file for a person to see.
8. **answers** (REVIEW replies): the AI's answers to the program's problems are kept.
9. It returns what changed: added, extended, renamed, removed, unplaced.

## The map in short form for the AI

{{code app/protocol_v3/visits/model.py::_v}}

The value of a field for the short form: the value when stated, otherwise its state ("not_specified").

{{code app/protocol_v3/visits/model.py::map_lines}}

**What it does:** one short JSON line per active item, for the shared block and for the REVIEW task. Visits are in
time order (`seq`). `only` limits it to some items (the REVIEW task shows only the items of its section). Empty fields
are left out to keep it small. Example line:
`V {"id":"V03","name":"Month 1","seq":3,"timing":{"from":"V02","offset":"1 month","window":"±7 days"},...}`

{{code app/protocol_v3/visits/model.py::_seq}}

A visit's time order as a number; a visit with no `seq` goes last.

{{code app/protocol_v3/visits/model.py::home_section}}

**What it does:** which section an item belongs to, for the REVIEW. Normally the first section that stated it. An item
only the FRAME stated has no section of its own, so it belongs to the section holding the page of its main quote.
Without this, problems with frame-only items never reached any review (a gap found while building).
