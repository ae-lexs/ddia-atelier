// =====================================================================
// M2. Works that came from the same donor as this one
//     (mongo version of q2_same_donor.sql, Q2b)
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
// Party kinds: person, collection (the same DECISION as the SQL)
//
// PREDICTIONS (fill in BEFORE running)
//   stages:               ?
//   works returned:       ?
//   time (ms):            ?
//   hardest part:         ?
//
// RESULT
//   works returned (by party):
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
  const anchor = db.artworks.findOne({ "source.id": "met", "source.object_id": "45434" }, { acquisition: 1 });
  const keys = anchor.acquisition
    .filter(a => ["person", "collection"].includes(a.party_kind))   // <- the DECISION
    .map(a => a.party_key);
  const pipeline = [
    { $match: { "acquisition.party_key": { $in: keys }, _id: { $ne: anchor._id } } },
    { $unwind: "$acquisition" },
    { $match: { "acquisition.party_key": { $in: keys } } },
    { $group: { _id: { party: "$acquisition.party", kind: "$acquisition.party_kind", work: "$_id" } } },
    { $group: { _id: { party: "$_id.party", kind: "$_id.kind" }, works: { $sum: 1 } } },
    { $sort: { works: -1, "_id.party": 1 } },
  ];
  const ex = db.artworks.explain("executionStats").aggregate(pipeline);
  const [rows, ms] = timed(() => db.artworks.aggregate(pipeline).toArray());
  // --- end query ---
  report("m2 works per shared party", run, ex, ms, rows.map(r => ({ party: r._id.party, kind: r._id.kind, works: r.works })));
  if (SPEC) { spec("m2 works per shared party", [op("artworks", "aggregate", [pipeline])]); quit(0); }
}
