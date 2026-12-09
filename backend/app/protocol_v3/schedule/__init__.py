"""Step 3, the protocol as code (rebuilt 2026-12-01): one Python program per protocol, written by the AI from the
step-2 schedule rule book, checked against tests written independently from the protocol pages.

- ``contract``: the record the program reads, the result it returns, and the date arithmetic for expected dates;
- ``cases``: the independent tests: cleaned, quotations and numbers checked, dates worked out, a quarter hidden;
- ``requests``: the instructions (sc-1) and the TESTS, COVER, WRITE, FIX and JUDGE tasks;
- ``program``: taking the program and its settings out of a reply, running it in the sandbox, one participant's dates;
- ``checks``: every test, and the checks that hold for every protocol (same input, same output; entered facts kept;
  an entry never changes the past), and rule coverage;
- ``run``: the stage (tests, write, check, cover, judge, fix, save), ``check_saved`` and ``dates_for``;
- ``report``: report.md.
"""
