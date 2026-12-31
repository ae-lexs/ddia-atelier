# Walk through the change by hand

A taxi trip's money is stored as dollars, `49.81`, and has to become whole cents, `4981`. You'll store nine real trips, break the money report in two ways without a single error, and then make the same change safely.

About 20 minutes. It needs Docker and `make`, and no download.

**What it changes:** only the walkthrough's own table of nine trips and the services' version reports, both emptied in steps 0 and 7. It starts up to three small reader containers and stops them. If you loaded the lab's 11 million records, they stay as they are.

**The words used here:**

- **Record:** one stored trip, as bytes. **Schema:** the file that says which number stands for which field.
- **Writer, reader:** the programs that store records and read them. The reader here is a money report.
- **Version 1:** the money in dollars. The new versions hold it in cents.

```mermaid
flowchart LR
    W1["Writer, version 1<br/>dollars"] --> S[("Stored records<br/>never rewritten")]
    W2["Writer, new version<br/>cents"] --> S
    S --> R1["Reader, version 1"]
    S --> R2["Reader, new version"]
```

During a release all four run at once. Each reader meets both kinds of record.

## 0. Start clean

From `evolution-lab/`:

```sh
make up
make try-reset
```

## 1. One trip, byte by byte

```sh
make try-bytes WRITER=v1
```

**Look for** what is *not* in the bytes: no field names, and no unit. Each field is a number and a *wire type*, which only says how to find where the value ends. `09` is field 1 with wire type 1: eight bytes follow. That those eight bytes are called `total_amount`, and that it means dollars, is known only to whoever holds the schema.

## 2. Break it

Three ways to put cents in the record: **A** keeps the field and changes its type, **B** keeps both and changes only the unit, and **C** adds a new field. Here is A, then the version 1 report over it:

```sh
make try-bytes WRITER=a
make try-write WRITER=a
make try-read READER=v1
```

**Look for** `08` where `09` was: the same field, another wire type. The old reader expects eight bytes there, so it treats the field as one it doesn't know, and skips it. Every amount is "not recorded", the total is $0.00, and no error is raised.

Now B:

```sh
make try-bytes WRITER=b
make try-write WRITER=b
make try-read READER=v1
```

**Look for** the same tags as version 1, `09`, `11` and `19`, with another number inside. The report is 100 times too high. Over the lab's three months, this is a report of $34.8 billion ([`DIRECT-CHANGE.md`](../reports/DIRECT-CHANGE.md), section 2).
**Who pays:** whoever trusts the report. The programs all look healthy.

## 3. See what notices

`make check-schema` looks at a change before it ships. Each of these three ends in `FAIL` and a `make` error, which is the point:

```sh
make check-schema CANDIDATE=a
make check-schema CANDIDATE=b
make check-schema CANDIDATE=c
```

It has three parts. **schema** compares the two schema files, with a tool called `buf`. **golden** reads a few stored records whose correct values are known, in both directions. **both forms agree** compares old and new money where a record carries both.

**Look for** the `schema` line under B: `pass`. The fields and types didn't change, so there is nothing for it to see. Only the golden records catch B.

## 4. Fix it: three steps

**Before the steps,** three trips are stored in the old form:

```sh
make try-reset
make try-write WRITER=v1 TRIPS=1-3
```

**Step 1, teach the readers.** The new reader is called `both`: it takes the new field if it's there, and converts the old one if it isn't.

```sh
make try-read READER=both
```

**Step 2, write both.** The next three trips carry dollars and cents:

```sh
make try-bytes WRITER=both
make try-write WRITER=both TRIPS=4-6
make try-read READER=both
make try-read READER=v1
```

**Look for** `0 of 6 records read wrongly` from **both** readers. You can still go back to version 1 here.
If the two amounts in a record ever disagree, it's a bug: don't pick one. The last line of `make check-schema` compares them, on known records.
**Who pays:** the store, for the money twice in each record; and the taught reader, which converts the old records for as long as they are kept ([`STEPS.md`](../reports/STEPS.md), section 4).

Step 3 is to stop writing the old field. Before that, there is a question to ask.

## 5. Who is still on the old version?

Start two reports that keep running. One was upgraded and the other was forgotten on version 1:

```sh
make start-reader NAME=finance-report SCHEMA=both
make start-reader NAME=surcharge-report SCHEMA=v1
make versions
make check-readers
```

**Look for** `FAIL  surcharge-report: still on v1`. Both reports are correct at this moment, and nothing else would tell you that one of them is about to break. The readers that must answer are listed in [`service/readers.json`](../service/readers.json).

Upgrade it, and ask again. The old copy's last report has to be 15 seconds old before it stops counting:

```sh
make start-reader NAME=surcharge-report SCHEMA=both
sleep 15
make check-readers
```

Now start a version 1 reader that nobody listed and that doesn't report:

```sh
make start-reader NAME=forgotten-report SCHEMA=v1 REPORT=off
make check-readers
```

**Look for** `pass`. This is the check's limit: it can only speak for the readers somebody wrote down.

## 6. Go back too late

The check passed, so take **step 3**. The last three trips carry only cents:

```sh
make try-write WRITER=new TRIPS=7-9
make try-read READER=both
```

The taught reader is right about all nine. Now go back to version 1, as if the new reader had a bug:

```sh
make try-read READER=v1
sleep 5
docker logs --tail 1 evolution-lab-reader-forgotten-report
```

**Look for** the last three trips, "not recorded", and a total that is wrong with no error. The forgotten report says the same thing: 3 records wrong.

Roll the writer back too. It writes both fields again:

```sh
make try-write WRITER=both TRIPS=4-6
make try-read READER=v1
```

**Look for** the same three wrong trips. Rolling back a program doesn't roll back what it stored. The way back closed at the first record with only the new field.
**Who pays:** whoever has to go back. Writing both fields for a while is what keeps that possible.

The decision that came out of this is [ADR-001](../adr/ADR-001-new-field-in-three-steps.md).

## 7. Put everything back

```sh
make stop-reader NAME=forgotten-report
make stop-reader NAME=surcharge-report
make stop-reader NAME=finance-report
make try-reset
make down
```

`make down` stops Postgres and keeps its data.

## References

- Protocol Buffers, encoding: tags, wire types and varints. <https://protobuf.dev/programming-guides/encoding/>
- Buf, breaking change detection. <https://buf.build/docs/breaking/>
- The other sources, and where each one shows in the lab: [`sources.md`](sources.md).

## Changelog

- **2026-12-31**: Created.
