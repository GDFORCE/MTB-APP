TASK (check the reviewer questions against the protocol). The coder brief was written from rules extracted from a
clinical-trial protocol, without the protocol text. Where the brief could not settle something it wrote a QUESTION for a
person. A person must only be asked what the protocol leaves open or contradicts AND what changes the schedule (a visit
date or window, whether a visit happens, dosing, or the path a patient follows). For each question below you get its
options (option 0 = what the brief uses now) and the PROTOCOL TEXT of the passages concerned, each line starting with
its block id and page. Read the protocol text, not only the question.

For each question return exactly one check:
- verdict "answered": the protocol text states the answer (a rule, footnote, definition, a word such as "immediately",
  or plain arithmetic from stated numbers). option = the option that says the same (0 when the brief already follows
  it), or -1 when none of the options says it; answer = the protocol's answer in one line; quotes = the passage(s) that
  settle it, copied word for word from the PROTOCOL TEXT with the page shown on its line.
- verdict "app_handled": the question is about something the app always handles for every trial and the protocol gives
  no rule of its own for it: the actual date a visit happens (the site records it), late, missed or out-of-window
  visits, past dates, trial suspension, amendments, re-consent. option = the option that matches what the app does
  (usually 0); quotes may be empty.
- verdict "needs_human": the protocol really is silent, or two passages really disagree, and the answer changes the
  schedule. quotes = the passages behind each reading (word for word, with pages); why = in one line, what is missing
  or which passages disagree. An option that no passage supports is not a reading of the protocol: say so in why.

Rules:
- Never use outside knowledge of the drug, the disease or "usual" trial practice. Only the PROTOCOL TEXT counts.
- A question whose options would all give the same dates, visits, doses and paths does not change the schedule:
  verdict "answered" or "app_handled" with option 0, why = that it changes nothing.
- When unsure whether the text settles it, choose "needs_human": a wrong "answered" removes a question a person
  should have seen.
- Quotes must be copied exactly (you may join two parts of one passage with "..."); code checks every quote on its page
  and keeps the question when a quote is not found.
