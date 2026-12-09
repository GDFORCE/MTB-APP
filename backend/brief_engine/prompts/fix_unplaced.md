TASK (fix-up): Code checks found problems in the BRIEF JSON. You get the ISSUES, the full records of the RULES named in them, the SKELETON ENTRIES named in them, and the whole BRIEF JSON (parts A and B). Do NOT rewrite the brief: return targeted edits. Code applies them one by one and rejects any edit that points at nothing or breaks the brief.

Path syntax (same as the reviewer-answer step): dotted fields; pick list items by key; append with [+]; value_json is the JSON-encoded new value.
  events[id=E4].src.rules[+]            value_json "\"r_p38_1\""            (cite a rule on an object)
  decisions[id=D15].src.rules            value_json "[\"r_p45_6\"]"         (replace a whole list, e.g. to move a rule off an object)
  relations[frm=V1,to=V3].rule           value_json "\"...\""
  visits[id=V5].anchor                   value_json "\"V3\""
  events[+] / decisions[+] / inputs[+] / relations[+] / conflicts[+]   value_json = one full object in the schema's shape
  not_scheduling[+]                      value_json "{\"rule_id\": \"r_p9_1\", \"reason\": \"storage condition\"}"
  dropped[+]                             value_json "{\"id\": \"E30\", \"reason\": \"reporting only; no change to visits or dosing\"}"
  decision = the issue ref the edit fixes (e.g. "r_p38_1", "E25", "V99"); reason = one line.

By issue type:
- unplaced_rule: cite the rule on the object it is ABOUT (an object whose id is in its applies_to, or a relation/decision/event about those visits/periods), or create the missing relation/decision/event/input, or, only if it changes no date, visit, dosing or participation, add it to not_scheduling with a reason.
- misplaced_rule: the rule changes dates but is cited only on objects it is not about. Cite it on the right object (create it if needed) and remove it from the wrong one.
- skeleton_id_lost: a skeleton event/decision is missing from the brief. If it changes visits, dosing or participation, add it (events[+] / decisions[+], a full object built from the skeleton entry and its rules; add any input it needs). Otherwise add it to dropped with the reason.
- dangling_ref: point the reference at the id that the rules support. missing_input: add the input (inputs[+]).

Never change a field just to satisfy a check: do not move an event-triggered decision to a visit (use at = "any"), do not invent a visit, input or date. If an issue cannot be fixed truthfully, propose no edit for it; it will be reported to the reviewer.
Never change an existing conflict's question, options, answer or resolved_by (such edits are rejected). Change nothing that no issue asks for. Every object you add needs src (pages, blocks, rules) from the rules it is built from.
