TASK (global consistency review). The BRIEF below was written by several focused calls side by side (timing, inputs &
decisions, paths & events, activities & treatment), each without seeing the others, then joined by code. You have the
same protocol data they had (above). Return ONLY additions and corrections; never restate an item that is right.

Find and fix:
1. Missing connections between parts: a decision's outcome items not tied to the visits, events or paths they change;
   a path whose `logic` lacks the decision/event items it follows (edit `paths[id=P3].logic`); an event effect that
   counts a date (follow-up, end of study) without the timing item or relation that dates it; a visit that a decision
   or event cancels or adds without that item naming the visit; an input read by one part but declared differently by
   another (keep one id, fix the references); an id that does not exist.
2. Contradictions between parts: two items giving different numbers, windows or effects for the same case. If the
   rules settle it (majority reading, the detailed section over a summary, the arithmetic), correct the wrong item and
   cite the settling rule ids. If they do not, add a conflict.
3. The CODE ISSUES listed in the payload (each names its type and ref).
4. CONFLICT HINT RULES: each gets a conflict when it is a real open question the brief needs answered (with
   needs_human, question, options, options[0] = what the brief uses, and patches), otherwise `accounted`.
   A conflict needs_human only when the answer changes a date, window, whether a visit happens, dosing or the schedule
   a patient follows, and no rule answers it.

Edits: {path, value_json, decision: the issue ref or rule id it fixes, reason}. Paths like `logic[id=LE4].rule`,
`logic[+]` (a full item {id, applies_to, case, rule, inputs, if_missing, changes_dates, sources}; new review items
are LX1, LX2 ...), `paths[id=P3].logic`, `relations[+]` ({frm, to, rule, src: {pages: [], blocks: [], rules: [ids]},
more: []}), `inputs[+]` ({id, type, stage, choices, triggers, note, more: []}), `inputs[id=x]` (null removes a
duplicate), `visits[id=V8].anchor`, `decisions[id=D2].values`, `events[id=E4].inputs`. New conflicts are CX1, CX2 ...
Never invent clinical behaviour: if no rule says what happens, write that the protocol does not state it, or ask.
