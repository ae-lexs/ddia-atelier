// =====================================================================
// M4. How many works per period (and per culture)
//     (mongo version of q4_per_period.sql: Q4a coverage, Q4b top 30,
//     Q4c Edo spellings, Q4d works per century)
// No anchor: an aggregate over the whole Met collection.
//
// PREDICTIONS (fill in BEFORE running)
//   stages:                         ?
//   % of works with a period:       ?
//   distinct period values:         ?
//   time (ms):                      ?
//   same 71 Edo spellings as Postgres? yes / no
//
// RESULT
//   coverage / distinct values:
//   execution time (cold / warm):
//   documents / keys examined:
//   what surprised me:
// =====================================================================
// --- timing harness (not counted as query code) ---------------------
// stats(explain): totalDocsExamined / totalKeysExamined summed over the
// explain tree (a $lookup stage reports its own totals, as 64-bit Longs, next
// to the cursor's). executionTimeMillis: for a find, the plan's own value; for
// an aggregation, the largest of the cursor's executionTimeMillis and each
// top-level stage's executionTimeMillisEstimate (estimates are cumulative).
const num = (v) => typeof v === "number" ? v : v == null ? null
  : typeof v.toNumber === "function" ? v.toNumber() : ("low" in v ? v.low + v.high * 2 ** 32 : Number(v));
function stats(ex) {
  let ms = null, docs = 0, keys = 0;
  (function walk(o) {
    if (!o || typeof o !== "object") return;
    if (ms === null && o.executionTimeMillis != null) ms = num(o.executionTimeMillis);
    if (o.totalDocsExamined != null) docs += num(o.totalDocsExamined);
    if (o.totalKeysExamined != null) keys += num(o.totalKeysExamined);
    for (const v of Object.values(o)) if (v && typeof v === "object" && !("low" in v)) walk(v);
  })(ex);
  if (Array.isArray(ex.stages)) for (const s of ex.stages) if (s.executionTimeMillisEstimate != null) ms = Math.max(ms ?? 0, num(s.executionTimeMillisEstimate));
  return { executionTimeMillis: ms, totalDocsExamined: docs, totalKeysExamined: keys };
}
// One line per measurement, parsed into reports/PROJECTION-mongo.md.
function report(step, run, ex, wallMs, result) {
  print("RESULT " + JSON.stringify({ step, run, wall_ms: Math.round(wallMs * 10) / 10, ...stats(ex), result }));
}
function timed(fn) { const t = performance.now(); const out = fn(); return [out, performance.now() - t]; }
// The protocol: 1 cold pass (the first after a restart), then 10 warm ones. In each
// pass the explain runs first, so the cold executionTimeMillis is a cold execution.
const PASSES = ["cold", ...Array(10).fill("warm")];
// LAB_SPEC=1 (scripts/run-protocol.sh): after one pass, print each measured step's
// operations as Extended JSON and stop. tools/lab/protocol.py replays them with
// pymongo, so the timing harness is the same for all three stores.
const SPEC = process.env.LAB_SPEC === "1";
const op = (coll, name, args, kw = {}) => ({ coll, op: name, args, kw });
const spec = (step, ops) => print("SPEC " + EJSON.stringify({ step, ops }, { relaxed: false }));
// ---------------------------------------------------------------------

for (const run of PASSES) {
  // --- query ---
  const met = { $match: { "source.id": "met" } };
  const m4a = [met, { $group: { _id: null, works: { $sum: 1 },
      with_period: { $sum: { $cond: [{ $eq: [{ $ifNull: ["$period", null] }, null] }, 0, 1] } },
      periods: { $addToSet: "$period" },
      with_culture: { $sum: { $cond: [{ $eq: [{ $ifNull: ["$culture", null] }, null] }, 0, 1] } },
      cultures: { $addToSet: "$culture" } } },
    { $project: { _id: 0, works: 1, with_period: 1, with_culture: 1,
      pct_period: { $round: [{ $multiply: [100, { $divide: ["$with_period", "$works"] }] }, 2] },
      distinct_periods: { $size: { $setDifference: ["$periods", [null]] } },
      distinct_cultures: { $size: { $setDifference: ["$cultures", [null]] } } } }];
  const m4b = [met, { $match: { period: { $ne: null } } },
    { $group: { _id: "$period", works: { $sum: 1 } } }, { $sort: { works: -1 } }, { $limit: 30 }];
  const m4c = [met, { $match: { period: { $regex: "edo", $options: "i" } } },
    { $group: { _id: "$period", works: { $sum: 1 } } }, { $sort: { works: -1 } }];
  const m4d = [met, { $match: { "date.begin": { $ne: null } } },
    { $group: { _id: { $multiply: [{ $floor: { $divide: ["$date.begin", 100] } }, 100] }, works: { $sum: 1 } } },
    { $sort: { _id: 1 } }];
  // --- end query ---
  for (const [step, p] of [["m4a coverage", m4a], ["m4b top 30 periods", m4b], ["m4c Edo spellings", m4c], ["m4d works per century", m4d]]) {
    const ex = db.artworks.explain("executionStats").aggregate(p);
    const [rows, ms] = timed(() => db.artworks.aggregate(p).toArray());
    report(step, run, ex, ms, step === "m4a coverage" ? rows[0] : { rows: rows.length, first: rows[0] });
    if (SPEC) spec(step, [op("artworks", "aggregate", [p])]);
  }
  if (SPEC) quit(0);
}
