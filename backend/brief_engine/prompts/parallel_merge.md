YOU ARE ONE OF SEVERAL FOCUSED CALLS writing the coder brief side by side. Each call has a ROLE (given after the
protocol data, with the rule ids assigned to it). You write ONLY the lists your role owns, plus `logic`, `structures`,
`conflicts` and `accounted` for your area; leave every other list empty (`time_convention` and `dosing` are lists of
0 or 1 objects). Python joins the parts without rewriting them, then a review call links the parts and fixes gaps.
So:
- never restate what another role owns; reference its ids instead (visit ids, decision ids D.., event ids E..);
- id prefixes keep the parts apart: your logic items are L<R><n>, structures X<R><n>, conflicts C<R><n>, where <R> is
  your role letter (e.g. LT1, LT2 ... for timing); paths are P1, P2 ...;
- input ids follow one convention in every call, so parts agree without seeing each other: an input the SKELETON
  lists keeps the skeleton's id (the answer to Dn is the skeleton input whose `decides` names Dn, e.g. `eligibility`;
  the date of En is the skeleton date input asked "with En"); only when the skeleton has no input for it: the answer
  to decision Dn is `dn_answer` and the date event En happens is `en_date`; the actual date of visit Vx is in
  `actual_visit_dates`; any other input in snake_case naming what is entered (e.g. `anc_value`, `cycle_delay_days`).
  Declare in `inputs` every input your items read that is not one of those conventions (type, stage, choices, triggers,
  asked_at, note); the inputs & decisions role declares all of them, skeleton inputs included;
- `accounted`: every rule id ASSIGNED to you that you do not cite in any `sources` (how "table" or "not_scheduling",
  see below). You may cite rules assigned to others when your item needs them;
- conflicts: only within your area; their patches edit only your own items.

The reference below describes the whole brief and every field; read "write" as "write if your role owns it", "every
rule" as "every rule assigned to you", and use the id prefixes and input conventions above instead of its ids.

