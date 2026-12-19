TASK: Complete the SKELETON below with what each decision can answer, how each event can play out, and what the site enters. The skeleton's ids are final: use exactly its decision, event and visit ids, and do not add, rename or drop any.

Read the whole document above. Return:

decisions: one entry per skeleton decision (same id).
- answers: EVERY possible answer the protocol gives (eligible / not eligible; each arm; dose / delay; CR, PR, SD, PD, NE...), each with what it means or when it applies, and the block ids that state it. A yes/no decision has two answers. Use the protocol's own words for the values.

events: one entry per skeleton event (same id).
- cases: every way the protocol says the event can play out, when the effect differs (an SAE that removes the subject vs one that does not; a dose delay for low counts vs for neurotoxicity), each with its effect in one line and its block ids. An event with one effect has one case "default".

inputs: EVERYTHING the site has to enter for every patient's dates and path to be worked out, and WHEN it is asked:
- the dates entered when a patient is added (asked "initial"): the date of every visit the schedule counts from before treatment starts, e.g. the screening date and the planned Day 1 / first-dose / randomization date. A protocol that times any visit from a date always needs at least one of these;
- the answer to each decision (asked at its visit; choices = the decision's answer values);
- the measurements or results a decision is worked out from (lab values, response, toxicity grade), asked at the visit where they are known;
- the date of each event (asked "with <event id>"), plus any answer that picks the event's case;
- anything else a timing rule reads (dose given or not, actual dose date...).
Each input: id in snake_case, what is entered, type (date, bool, choice, number, text), choices (for a choice; else []), asked (initial | <visit id> | with <event id> | ongoing | any), decides (the decision / event ids it settles or records), blocks. Actual visit dates are always recorded by the app: do not list them.

Block ids are written without brackets: p49_b4, not [p49_b4].

Every decision must be recorded by some input (its answer) and every event by some input (its date).
