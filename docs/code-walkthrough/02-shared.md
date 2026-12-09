# Part 2. The machinery every AI stage shares — `app/protocol_v3/conditions/run.py` and `requests.py`

The condition list (stage 2) was built first. Its `Run` class already knew how to call the AI cheaply, save every
reply, check quotations and split a section that is too long. The visits stage (`VisitRun`) and the schedule stage
(`ScheduleRun`) are **subclasses** of `Run`: they reuse these methods and add their own steps. So you only need to
understand these methods once.

This part shows only the pieces the new stages reuse, and the pieces changed on 1 December for "no closed lists".
The rest of the condition list (its own extraction, review and consolidation) is summarised in the appendix.

## The settings of a run

{{code app/protocol_v3/conditions/run.py::Settings:head}}

**What it is:** all the knobs of a run, with their defaults. The visits and schedule stages make their own copy
(`VisitSettings`, `ScheduleSettings`) that changes only a few of them.

- `model`, `reasoning_effort`: which AI model and how hard it thinks.
- `cache_ttl = "12h"`: how long the provider keeps the shared prefix in its cache.
- `parallel = 4`, `per_minute = 10`: at most 4 calls at the same time, at most 10 started per minute.
- `full_text_max_tokens`: the protocol must fit in one request; a protocol longer than this stops the run instead of
  being cut.
- `max_section_tokens`, `min_section_tokens`: how big a section may be.
- `cache_mode = "explicit"`: tell the provider exactly where the cached part ends (after the protocol), so the task
  after it is billed as normal input, not as a cache write.
- `est_output`: guessed reply sizes, only used for the cost estimate.

## Counting tokens

{{code app/protocol_v3/conditions/run.py::token_counter}}

Returns a function that counts tokens (the units the AI provider charges for). It uses `tiktoken` when it is
installed; otherwise it guesses "characters divided by 4". Only used for estimates and size limits.

{{code app/protocol_v3/conditions/run.py::_sha}}

A fingerprint (SHA-256) of a text. Two texts with the same fingerprint are exactly the same. Used to recognise "the
same request again".

{{code app/protocol_v3/conditions/run.py::StopRun:head}}

The error a run raises when it must stop on purpose, with a message for a person (for example "No condition list").

## The Run class

{{code app/protocol_v3/conditions/run.py::Run:head}}

{{code app/protocol_v3/conditions/run.py::Run.__init__}}

**What it does:** loads what step 1 made (`pages.json`, `protocol.md`, the LlamaParse reply and the PDF), builds the
prefix and its fingerprint, and makes the `calls/` and `reports/` folders. The visits and schedule stages write their
own `__init__` (they load other files), but they set the same fields, because the methods below use them:
`self.prefix`, `self.prefix_sha`, `self.instructions_id`, `self.count`, `self.usage_records`, `self._lock`,
`self._next_start`, `self.halted`, `self.failures`, `self.no_calls`.

### Not starting too many calls per minute

{{code app/protocol_v3/conditions/run.py::Run._throttle}}

**What it does:** spaces out the calls. With `per_minute = 10`, each call starts at least 6 seconds after the one
before. `self._lock` makes this safe when several threads call at once: each thread books the next free start time,
then waits until it comes.

### What makes two requests "the same"

{{code app/protocol_v3/conditions/run.py::Run._meta}}

**What it does:** the "key" of a request. A saved reply is reused only if all of these are equal: the prefix
fingerprint (same protocol, same instructions), the instructions version, the model, the reasoning effort, the task
fingerprint, and the shared-block fingerprint if there is one. Change any of them and the call is made again.

### Recording the cost of each call

{{code app/protocol_v3/conditions/run.py::Run._record}}

**What it does:** for every call (new or reused), stores the token counts the provider reported and the cost worked
out from the price table. `reused=True` means it was a saved reply and was not paid again.

### Making one AI call

{{code app/protocol_v3/conditions/run.py::Run.call}}

**What it does:** the single place where every AI request is made.

**Line by line:**
- `key = f"{stage}.{section}.{attempt}"`: the file name of the saved reply, for example `detail.S07.0.json`.
- `if path.is_file(): ... if saved.get("meta") == meta and ... "complete"`: a saved reply with the same key is
  reused and nothing is paid.
- `if self.halted is not None`: after a fatal error (no credit, no key), no more calls are made.
- `if self.no_calls`: in `--no-calls` mode a missing reply is recorded as a failure, not called.
- `messages = rq.with_task(self.prefix + ([shared] if shared else []), task)`: the request is: instructions,
  protocol, (optionally) one shared block, then the task.
- `if rq.prefix_sha(messages) != self.prefix_sha`: a safety check that the request really starts with the same
  prefix, so it will be served from the cache.
- `breakpoints = (1, 2) if shared else (1,)`: where the cached part ends: after message 1 (the protocol), and after
  message 2 (the shared block) when there is one.
- `self.client.call(messages, breakpoints)`: the real call to the provider (in `client.py`, see the appendix).
- `except CallError as error: if error.code in ("no_credits", "auth", ...)`: these errors stop all further calls.
- `path.write_text(...)`: the new reply is saved with its key and task, so a later run can reuse it.

### Reading a reply as JSON

