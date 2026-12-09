# Flow map: the first real run, step by step

28 November 2026. This runbook takes one protocol from PDF to an enrolled patient on the flow map, in the app, with
real (paid) model calls.

**Nothing in it has been run with the real model yet.** Everything up to the first paid call has been tested:
- every route, on a real local database;
- a free dry run on the real NCT01852942 PDF.

## 0. What it costs, and what is already paid for

Since 30 November every call asks for OpenAI's **Flex** tier (`service_tier: "flex"`): the same model and the same
request, so the same answers, at half the Standard price, only slower. `PROTOCOL_V3_SERVICE_TIER=standard` turns it
off. If OpenAI rejects Flex the run carries on at Standard; if Flex stays busy for one call after the retries, only
that call is sent at Standard. The usage reports price each call at the tier OpenAI says it billed.

| Protocol | Condition list | Flow map | Total (Flex) | Total (Standard) |
|---|---|---|---|---|
| NCT01852942, the PDF already read on 27 November | about $0.12: 32 of 35 calls are saved and reused | about $2 (40 calls) | **about $2.10** | about $4.20 |
| NCT02365467 (50 pages, dry run 30 November) | about $0.97 | about $2 (borrowed from NCT01852942 until its condition list exists) | **about $3** | about $6 |

Prompt caching was already on before Flex: the protocol goes into every call, but after the first it is billed at a
tenth of the input price (89% of input tokens were cached in the 27 November run). Most of the cost is the model's
output.

- **LlamaParse:** charged separately when `LLAMA_CLOUD_API_KEY` is set. NCT01852942's reply is already saved.
- **Seeding:** NCT01852942's saved replies have been copied into the upload work folder
  `.tmp/flowmap-uploads/2767a3f7…dcdb/`. Uploading that same PDF resumes from them instead of paying again.
- **A stopped run** (credit ran out, the server restarted) is resumed by uploading the same file again. Every reply
  already received is reused; nothing is paid twice.

## 1. Before starting (free)

1. Start MongoDB: `D:\mtb_mongo\bin\mongod.exe --replSet rs0 --bind_ip 127.0.0.1 --port 27017 --dbpath D:\mtb_mongo\data --logpath D:\mtb_mongo\log\mongod.log --logappend`
2. Check the server's readiness:

   ```powershell
   cd backend
   python -m app.flowmap.preflight
   ```

   Look for **Ready for a real run.** The checks cover:
   - the OpenAI and LlamaParse keys are set;
   - the model is `gpt-6-sol`, with prices;
   - the work folder is writable and lasting, with 12.8 GB free;
   - PyMuPDF and tiktoken load.
3. Optional, for a new protocol: a free dry run.

   ```powershell
   python -m app.flowmap.preflight --pdf <protocol.pdf> --out D:\mtb_tmp2\dry
   ```

   It reads every page from the PDF's own text and prints the estimated cost of the condition list.
4. Make sure the OpenAI account has at least $10 of credit. The 27 November run stopped when the credit ran out.

## 2. Start the local backend

Run `backend\start-backend-local.cmd`. New Add Trial uploads draw a flow map. Existing Kit trials, including S-103,
continue to use their saved Kit schedules.

## 3. Add the trial (sponsor, CRO or PI)

1. In **Add Trial**, upload the protocol PDF.
   - The upload box lists anything that would weaken or stop the run.
   - "Analyse protocol" stays off while something would stop it, for example a missing key.
2. Wait through the four stages:
   - reading every page;
   - listing every condition;
   - drawing the flow map;
   - checking the map.
   For NCT01852942, expect tens of minutes. The screen keeps polling through short connection drops; the run itself
   continues on the server.
3. Review the result:
   - **Flowchart tab:** lanes, steps and rules with their page quotes, and the checker's problems.
   - **Questions tab:** answer what the protocol leaves open. Then press **Redraw the map with N answers**: only the
     correction calls are new.
4. Save:
   - **Approve flow map and save trial** works only when nothing blocks.
   - Otherwise **Save flow map draft**. The draft can be finished later on the trial's flow map screen.

**What to check by hand on the first real map:**
- every quote is on the page it names (the checker confirms quotes exist; a person confirms they mean what the map
  says);
- no "pending" value was filled with a guess;
- the counting rules (months, Day 0/Day 1, working days) are the protocol's own;
- the requirement statuses in `.tmp/flowmap-uploads/<sha>/step1/flowmap/traceability.md` and `report.md`.

## 4. Finish a draft later (sponsor, CRO or PI)

Open the trial's flow map screen (`sponsor/flowmap-review`). Then:
1. answer the questions;
2. press **Redraw the map with N answers**;
3. press **Approve and save**.

A saved draft with nothing blocking is approved with **Approve flow map**.

## 5. Enrol a patient (PI or CRC)

**Add Patient:**
1. Pick the flow-map trial. A draft or blocked map says why patients cannot be enrolled yet.
2. At the schedule step, record only what has already happened (for example the consent date). The schedule the
   server works out appears below.
3. Send the invitation.
4. The patient's account and schedule are created when they accept it.

**Recording what happens** (patient list → the patient → **Record**):
- events and values;
- decisions, answered only by the roles the protocol names;
- visit statuses with actual dates;
- bookings;
- site settings, when the protocol needs them.

Every save is checked against the map and the schedule is worked out again. A wrong entry is corrected, never edited:
pick it, give the reason, record the right values.

**Study-level events** (for example enrolment closure) are recorded once on the trial's flow map screen, under
**Study events**.

**The patient** sees their dated visits in the app. Staff work (reports, checks) and undated items are not shown.

## 6. If something goes wrong

| What you see | What to do |
|---|---|
| "This server cannot draw a flow map yet: …" | Fix what it names, then upload again. Nothing was kept or paid |
| "Listing every condition did not finish (incomplete): … no_credits" | Add credit and upload the same file again: it resumes |
| "The server restarted while this protocol was being read" | Upload the same file again: it resumes |
| "Problems block approval" | Answer the questions they point to and redraw, or save a draft |
| Add Patient: "This trial's flow map is a draft" | Approve it on the trial's flow map screen |
| "Someone else saved this patient's record" | Reload the patient, then record again |

## 7. What is not there yet

- **Reminders and push:** flow-map patients get no visit reminders and no push notifications. Kit patients get none
  either.
- **Moving patients between versions:** a later approval never moves patients already enrolled. There is no "move to
  the latest version" for flow-map patients yet.
- **Rules created at runtime:** the "confirm new rule" button is built, but nothing creates runtime rules in the app
  yet.
- **Browser check:** the new screens have been typechecked and their logic tested. They have not been opened in a
  browser on this machine, which has too little free memory for an Expo web build next to MongoDB.
