# What "just add an index" costs

An index on a column that changes often makes every update to the table more expensive, not only the updates that need that index. The extra bytes go through the write-ahead log (WAL), so they also reach the replicas that replay it, the backups that archive it and any change-data-capture reader that scans it.

**In a design review:** before indexing a column that churns on a busy table (`status`, `updated_at`), ask who pays. The alternatives are to keep the changing fields in their own table, or to append events instead of updating.

The rest of this page is the mechanism. When a trip ends, one `UPDATE` fills in its drop-off, distance, fare and payment. Postgres never changes the old row in place: it writes a new version of it. What varies is whether the indexes have to be told.

## The rule

A **heap-only tuple (HOT)** is a new row version that lives only in the table (the heap), with no new index entry. It needs both conditions:

```mermaid
flowchart TD
    U["A trip ends: UPDATE core.trips"] --> C1{"Does it change a column<br/>that any index refers to?"}
    C1 -- "yes" --> COLD["Not HOT<br/>new version in the heap, plus a new entry<br/>in every index that covers the row"]
    C1 -- "no" --> C2{"Does the new version fit<br/>on the same 8 KiB page?"}
    C2 -- "no" --> COLD
    C2 -- "yes" --> HOT["HOT<br/>new version in the heap only"]
```

- "Refers to" includes key columns, `INCLUDE` columns and the condition of a partial index. BRIN indexes are the exception.
- `fillfactor` sets how full inserts may leave a page. The free space left is what the second condition depends on.

## The same trip, updated both ways

**HOT:** the index still points at the old position, and the old version leads to the new one.

```mermaid
flowchart LR
    subgraph I1["Primary key"]
        A1["trip 42"]
    end
    subgraph P1["Heap page 7"]
        V1["v1: in progress<br/>(dead)"] -- "chain" --> V2["v2: ended"]
    end
    A1 --> V1
```

**Not HOT, with a dispatcher index `(pickup_zone) WHERE dropoff_at IS NULL`:** filling in the drop-off changes a column in the index's condition, so the primary key pays for an index it has nothing to do with.

```mermaid
flowchart LR
    subgraph I2["Primary key"]
        B1["trip 42, old entry<br/>(dead)"]
        B2["trip 42, new entry"]
    end
    subgraph D2["Dispatcher index"]
        E1["trip 42, old entry<br/>(dead, no replacement)"]
    end
    subgraph P2["Heap"]
        W1["v1: in progress<br/>(dead)"]
        W2["v2: ended"]
    end
    B1 --> W1
    E1 --> W1
    B2 --> W2
```

The dispatcher index itself gets no new entry, because an ended trip no longer matches its condition.

## Who pays, and when

| | HOT | Not HOT |
|---|---|---|
| **The write, now** | one new row version | one new row version, plus one entry in each index that still covers the row |
| **Later** | a page prune, done by a query that reads the page | `VACUUM`, which must also clean every index |

## How the lab measures it

- **HOT share:** `n_tup_hot_upd / n_tup_upd` from `pg_stat_user_tables`, as the difference over a run.
- **Why an update wasn't HOT:** `n_tup_newpage_upd` counts the versions that went to another page. The remaining non-HOT updates stayed on the page and failed the first condition.
- **Cost:** WAL bytes per trip end, and dead tuples.

The two conditions have to be measured apart. With one index configuration and one fillfactor, a low HOT share doesn't say which condition failed:

| | Default fillfactor (100) | Lower fillfactor |
|---|---|---|
| **Primary key only** | the baseline | isolates page space |
| **Plus the dispatcher index** | both conditions at work | isolates the index |

## References

- PostgreSQL documentation, "Heap-Only Tuples (HOT)". <https://www.postgresql.org/docs/19/storage-hot.html>
- Hironobu Suzuki, *The Internals of PostgreSQL*, §7.1. <https://www.interdb.jp/pg/pgsql07/01.html>
- PostgreSQL source, `src/backend/access/heap/README.HOT`.
