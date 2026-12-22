TASK: Complete the SKELETON below with what each decision can answer and how each event can play out. The skeleton's ids are final: use exactly its decision, event and visit ids, and do not add, rename or drop any.

Read the whole document above. Return:

decisions: one entry per skeleton decision (same id).
- answers: EVERY possible answer the protocol gives (eligible / not eligible; each arm; dose / delay; CR, PR, SD, PD, NE...), each with what it means or when it applies, and the block ids that state it. A yes/no decision has two answers. Use the protocol's own words for the values.

events: one entry per skeleton event (same id).
- cases: every way the protocol says the event can play out, when the effect differs (an SAE that removes the subject vs one that does not; a dose delay for low counts vs for neurotoxicity), each with its effect in one line and its block ids. An event with one effect has one case "default".

inputs: always []. Another call lists what the site enters.

Block ids are written without brackets: p49_b4, not [p49_b4].
