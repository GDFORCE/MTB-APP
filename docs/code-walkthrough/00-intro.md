# The protocol-to-schedule pipeline, explained piece by piece

Made on 1 December 2026 by `backend/scripts/code_walkthrough.py`. The code in this file is copied from the real files
each time it is made, with the real line numbers, so it is always the code that runs. The explanations are written by
hand in `docs/code-walkthrough/*.md`. If the code changes, rerun the script.

## How to read this file

- Each section shows one piece of code (a function, a class part, or a group of constants), then explains it.
- **"What it does"** says the job of the piece in plain words.
- **"Line by line"** goes through the lines that matter. A line is named by a short quote of its code, for example
  `if at != START`. Lines that only build a message or copy a value are grouped together.
- The files come in the order the pipeline runs them. If you want the newest part first, start at Part 5.

## The big picture

A protocol PDF goes in. A schedule for each participant comes out. In between, there are five stages. Two kinds of
worker do the stages:

- **The AI** reads the protocol and writes things down (always with a quote from the page).
- **The program** checks what the AI wrote, builds what can be built without the AI (paths, test cases, dates), and
  sends mistakes back to the AI.

```
protocol PDF
 │
 ├─ 1  pages ............... PROGRAM (+ LlamaParse service): every page kept exactly
 │                           code: app/protocol_v3/__main__.py, parse.py (not explained here, see the appendix)
 │
 ├─ 2  conditions .......... AI per section, PROGRAM checks quotes: every "if X happens, Y must happen"
 │                           code: app/protocol_v3/conditions/ (the shared parts are explained in Part 2)
 │
 ├─ 2b visits and paths .... AI per section, PROGRAM checks and builds every complete path
 │                           code: app/protocol_v3/visits/  (Parts 4 to 9)
 │
 ├─ 3  schedule program .... PROGRAM makes test cases, AI writes ONE program for the protocol,
 │                           PROGRAM runs it on every case and sends failures back
 │                           code: app/protocol_v3/schedule/  (Parts 10 to 12)
 │
 └─ patient dates .......... the saved program runs on one participant's record (in the sandbox, Part 13)
```

The command that runs all of them is `python -m app.flowmap.pipeline` (Part 1).

## A running example

The explanations use small real examples. Two of them come back often:

1. **From the CLEAR protocol (the one you uploaded):** *"After providing informed consent, each participant will
   complete a Screening Visit and a 28-day Washout Period (if necessary) between Day (D)-49 and D-8."* In stage 2 this
   is a condition. In stage 2b it becomes a visit (Screening, between D-49 and D-8, counted from D1) and a branch
   (washout needed: yes or no).
2. **From NCT01852942:** Day 0 is recorded on 4 January 2027. The Day 14 visit is counted from Day 0, so it is on
   18 January. Month 1 is one calendar month later, 4 February.

## Words used everywhere

| Word | Meaning |
|---|---|
| **section** | A part of the protocol cut at its own headings (for example "8.2 Schedule of events"). Each AI call works on one section but sees the whole protocol. |
| **prefix** | The first two messages of every AI request: the instructions and the complete protocol. They are the same in every request of a stage, so the AI provider keeps them in its cache and charges less. |
| **task** | The last message of a request: what to do now (for example "DETAIL section S07"). |
| **saved reply** | Every AI reply is saved in a `calls/` folder with a key. If the same request is made again, the saved reply is used and nothing is paid. |
| **evidence / quote** | A piece of text copied from one page. The program checks that it is really on that page. |
| **F value** | How the AI writes a fact: `{"s": "stated", "v": "6 months", "ev": ["e1"]}`. `s` says if the protocol states it (`stated`), does not say (`not_specified`), it does not apply (`na`), or it is unclear (`unresolved`). |
| **visit map** | The output of stage 2b: visits, events, branches, links, paths, with quotes (`visits.json`). |
| **path** | One complete route a participant can take, from the first visit to an end. Built by the program. |
| **overlay** | Something that can happen at any time (withdrawal, pregnancy). It is shown on the paths it can reach, not multiplied into more paths. |
| **case** | A test for the schedule program: a pretend participant record and what must come out. |
| **sandbox** | A separate, locked-down Python process where AI-written code runs. |
