// =====================================================================
// M3. Works connected to this one within two hops, through a shared donor
//     or a shared artist (anonymous excluded): the same counts as
//     q3_two_hops_local.sql (hop 1 = 2,689, hop 2 = 18,739).
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
// Party kinds: person, collection; anonymous constituents excluded.
//
// Written twice:
//   (a) one aggregation pipeline, run by the server;
//   (b) application-side: query hop 1, collect keys, query hop 2.
//
// Why $lookup and not $graphLookup in (a): $graphLookup follows one
//   connectFromField -> connectToField relation, recursively. The edges here
//   are of two kinds (constituents.key and acquisition.party_key) and are
//   filtered per edge (is_anonymous, party_kind), while restrictSearchWithMatch
//   filters documents, not array elements. Each hop is therefore an explicit
//   $lookup on an indexed array field (localField = an array of keys).
//
// PREDICTIONS (fill in BEFORE running)
//   (a) time (ms):                ?
//   (b) time (ms):                ?
//   (b) round trips:              ?
//   documents examined (a / b):   ?
//   counts identical to SQL?      yes / no
//
// RESULT
//   hop1 / hop2 counts:
//   execution time (cold / warm), (a) and (b):
//   documents / keys examined:
//   what surprised me (and: who plans the traversal here?):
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

// Met + Chicago (brief 05b); the Met alone was 2689 / 18739 (reports/EVOLUTION-LEDGER.md, the rerun)
const EXPECTED = { hop1_works: 3247, hop2_new_works: 31979 };
function check(step, got) {
  if (got.hop1_works !== EXPECTED.hop1_works || got.hop2_new_works !== EXPECTED.hop2_new_works) {
    print(`MISMATCH ${step}: ${JSON.stringify(got)} vs Postgres ${JSON.stringify(EXPECTED)}`);
    quit(1);
  }
}