{{code app/protocol_v3/conditions/run.py::Run._parse}}

Turns the reply text into data. `parse_json_tolerant` also accepts small mistakes in the JSON. An unreadable reply
becomes `None`, which the caller treats as "no usable reply". (The schedule stage does not use this: its reply is
Python code, read by `program.extract`.)

### Cutting the protocol into sections

{{code app/protocol_v3/conditions/run.py::Run.build_sections}}

**What it does:** uses `sections.py` to cut the protocol at its own headings. The AI outline (`outline`) is only used
when the program cannot find usable headings. `check_ownership` makes sure every page belongs to exactly one section,
so nothing is left out. The visits stage uses this only for an estimate made before the condition list exists;
normally it reuses the condition list's sections.

### The protocol must fit

{{code app/protocol_v3/conditions/run.py::Run.check_size}}

Counts the tokens of the whole protocol. If it is bigger than the limit, the run stops with a clear message. It
never cuts the protocol.

### Copy of a section for the task

{{code app/protocol_v3/conditions/run.py::Run._section_dict}}

{{code app/protocol_v3/conditions/run.py::Run._copy}}

`_section_dict` gives the section's id, pages and headings. `_copy` gives the text of the section itself, which is
put in the task as a reminder (the AI still quotes from the full protocol in the prefix).

### Checking every quotation, and one repair call

{{code app/protocol_v3/conditions/run.py::Run.verify_and_repair}}

**What it does:** checks each quotation in a reply. Those not found on their page are sent back once to the AI
("REPAIR"). The AI either gives the right quote or says `drop` (no passage supports it).

**Line by line:**
- `failed = self._verify(conditions, evidence)`: first check (below).
- `parsed, _ = self.call(stage, sec.id, 0, rq.task_repair(...))`: one repair request for all failed quotes.
- `if fix.get("drop")`: the AI says no passage supports it; the quote is marked `dropped_by_model` (and the item
  using it will be flagged later).
- `still = self._verify(...)`: check the repaired quotes again. Those still wrong stay "unverified".
- `condition["sourceVerified"] = ...`: for items with a primary quote, record whether it was found.

{{code app/protocol_v3/conditions/run.py::Run._verify}}

**What it does:** the program's own check of each quote, with `verify.check`. It fixes simple mistakes itself:
- the quote is on the page but in another part (the table instead of the text): **part corrected**;
- the quote is on one other page: **page corrected**;
- the quote runs over two pages: **split** into two quotes, one per page;
- otherwise it fails and goes to the repair call.

### When a reply is cut short

{{code app/protocol_v3/conditions/run.py::Run._split_section}}

**What it does:** if a section's reply was too long and got cut off, the section is cut into two halves ("S07a",
"S07b"), and each half is asked again. A section with one long piece of text is cut at a line in the middle.
Tables and pictures go with the half that holds their page.

## The AI request helpers in `requests.py`

{{code app/protocol_v3/conditions/requests.py::prefix_sha}}

The fingerprint of the first two messages (instructions and protocol). Same fingerprint means the provider can serve
them from its cache.

{{code app/protocol_v3/conditions/requests.py::with_task}}

A request is the prefix messages plus one more message: the task.

## "No closed lists" in the condition list (changed 1 December)

The owner's rule: when what the protocol says fits none of the listed values, the AI writes its own and the program
keeps it. Before this change, an unlisted relation became "other" and unknown fields were dropped.

{{code app/protocol_v3/conditions/requests.py::OPEN_VALUES}}

The paragraph added to the instructions (version ci-3): the listed values are the usual ones, not a closed list; a
new value is written as a short word and explained in "note"; a detail no field can hold goes in "more".

{{code app/protocol_v3/conditions/requests.py::_v3}}

Builds ci-3 from ci-2 by small text replacements. If ci-2 ever changed, `raise RuntimeError` stops it, so ci-2 stays
word for word (old saved replies depend on it).

{{code app/protocol_v3/conditions/run.py::STATES}}

{{code app/protocol_v3/conditions/run.py::CONDITION_KEYS}}

The usual values, and the keys the program reads on a condition. They are no longer used to reject or rename; only to
notice what is new.

{{code app/protocol_v3/conditions/run.py::_written}}

The heart of the rule: return the AI's value **as written**; use the default (`missing`) only when the AI wrote
nothing. A value that is not text (a list or object) is kept as JSON text.

{{code app/protocol_v3/conditions/run.py::_clean_field}}

Cleans one F value. The state `s` is kept as written. Every other key the AI wrote on the field is kept too.

{{code app/protocol_v3/conditions/run.py::_clean_action}}

Cleans one action. Modality and role are kept as written; "unstated" only when the AI wrote none. Before, a missing
role was set to "required", which was a guess.

{{code app/protocol_v3/conditions/run.py::_relation}}

A relation between two conditions keeps the AI's name for it.

{{code app/protocol_v3/conditions/run.py::_more}}

Any key the AI wrote on a condition that the program does not read is kept under `more`, not dropped.

{{code app/protocol_v3/conditions/run.py::open_values}}

**What it does:** makes `reports/open-values.json`: every value outside the usual lists and every kept extra field,
with where it is and how often. A reviewer can read them, and across protocols you can see which new values keep
coming back.
