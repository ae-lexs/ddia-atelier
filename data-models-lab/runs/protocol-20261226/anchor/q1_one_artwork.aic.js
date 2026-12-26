// =====================================================================
// M1. Everything about one artwork (mongo version of q1_one_artwork.sql)
// Definition: the anchor as one document: its own fields plus embedded
//   constituents (with role), terms, acquisition parties, and places (paths).
// Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
//
// PREDICTIONS (fill in BEFORE running)
//   documents examined:                   ?
//   time (ms):                            ?
//   hardest part to write:                ?
//
// RESULT
//   documents / keys examined:
//   execution time (cold / warm):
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
  const filter = { "source.id": "aic", "source.object_id": "111442" };
  const ex = db.artworks.find(filter).limit(1).explain("executionStats");
  const [doc, ms] = timed(() => db.artworks.findOne(filter));
  // --- end query ---
  report("m1 one document", run, ex, ms, { found: doc ? 1 : 0, bson_bytes: doc ? bsonsize(doc) : 0 });
  if (run === "cold") printjson(doc);   // the document, once
  if (SPEC) { spec("m1 one document", [op("artworks", "find_one", [filter])]); quit(0); }
}
