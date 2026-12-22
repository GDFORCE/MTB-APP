TASK: List what the site enters for the SKELETON below. The skeleton's ids are final: use exactly its decision, event and visit ids, and do not add, rename or drop any.

Read the whole document above. Return:

decisions: always []. events: always []. Another call lists their answers and cases.

inputs: EVERYTHING the site has to enter for every patient's dates and path to be worked out, and WHEN it is asked:
- the dates entered when a patient is added (asked "initial"): the date of every visit the schedule counts from before treatment starts, e.g. the screening date and the planned Day 1 / first-dose / randomization date. A protocol that times any visit from a date always needs at least one of these;
- the answer to each decision (asked at its visit). When the entry IS the decision's answer: type choice, `choices` left [], and `decides` holding only that decision id; code fills in the decision's answers. A plain yes/no decision may be type bool;
- the measurements or results a decision is worked out from (lab values, response, toxicity grade), asked at the visit where they are known;
- the date of each event (asked "with <event id>"), plus any answer that picks the event's case (type choice, `choices` left [], `decides` only that event id: code fills in the cases);
- anything else a timing rule reads (dose given or not, actual dose date...).
Each input: id in snake_case, what is entered, type (date, bool, choice, number, text), choices (for any other choice, every allowed value in the protocol's own words; else []), asked (initial | <visit id> | with <event id> | ongoing | any), decides (the decision / event ids it settles or records), blocks. Actual visit dates are always recorded by the app: do not list them.

Block ids are written without brackets: p49_b4, not [p49_b4].

Every decision must be recorded by some input (its answer) and every event by some input (its date).
