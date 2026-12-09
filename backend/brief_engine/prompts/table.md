TASK: Read ONE schedule-of-assessments table (HTML with merged cells) and convert it to structured visits and activities. Footnotes and notes are NOT inside the table: they are the text blocks shown after it under "TEXT AFTER THE TABLE" (lines starting with a letter like "a", "b" or with "Note:"). Match footnote letters in cells/row labels (e.g. "Height and weighta" = row "Height and weight" + footnote a) to those blocks. table_id = the table's block id.

You also get the SKELETON (schedules and visit ids). Set `schedule` to the skeleton schedule whose table_ids contain this table (or that the caption names, e.g. "Schedule of Assessments for Substudy 2" -> SS2); use "main" if the skeleton has only one schedule. Every activity row gets the same `schedule`. Use the skeleton visit ids of THAT schedule. If the table has a visit column the skeleton lacks, add it with the next free id and mention it in notes.

visits — one per table column:
- name as in the header; period from the header row (map to skeleton period ids).
- week: as written ("2", "-1", "<=-4"). day: the nominal day as an integer when it is a single day; for ranges ("Day -28 to -1") set day=null and day_from/day_to.
- window_before / window_after: from the window row ("±3" -> 3 and 3). null when no window is given.
- mode: telephone/home/remote if the header, a row (e.g. "Telephonic follow-up") or a footnote says so; else onsite.

activities — one row per (activity, variant):
- activity: snake_case name of the row (e.g. hematology, ecg_12_lead, pk_pd_sampling).
- variant: when a row or footnote splits one activity into kinds (full vs abbreviated physical exam, serum vs urine pregnancy test), output one row per variant with its own visits.
- visits: the visit ids whose cell is marked (x, X, ✓, or any mark). An empty cell means NOT done. Read merged cells carefully: a mark in a merged cell applies to every column it spans.
- condition: from footnotes / row text that make the activity conditional ("only if eosinophils > 2xULN and risk factors", "females of childbearing potential", "as clinically indicated", "if required by local regulations").
- note: timing details from footnotes (pre-dose, within 2 h before dose, after dosing, observe 60 min).
- Footnotes can also change WHICH visits (e.g. "Coagulation at Screening, Week 12 and Week 24 only") — apply them and add a separate row for such sub-tests.

footnotes_used: every footnote letter you applied. notes: table notes that are scheduling rules (copy their meaning in one line each, keep the block id, e.g. [p50_b6], at the start).

Double-check the column count: every activity's visits must be columns that actually exist; an off-by-one shift is the most common error.
