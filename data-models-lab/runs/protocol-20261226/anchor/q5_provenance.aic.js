// =====================================================================
// M5. The chain of owners of one artwork (provenance)
//     (mongo version of q5_provenance.sql)
// PHASE 2: the Met has no provenance field and core.provenance_event is
// empty, so the projection has no `provenance` array: this reports 0 Met
// works with provenance today. In phase 2, switch the anchor to a
// Chicago work.
// Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
//
// PREDICTIONS (fill in BEFORE running, for phase 2)
//   stages:                                 ?
//   chain length for a typical painting:    ?
//   % of owners resolved to a party:        ?
//
// RESULT
//   Met (today):
//   Chicago (phase 2):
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
  // M5a. Provenance chain of the anchor, in order
  const anchorFilter = { "source.id": "aic", "source.object_id": "111442" };
  const m5a = [{ $match: anchorFilter }, { $unwind: "$provenance" },
               { $replaceRoot: { newRoot: "$provenance" } }, { $sort: { seq: 1 } }];
  // M5b. How much provenance exists at all, per source?
  const m5b = [{ $group: { _id: "$source.id",
                           works_with_provenance: { $sum: { $cond: [{ $gt: [{ $size: { $ifNull: ["$provenance", []] } }, 0] }, 1, 0] } } } },
               { $sort: { _id: 1 } }];
  // --- end query ---
  const exA = db.artworks.explain("executionStats").aggregate(m5a);
  const [chain, msA] = timed(() => db.artworks.aggregate(m5a).toArray());
  report("m5a provenance chain of the anchor", run, exA, msA, { rows: chain.length });
  const exB = db.artworks.explain("executionStats").aggregate(m5b);
  const [perSource, msB] = timed(() => db.artworks.aggregate(m5b).toArray());
  report("m5b works with provenance per source", run, exB, msB,
         perSource.map(r => ({ source_id: r._id, works_with_provenance: r.works_with_provenance })));
  if (SPEC) { spec("m5a provenance chain of the anchor", [op("artworks", "aggregate", [m5a])]);
              spec("m5b works with provenance per source", [op("artworks", "aggregate", [m5b])]); quit(0); }
}
