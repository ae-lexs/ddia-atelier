// One k6 script for every run. PROFILE picks the load shape; the client
// behaviour flags below pick the client. Comparisons change one variable.
//
// Client behaviour (deliberately naive):
//   - each logical request sends X-Request-Id, X-Attempt (1, 2, 3…),
//     X-Deadline and X-Attempt-Deadline (absolute Unix ms, see DEADLINE_SCOPE)
//   - tight timeout (CLIENT_TIMEOUT_MS, default 250)
//   - on timeout or 5xx, retry immediately, up to CLIENT_RETRIES attempts in
//     total (default 3). No backoff, no jitter.
//
// Only the constant-arrival-rate executor is used: new logical requests start
// on schedule whether or not earlier ones finished (no coordinated omission).
import http from 'k6/http';
import { Counter } from 'k6/metrics';
import exec from 'k6/execution';

// ---- configuration (env vars) ---------------------------------------------
const flag = (name, def) => (__ENV[name] === undefined || __ENV[name] === '' ? def : __ENV[name]);
const bool = (v) => ['1', 'true', 'on', 'yes'].includes(String(v).toLowerCase());

const CFG = {
  profile: flag('PROFILE', 'sweep'),
  baseUrl: flag('BASE_URL', 'http://service:8080'),
  clientRetries: parseInt(flag('CLIENT_RETRIES', '3'), 10), // total attempts per logical request
  clientTimeoutMs: parseInt(flag('CLIENT_TIMEOUT_MS', '250'), 10),
  // logical: X-Deadline = first attempt start + timeout, the same on every
  //          attempt; goodput = 2xx before that deadline.
  // attempt: X-Deadline = this attempt's start + timeout (Session 1 behaviour).
  // X-Attempt-Deadline is always per attempt (the server's late-completion check).
  deadlineScope: flag('DEADLINE_SCOPE', 'logical'),
  // Reserved for later sessions: parsed and reported, not acted on.
  retryBudget: flag('RETRY_BUDGET', 'off'),
  backoffJitter: bool(flag('BACKOFF_JITTER', 'false')),
  // Key popularity: Zipf-like over ITEMS keys with exponent ZIPF_S.
  items: parseInt(flag('ITEMS', '100000'), 10),
  zipfS: parseFloat(flag('ZIPF_S', '1.1')),
  // Sweep shape.
  sweepRates: flag('SWEEP_RATES', '50,100,200,300,400,500,600,800,1000,1250,1500,1750,2000')
    .split(',').map((r) => parseInt(r, 10)),
  stepSeconds: parseInt(flag('STEP_SECONDS', '60'), 10),
  // Warm-up shape (PROFILE=warm): one constant rate for WARM_SECONDS.
  warmRate: parseInt(flag('WARM_RATE', '2000'), 10),
  warmSeconds: parseInt(flag('WARM_SECONDS', '30'), 10),
  runId: flag('RUN_ID', `run-${Date.now()}`),
};

// ---- load profiles -----------------------------------------------------------
// VUs: a logical request can hold a VU for up to retries × timeout.
function vusFor(rate) {
  const busySeconds = (CFG.clientRetries * CFG.clientTimeoutMs) / 1000;
  return { pre: Math.ceil(rate * busySeconds * 1.2) + 10, max: Math.ceil(rate * busySeconds * 2) + 50 };
}

function sweepScenarios() {
  const scenarios = {};
  CFG.sweepRates.forEach((rate, i) => {
    const name = `step_${String(i + 1).padStart(2, '0')}`;
    const vus = vusFor(rate);
    scenarios[name] = {
      executor: 'constant-arrival-rate',
      rate,
      timeUnit: '1s',
      duration: `${CFG.stepSeconds}s`,
      startTime: `${i * CFG.stepSeconds}s`,
      gracefulStop: '0s', // in-flight requests of a step must not spill into the next one
      preAllocatedVUs: vus.pre,
      maxVUs: vus.max,
      tags: { step: String(i + 1), target_rps: String(rate) },
    };
  });
  return scenarios;
}

function warmScenarios() {
  const vus = vusFor(CFG.warmRate);
  return {
    warm: {
      executor: 'constant-arrival-rate',
      rate: CFG.warmRate,
      timeUnit: '1s',
      duration: `${CFG.warmSeconds}s`,
      gracefulStop: '0s',
      preAllocatedVUs: vus.pre,
      maxVUs: vus.max,
    },
  };
}

const PROFILES = { sweep: sweepScenarios, warm: warmScenarios };
if (!PROFILES[CFG.profile]) throw new Error(`unknown PROFILE ${CFG.profile}`);
if (!['logical', 'attempt'].includes(CFG.deadlineScope)) throw new Error(`unknown DEADLINE_SCOPE ${CFG.deadlineScope}`);

