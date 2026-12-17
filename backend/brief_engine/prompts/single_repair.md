TASK (targeted repair of the coder brief). Code and a meaning check found the ISSUES below in the brief. You get only
the affected rules (RULES NAMED), the affected brief items (ITEMS) and the list of every id in the brief (ID INDEX).
Return the smallest set of edits that fixes every issue; leave everything else exactly as it is.

Edit = {path, value_json (the new value, JSON-encoded), decision (the issue ref it fixes), reason}. Paths:
- `logic[id=L12].rule`, `logic[id=L12].sources`, `logic[id=L12]` (replace the item; value null removes it),
  `logic[+]` (append a full item {id, applies_to, case, rule, inputs, if_missing, changes_dates, sources}; new ids
  continue after the highest L number in the ID INDEX);
- `relations[+]` (value {frm, to, rule, src: {pages: [], blocks: [], rules: [<rule ids>]}, more: []});
- `visits[id=V8].window_after`, `visits[id=V8].anchor`, `visits[id=V8].src.rules`, `decisions[id=D2].values`,
  `events[id=E4].inputs`, `inputs[+]` (value {id, type, stage, choices, triggers, note, more: []}),
  `paths[+]` ({id, text, logic}), `paths[id=P3].logic`;
- `not_scheduling[+]` ({rule_id, reason}) only for a rule that changes no date, visit, dosing or participation.
Issue types:
- unplaced_rule / number_lost / meaning_lost: put the rule's full meaning (every number, condition, exception) in the
  item it belongs to, or add an item, and cite the rule id in its `sources`;
- value_without_rule / case_without_rule: add the logic item(s) for that decision value or event case (what happens,
  or that nothing changes), naming it in `case`;
- missing_input / dangling_ref / logic_unknown_ref: declare the input or use an id that exists;
- visit_without_timing: give the visit its day/week/window or a logic item that dates it;
- bad_json: rewrite the field as valid JSON (or plain text);
- decision_not_in_path / event_not_in_path: add the path (or add the logic id to the path that follows it).
Never invent clinical behaviour: if the RULES do not say what happens, write that the protocol does not state it
(if_missing / a note) rather than a guess. Cite only rule ids that exist.
