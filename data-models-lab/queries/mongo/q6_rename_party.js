// =====================================================================
// M6. Write amplification: one fact changed, every copy rewritten.
//   Postgres side: queries/postgres/q6_rename_party.sql. Both are reverted at the end.
//
//   (a) Attribute change: rename "Mrs. H. O. Havemeyer" to
//       "Louisine Waldron Havemeyer" in `parties` and in every embedded
//       copy in `artworks.acquisition`.
//   (b) Identity merge: "Louisine W. Havemeyer" (1 work) is merged into
//       "Mrs. H. O. Havemeyer" (2,210 works). The larger party's key
//       survives and is renamed "Louisine W. Havemeyer"; the smaller party
//       is removed. In Mongo the survivor's new name is copied into every
//       artwork that cites either party.
//   (b') The other direction, timed as Postgres times it: the smaller
//       party's key survives, so all 2,210 artworks citing the larger one
//       are rewritten. Reverted by hand: a standalone server has no
//       transaction to roll back.
//
//   Why the merge exists: renaming straight to "Louisine W. Havemeyer" is
//   refused by Postgres (UNIQUE (name, party_kind): that person already
//   exists). `parties` has no unique index, so Mongo would accept the
//   duplicate.
//
// PREDICTIONS (fill in BEFORE running)
//   (a) documents matched / modified:   ?
//   (a) time (ms):                      ?
//   (b) documents matched / modified:   ?
//   (b) time (ms):                      ?
//   atomic across documents?            yes / no
//
// RESULT
//   (a) matched / modified, time (cold / warm):
//   (b) matched / modified, time (cold / warm):
//   atomicity:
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

const OLD = "Mrs. H. O. Havemeyer", SMALL = "Louisine W. Havemeyer", RENAMED = "Louisine Waldron Havemeyer";
const big = db.parties.findOne({ name: OLD, party_kind: "person" });
const small = db.parties.findOne({ name: SMALL, party_kind: "person" });
if (!big || !small || db.parties.countDocuments({ name: RENAMED }) > 0) {
  print("parties not in their starting state: was an earlier run interrupted before its revert?"); quit(1);
}
const state = () => ({
  parties_old: db.parties.countDocuments({ name: OLD }), parties_small: db.parties.countDocuments({ name: SMALL }),
  artworks_old: db.artworks.countDocuments({ "acquisition.party": OLD }),
  artworks_small: db.artworks.countDocuments({ "acquisition.party": SMALL }),
  artworks_small_key: db.artworks.countDocuments({ "acquisition.party_key": small._id }),
  artworks_renamed: db.artworks.countDocuments({ "acquisition.party": RENAMED }) });
const before = state();
// The explain command plans and runs the update in executionStats mode
// without writing; nWouldModify is what the write would change.
function explainUpdate(q, u, arrayFilters) {
  return db.runCommand({ explain: { update: "artworks", updates: [{ q, u, multi: true, arrayFilters }] },
                         verbosity: "executionStats" });
}
const counts = (r) => ({ matched: r.matchedCount, modified: r.modifiedCount });
// nWouldModify sits on the UPDATE stage, somewhere inside executionStages
function wouldModify(ex) {
  for (let n = ex.executionStats.executionStages; n; n = n.inputStage) if (n.nWouldModify != null) return n.nWouldModify;
  return null;
}

// --- query (a) ---
function rename(from, to) {
  const p = db.parties.updateOne({ _id: big._id }, { $set: { name: to } });
  const a = db.artworks.updateMany({ "acquisition.party_key": big._id }, { $set: { "acquisition.$[x].party": to } },
                                   { arrayFilters: [{ "x.party_key": big._id }] });
  return { parties: counts(p), artworks: counts(a) };
}
// --- end query (a) ---

// --- query (b) ---
const keys = [big._id, small._id];
function merge() {
  const d = db.parties.deleteOne({ _id: small._id });
  const p = db.parties.updateOne({ _id: big._id }, { $set: { name: SMALL } });
  const a = db.artworks.updateMany({ "acquisition.party_key": { $in: keys } },
    { $set: { "acquisition.$[x].party_key": big._id, "acquisition.$[x].party": SMALL } },
    { arrayFilters: [{ "x.party_key": { $in: keys } }] });
  return { parties_removed: d.deletedCount, parties: counts(p), artworks: counts(a) };
}
// --- end query (b) ---

// --- query (b') ---
function mergeKeepSmall() {
  const d = db.parties.deleteOne({ _id: big._id });
  const a = db.artworks.updateMany({ "acquisition.party_key": big._id },
    { $set: { "acquisition.$[x].party_key": small._id, "acquisition.$[x].party": SMALL } },
    { arrayFilters: [{ "x.party_key": big._id }] });
  return { parties_removed: d.deletedCount, artworks: counts(a) };
}
// --- end query (b') ---