for (const run of PASSES) {
  // --- query (a) ---
  const keysOf = (arr) => ({   // the edges of a list of documents, as two key arrays
    c: { $setUnion: [{ $reduce: { input: arr, initialValue: [],
         in: { $concatArrays: ["$$value", { $map: {
           input: { $filter: { input: "$$this.constituents", as: "c", cond: { $not: ["$$c.is_anonymous"] } } },
           as: "c", in: "$$c.key" } }] } } }] },
    p: { $setUnion: [{ $reduce: { input: arr, initialValue: [],
         in: { $concatArrays: ["$$value", { $map: {
           input: { $filter: { input: "$$this.acquisition", as: "a", cond: { $in: ["$$a.party_kind", ["person", "collection"]] } } },
           as: "a", in: "$$a.party_key" } }] } } }] },
  });
  const pipeline = [
    { $match: { "source.id": "met", "source.object_id": "45434" } },
    { $project: { anchor: "$_id", e0: keysOf([{ constituents: "$constituents", acquisition: "$acquisition" }]) } },
    { $lookup: { from: "artworks", localField: "e0.c", foreignField: "constituents.key",
                 pipeline: [{ $project: { constituents: 1, acquisition: 1 } }], as: "h1c" } },
    { $lookup: { from: "artworks", localField: "e0.p", foreignField: "acquisition.party_key",
                 pipeline: [{ $project: { constituents: 1, acquisition: 1 } }], as: "h1p" } },
    { $project: { anchor: 1, hop1: { $setUnion: ["$h1c", "$h1p"] } } },
    { $project: { anchor: 1, hop1ids: "$hop1._id", e1: keysOf("$hop1") } },
    { $lookup: { from: "artworks", localField: "e1.c", foreignField: "constituents.key",
                 pipeline: [{ $project: { _id: 1 } }], as: "h2c" } },
    { $lookup: { from: "artworks", localField: "e1.p", foreignField: "acquisition.party_key",
                 pipeline: [{ $project: { _id: 1 } }], as: "h2p" } },
    { $project: { _id: 0,
        hop1_works: { $size: { $setDifference: ["$hop1ids", ["$anchor"]] } },
        hop2_new_works: { $size: { $setDifference: [{ $setUnion: ["$h2c._id", "$h2p._id"] }, "$hop1ids"] } },
        hop1_entities: { $add: [{ $size: "$e1.c" }, { $size: "$e1.p" }] } } },
  ];
  const exA = db.artworks.explain("executionStats").aggregate(pipeline);
  const [[a], msA] = timed(() => db.artworks.aggregate(pipeline).toArray());
  // --- end query (a) ---
  report("m3a one pipeline ($lookup)", run, exA, msA, a);
  check("m3a", a);

  // --- query (b) ---
  const [b, msB] = timed(() => {
    const edges = (docs) => {
      const c = new Set(), p = new Set();
      for (const d of docs) {
        for (const x of d.constituents) if (!x.is_anonymous) c.add(x.key);
        for (const x of d.acquisition) if (["person", "collection"].includes(x.party_kind)) p.add(x.party_key);
      }
      return { c: [...c], p: [...p] };
    };
    const byEdges = (e) => ({ $or: [{ "constituents.key": { $in: e.c } }, { "acquisition.party_key": { $in: e.p } }] });
    const anchor = db.artworks.findOne({ "source.id": "met", "source.object_id": "45434" }, { constituents: 1, acquisition: 1 });
    const hop1 = db.artworks.find(byEdges(edges([anchor])), { constituents: 1, acquisition: 1 }).toArray();
    const hop1ids = new Set(hop1.map(d => d._id));
    const e1 = edges(hop1);
    const hop2 = db.artworks.find(byEdges(e1), { _id: 1 }).toArray();
    return { hop1_works: hop1ids.size - (hop1ids.has(anchor._id) ? 1 : 0),
             hop2_new_works: hop2.filter(d => !hop1ids.has(d._id)).length,
             hop1_entities: e1.c.length + e1.p.length,
             _queries: { e0: edges([anchor]), e1 } };
  });
  // --- end query (b) ---
  // explain each of (b)'s three finds and add them up
  const anchorB = db.artworks.findOne({ "source.id": "met", "source.object_id": "45434" });
  const byEdgesX = (e) => ({ $or: [{ "constituents.key": { $in: e.c } }, { "acquisition.party_key": { $in: e.p } }] });
  const parts = [
    db.artworks.find({ "source.id": "met", "source.object_id": "45434" }).limit(1).explain("executionStats"),
    db.artworks.find(byEdgesX(b._queries.e0), { constituents: 1, acquisition: 1 }).explain("executionStats"),
    db.artworks.find(byEdgesX(b._queries.e1), { _id: 1 }).explain("executionStats"),
  ].map(stats);
  const exB = { executionTimeMillis: parts.reduce((s, x) => s + x.executionTimeMillis, 0),
                totalDocsExamined: parts.reduce((s, x) => s + x.totalDocsExamined, 0),
                totalKeysExamined: parts.reduce((s, x) => s + x.totalKeysExamined, 0) };
  const [edges0, edges1] = [b._queries.e0, b._queries.e1];
  delete b._queries;
  report("m3b application-side (3 queries)", run, { executionStats: exB }, msB, b);
  check("m3b", b);
  // m3b's three finds, with the keys this pass computed between them (the replay
  // times the round trips, not the client-side set work in between)
  if (SPEC) { spec("m3a one pipeline ($lookup)", [op("artworks", "aggregate", [pipeline])]);
              spec("m3b application-side (3 queries)", [
                op("artworks", "find_one", [{ "source.id": "met", "source.object_id": "45434" }, { constituents: 1, acquisition: 1 }]),
                op("artworks", "find", [byEdgesX(edges0), { constituents: 1, acquisition: 1 }]),
                op("artworks", "find", [byEdgesX(edges1), { _id: 1 }])]); quit(0); }
}
