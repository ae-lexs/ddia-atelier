# Brief 03: close the DDIA chapter 5 lab

## Context

This brief adds one small piece, the versions that are really running, and then writes what the lab showed. No new timings.

`evolution-lab` is also the pilot for two new pieces, a sources table and a practice card. Don't change `docs/lab-template.md` yet: if they work here, propose the change at the end.

**Rule for every document:** a conclusion points to a source or to a measurement in this lab. If it has neither, mark it "guess" or leave it out. Link to numbers, don't repeat them.

## 1. Who is still on the old version?

`make check-schema` compares schema files. It can't tell whether a version 1 reader is still running. Close that gap (added by Alexis, 2026-12-31):

- **Report:** every reader and writer records its name, the schema version it reads or writes, and the time. One small table in the lab's Postgres is enough. It reports when it starts and then at a fixed interval.
- **Expect:** a committed list of the readers that must report.
- **Check:** `make check-readers` passes only if every reader on the list reported recently and understands the new field. Run it before step 3, the step that closes the way back. Keep it separate from `check-schema`, which needs no running services.
- **Show:** `make versions` prints who runs which version now.

The rule is "every known reader reported the new version", not "nobody reported the old one". A silent reader is a failure, not a pass.

Test four cases, and add the results to `reports/STEPS.md`:

| Case | Must |
|---|---|
| Every listed reader understands the new field | pass |
| One is still on version 1 | fail, and name it |
| One is silent | fail, and name it |
| A version 1 reader runs, but isn't on the list and doesn't report | show what the check says. This is its limit |

No Prometheus or Grafana.

## 2. ADR-001, status Proposed

**Decision to draft:** when a change alters what a stored value means, or its type, never reuse the field. Add a new one, in three steps: teach the readers, write both, stop writing the old field.

It must also answer:

- **When is it fine to skip writing both?** Candidate, for me to accept or change: only when nobody would need to go back to the old readers, or when the records can be created again.
- **Who pays, and for how long?** Include the readers, who convert for as long as old records are kept.
- **What can't be undone?** Rolling back the code doesn't roll back the stored records. The way back closes at the first record with only the new field.
- **When is it safe to take step 3?** When `make check-readers` passes.
- **Residual risks,** at least these two: a reader that isn't on the list and doesn't report is invisible to `make check-readers`; and once the old field is gone, nothing here catches a wrong unit in a new record.

Alternatives considered: A, B and C in one jump, the steps without writing both, and rewriting every stored record.

## 3. `docs/WALKTHROUGH.md`

As the template asks. It must work for somebody who has never seen our conversations. Follow the lab's own story:

1. Encode one trip by hand and look at the bytes.
2. **Break it:** old reader on A, then on B. B is the $34.8 billion report.
3. **See what notices:** run the checks against A, B and C.
4. **Fix it:** the three steps, with the report correct after each one.
5. **Ask who is still on the old version:** leave one reader on version 1, and watch `make check-readers` refuse step 3.
6. **Go back too late:** after step 3, open the records with a version 1 reader.
7. Put everything back.

Use a small set of records so that no step makes the reader wait.

## 4. `docs/sources.md`, linked from "Concepts and readings"

One table: source · read before the lab, or found because of it · status (read, or to read) · the idea · where it shows in this lab, as a link.

- **Read before:** the six readings in brief 01.
- **Found because of it:** only sources this lab really used, such as the Protocol Buffers and `buf` documentation and the TLC data dictionary. Open each one before listing it.
- If an idea from a reading didn't end up in the lab, say so. Brief 02 left out checks against a metric's history, for example.

## 5. The practice card, in "What transfers"

One table with four slots, each marked "built in this lab" or "proposed":

| Slot | Candidate |
|---|---|
| Question | Does this change alter what an existing field means? If so, who still reads it the old way? |
| Measurement | Every service reports which schema version it reads and which it writes (`make versions`) |
| Check | `buf`, golden records in both directions, the rule that compares both fields, and every known reader up to date before the old field goes |
| Game day | Move half the writers, roll back, and check the report. In a test environment first. Say what counts as a pass and when to stop |

The question is mine to rewrite. Below the table: where it applies, and where it breaks down.

**Tried on:** apply the card, on paper, to the credit-line parser in `data-models-lab`. Version 1 of that parser broke 12 Met artworks. Use only the evidence in its ADR-002 and reports. Say which slot would have caught it, and which wouldn't. This is also the start of the chapter 3 fix, so don't change that lab.

## 6. README

Fill the remaining required sections and the root README.

**Stop here,** before committing the ADR as accepted. Show me:

- the four cases of `make check-readers`;
- the ADR's decision and its answer on skipping step 2;
- the card, with the question marked for me to rewrite;
- what the "Tried on" showed;
- anything in this brief that the evidence contradicts.

After I approve: set the ADR to Accepted, run the walkthrough from a clean clone, run `make check-labs`, and push all the local commits.

## Out of scope

- Any other experiment, CI, and the chapter 3 fix itself.
- The practical lecture and its PDF. Claude makes them in the chat once this is pushed.

## Additions, 2026-12-31

1. ADR-001, my decision. This replaces the candidate about skipping step 2:
   - Always write both fields. It is the default, with no exception to decide.
   - The old field is the truth until the check shows that the new one agrees with it. Then the new field becomes the truth, and only after that do we stop writing the old one.
   - If the two fields disagree, it is a bug. Never pick one of the two.

   Keep "without writing both" under Alternatives considered, with the lab's evidence.

2. docs/sources.md, found because of the lab. Status "to read":
   - Protocol Buffers, "Proto Best Practices": https://protobuf.dev/best-practices/dos-donts/
   - Confluent, "Schema Evolution and Compatibility": https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html
   - Danilo Sato, "Parallel Change", 2014: https://martinfowler.com/bliki/ParallelChange.html

   For each one, say what the lab applies and what it doesn't. Note that the Protocol Buffers page has no rule about changing a field's unit, which is variant B.

3. Confirm that step 3's schema reserves the old fields' numbers and names. If it doesn't, add it and run make check-schema again.

Don't add a check against every earlier version. Record in the ADR why not: version 1 readers can't read step 3 records by design, and make check-readers covers the real risk.