for (const run of PASSES) {
  const exA = explainUpdate({ "acquisition.party_key": big._id },
    { $set: { "acquisition.$[x].party": RENAMED } }, [{ "x.party_key": big._id }]);
  const [ra, msA] = timed(() => rename(OLD, RENAMED));
  report("m6a rename", run, exA, msA,
         { ...ra, nWouldModify: wouldModify(exA), embedded_copies_renamed: state().artworks_renamed });
  const [rb, msRb] = timed(() => rename(RENAMED, OLD));
  report("m6a revert", run, {}, msRb, rb);   // not explained: the explain above is of the forward update

  // what the merge erases, kept to revert it
  const moved = db.artworks.find({ "acquisition.party_key": small._id }, { acquisition: 1 }).toArray()
    .flatMap(d => d.acquisition.filter(x => x.party_key === small._id).map(x => ({ _id: d._id, seq: x.seq })));
  const exB = explainUpdate({ "acquisition.party_key": { $in: keys } },
    { $set: { "acquisition.$[x].party_key": big._id, "acquisition.$[x].party": SMALL } },
    [{ "x.party_key": { $in: keys } }]);
  const [rm, msM] = timed(() => merge());
  report("m6b merge", run, exB, msM,
         { ...rm, nWouldModify: wouldModify(exB), moved_elements: moved.length, after: state() });
  const [rv, msV] = timed(() => {
    db.parties.insertOne(small);
    db.parties.updateOne({ _id: big._id }, { $set: { name: OLD } });
    for (const m of moved) db.artworks.updateOne({ _id: m._id }, { $set: { "acquisition.$[x].party_key": small._id } },
                                                 { arrayFilters: [{ "x.seq": m.seq }] });
    return counts(db.artworks.updateMany({ "acquisition.party_key": big._id }, { $set: { "acquisition.$[x].party": OLD } },
                                         { arrayFilters: [{ "x.party_key": big._id }] }));
  });
  report("m6b revert", run, {}, msV, { artworks: rv });

  const exB2 = explainUpdate({ "acquisition.party_key": big._id },
    { $set: { "acquisition.$[x].party_key": small._id, "acquisition.$[x].party": SMALL } }, [{ "x.party_key": big._id }]);
  const [rm2, msM2] = timed(() => mergeKeepSmall());
  report("m6b' merge, keeping the smaller", run, exB2, msM2, { ...rm2, nWouldModify: wouldModify(exB2) });
  const revertSmall = () => [op("parties", "insert_one", [big]),
    op("artworks", "update_many", [{ "acquisition.party_key": small._id },
       { $set: { "acquisition.$[x].party_key": big._id, "acquisition.$[x].party": OLD } }],
       { array_filters: [{ "x.party_key": small._id }] }),
    ...moved.map(m => op("artworks", "update_one", [{ _id: m._id },
       { $set: { "acquisition.$[x].party_key": small._id, "acquisition.$[x].party": SMALL } }],
       { array_filters: [{ "x.seq": m.seq }] }))];
  const [, msV2] = timed(() => {   // the same operations the protocol replays
    for (const o of revertSmall()) {
      const [q, u] = o.args;
      if (o.op === "insert_one") db.parties.insertOne(q);
      else if (o.op === "update_many") db.artworks.updateMany(q, u, { arrayFilters: o.kw.array_filters });
      else db.artworks.updateOne(q, u, { arrayFilters: o.kw.array_filters });
    }
  });
  report("m6b' revert", run, {}, msV2, { after: state() });
  if (SPEC) {
    const renameOps = (to) => [op("parties", "update_one", [{ _id: big._id }, { $set: { name: to } }]),
      op("artworks", "update_many", [{ "acquisition.party_key": big._id }, { $set: { "acquisition.$[x].party": to } }],
         { array_filters: [{ "x.party_key": big._id }] })];
    spec("m6a rename", renameOps(RENAMED));
    spec("m6a revert", renameOps(OLD));
    spec("m6b merge", [op("parties", "delete_one", [{ _id: small._id }]),
      op("parties", "update_one", [{ _id: big._id }, { $set: { name: SMALL } }]),
      op("artworks", "update_many", [{ "acquisition.party_key": { $in: keys } },
         { $set: { "acquisition.$[x].party_key": big._id, "acquisition.$[x].party": SMALL } }],
         { array_filters: [{ "x.party_key": { $in: keys } }] })]);
    spec("m6b revert", [op("parties", "insert_one", [small]),
      op("parties", "update_one", [{ _id: big._id }, { $set: { name: OLD } }]),
      ...moved.map(m => op("artworks", "update_one", [{ _id: m._id }, { $set: { "acquisition.$[x].party_key": small._id } }],
                           { array_filters: [{ "x.seq": m.seq }] })),
      op("artworks", "update_many", [{ "acquisition.party_key": big._id }, { $set: { "acquisition.$[x].party": OLD } }],
         { array_filters: [{ "x.party_key": big._id }] })]);
    spec("m6b' merge, keeping the smaller", [op("parties", "delete_one", [{ _id: big._id }]),
      op("artworks", "update_many", [{ "acquisition.party_key": big._id },
         { $set: { "acquisition.$[x].party_key": small._id, "acquisition.$[x].party": SMALL } }],
         { array_filters: [{ "x.party_key": big._id }] })]);
    spec("m6b' revert", revertSmall());
    quit(0);
  }
}
const after = state();
const same = JSON.stringify(before) === JSON.stringify(after);
print("RESULT " + JSON.stringify({ step: "m6 reverted", run: "-", result: { before, after, identical: same } }));
if (!same) quit(1);

// Atomicity. updateMany is atomic per document only. A multi-document
// transaction would make (a) or (b) atomic across documents, and needs a
// replica set or a sharded cluster.
const hello = db.hello();
let txn;
try {
  const s = db.getMongo().startSession();
  s.startTransaction();
  s.getDatabase("museum").parties.findOne({ _id: big._id });
  s.abortTransaction();
  txn = "a transaction can be started here";
} catch (e) {
  txn = `transaction refused: ${e.message}`;
}
print("RESULT " + JSON.stringify({ step: "m6 atomicity", run: "-", result: {
  topology: hello.setName ? `replica set ${hello.setName}` : "standalone (no replica set)",
  updateMany: "atomic per document, not across documents", transaction: txn } }));