export const options = {
  scenarios: PROFILES[CFG.profile](),
  // The client configuration rides on every k6 series as labels, so each
  // Grafana run shows which configuration produced it.
  tags: {
    run_id: CFG.runId,
    profile: CFG.profile,
    client_retries: String(CFG.clientRetries),
    client_timeout_ms: String(CFG.clientTimeoutMs),
    deadline_scope: CFG.deadlineScope,
    retry_budget: String(CFG.retryBudget),
    backoff_jitter: String(CFG.backoffJitter),
  },
  summaryTrendStats: ['p(50)', 'p(99)', 'max'],
  discardResponseBodies: true,
};

// ---- metrics ---------------------------------------------------------------
const originalRequests = new Counter('original_requests'); // offered load (logical requests)
const attempts = new Counter('attempts');                   // every HTTP attempt, originals + retries
const goodput = new Counter('goodput');                     // logical requests answered 2xx before their deadline (404s excluded)
const notFound = new Counter('not_found');                  // attempts answered 404: counted apart, never goodput
const timeouts = new Counter('client_timeouts');            // attempts abandoned by the client
const serverErrors = new Counter('server_errors');          // attempts answered 5xx

// ---- key popularity ----------------------------------------------------------
// Continuous approximation of a Zipf distribution with exponent s over ranks
// 1..N (inverse CDF of a bounded power law). Rank 1 is the most popular key.
// Closed form, so no per-VU lookup table. The clamp keeps every key inside
// the seeded range 1..ITEMS (seed.sql inserts ids 1..100000).
function zipfKey() {
  const n = CFG.items;
  const s = CFG.zipfS;
  const u = Math.random();
  const a = 1 - s;
  const rank = Math.floor(Math.pow((Math.pow(n + 1, a) - 1) * u + 1, 1 / a));
  return Math.min(Math.max(rank, 1), n);
}

// ---- lifecycle -----------------------------------------------------------------
export function setup() {
  // Create every counter series at 0, for every tag value it can take, so
  // "no data" on the dashboard means a broken pipeline, never "nothing happened".
  for (const c of [originalRequests, goodput, timeouts, serverErrors]) c.add(0);
  for (const attempt of ['1', 'retry']) {
    attempts.add(0, { attempt });
    notFound.add(0, { attempt });
  }
  console.log(`active client configuration ${JSON.stringify({ ...CFG, sweepRates: CFG.sweepRates.join(',') })}`);
  // Every scenario's startTime is relative to the end of setup, so this is
  // the zero of the step windows used by the sweep report.
  return { startedAtMs: Date.now(), cfg: CFG };
}

export default function () {
  const requestId = `${exec.vu.idInTest}-${exec.vu.iterationInScenario}-${Date.now()}`;
  const id = zipfKey();
  originalRequests.add(1);
  const logicalDeadline = Date.now() + CFG.clientTimeoutMs;

  for (let attempt = 1; attempt <= CFG.clientRetries; attempt++) {
    const attemptDeadline = Date.now() + CFG.clientTimeoutMs;
    const deadline = CFG.deadlineScope === 'logical' ? logicalDeadline : attemptDeadline;
    const attemptTag = attempt === 1 ? '1' : 'retry';
    attempts.add(1, { attempt: attemptTag });
    const res = http.get(`${CFG.baseUrl}/item/${id}`, {
      headers: {
        'X-Request-Id': requestId,
        'X-Attempt': String(attempt),
        'X-Deadline': String(deadline),
        'X-Attempt-Deadline': String(attemptDeadline),
      },
      timeout: `${CFG.clientTimeoutMs}ms`,
      tags: { name: 'GET /item/{id}', attempt: attemptTag },
    });

    if (res.status >= 200 && res.status < 300) {
      if (Date.now() <= deadline) goodput.add(1);
      return;
    }
    if (res.status === 404) {
      notFound.add(1, { attempt: attemptTag });
      return; // not goodput, and retrying will not help
    }
    if (res.status === 0) {
      timeouts.add(1); // k6 reports a client timeout as status 0
    } else if (res.status >= 500) {
      serverErrors.add(1);
    } else {
      return; // other 4xx: retrying will not help
    }
    // Retry immediately: no backoff, no jitter.
  }
}

// Sweep runs write their metadata so `make sweep-report` can find the step
// windows. Warm-up runs write nothing.
export function handleSummary(data) {
  if (CFG.profile !== 'sweep') return { stdout: '' };
  const meta = {
    run_id: CFG.runId,
    profile: CFG.profile,
    started_at_ms: data.setup_data ? data.setup_data.startedAtMs : null,
    // Shorter than steps × step_seconds when the sweep was stopped early.
    run_duration_ms: data.state.testRunDurationMs,
    step_seconds: CFG.stepSeconds,
    rates: CFG.sweepRates,
    config: CFG,
  };
  return {
    [`/results/${CFG.runId}/run.json`]: JSON.stringify(meta, null, 2),
    [`/results/${CFG.runId}/k6-summary.json`]: JSON.stringify(data, null, 2),
    stdout: `\nrun ${CFG.runId} finished; metadata in results/${CFG.runId}/run.json\n`,
  };
}
