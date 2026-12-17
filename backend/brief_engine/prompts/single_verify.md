TASK (meaning check of the coder brief). Below are RULES read from a clinical-trial protocol and, for each, the brief
items that cite it (logic items, relations, visits, decisions, events, structures) or the table cells it was matched
to. Code has already checked that every rule is cited somewhere; you check that the citing items KEEP ITS MEANING.

For each rule, report a problem only when the items citing it, read together:
- lose or change a number, window, count, interval, limit or unit the rule states;
- drop or flip a condition, an exception, a negation ("not", "only", "unless") or a precedence;
- apply it to the wrong visits, schedule, arm, case or decision value;
- lose a branch or an effect (a visit added, removed, moved, held; dosing changed; participation ended);
- mark it as not scheduling ("not_scheduling") when it does change a date, a visit, dosing or participation;
- match it to table cells that do not say what the rule says.
Wording, order and form (prose vs JSON) do not matter. A rule stated more fully elsewhere in the items is kept.
A rule that is a duplicate of another cited rule is kept when the other carries its meaning.
severity "error" when the schedule code written from the items would compute a different date, visit, dose or path
than the rule; "warn" for anything else worth a look. item = the citing item's id ("" when none). problem = one line:
what the rule says that the items do not. Return an empty list when every rule's meaning is kept.
