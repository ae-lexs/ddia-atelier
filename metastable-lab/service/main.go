// Command service is the system under test: GET /item/{id}, a read-through
// Redis cache in front of Postgres (reached through Toxiproxy).
//
// Two weaknesses are deliberate and must stay:
//  1. No bound on concurrent in-flight requests. The DB pool's wait queue is
//     the hidden, unbounded queue.
//  2. The server never checks whether the client has already given up: work
//     runs on a context detached from the client connection, so a client
//     timeout does not cancel the cache or DB call.
//
// The mitigation flags (Session 4, off by default) remove them one at a time:
// DEADLINE_PROPAGATION gives up on an attempt its client has abandoned, and
// LOAD_SHEDDING bounds the pool's wait queue at MAX_DB_WAITERS.
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/metric"
)

type server struct {
	cfg     Config
	db      *pgxpool.Pool
	cache   *redis.Client
	m       *Metrics
	waiters atomic.Int64 // requests waiting for a pool connection right now
}

// Responses of the mitigations, told apart from other errors by outcome.
const (
	statusExpired = http.StatusGatewayTimeout     // 504, outcome=expired
	statusShed    = http.StatusServiceUnavailable // 503, outcome=shed
)

func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))
	cfg := loadConfig()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	// The cache client speaks RESP, which Redis and Valkey share. Detect which
	// server answered so lab_config_info says what produced a run.
	cache := redis.NewClient(&redis.Options{Addr: cfg.CacheAddr})
	cfg.CacheEngine, cfg.CacheVersion = detectCache(ctx, cache)
	cfg.CacheMaxmemory = cacheConfig(ctx, cache, "maxmemory")
	cfg.CachePolicy = cacheConfig(ctx, cache, "maxmemory-policy")
	cfg.Log()

	m, shutdownMetrics, err := setupMetrics(ctx, cfg)
	if err != nil {
		fatal("metrics setup", err)
	}
	defer shutdownMetrics(context.Background())

	poolCfg, err := pgxpool.ParseConfig(cfg.DatabaseURL)
	if err != nil {
		fatal("parse DATABASE_URL", err)
	}
	poolCfg.MaxConns = cfg.DBPoolSize
	poolCfg.MinConns = cfg.DBPoolSize // open every connection up front: no warm-up effect in the pool
	db, err := pgxpool.NewWithConfig(ctx, poolCfg)
	if err != nil {
		fatal("connect to Postgres", err)
	}
	defer db.Close()

	s := &server{cfg: cfg, db: db, cache: cache, m: m}

	mux := http.NewServeMux()
	mux.HandleFunc("GET /item/{id}", s.getItem)
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) })

	srv := &http.Server{Addr: cfg.ListenAddr, Handler: mux}
	go func() {
		<-ctx.Done()
		srv.Shutdown(context.Background())
	}()
	slog.Info("listening", "addr", cfg.ListenAddr)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		fatal("http server", err)
	}
}

func (s *server) getItem(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	s.m.Inflight.Add(r.Context(), 1)
	defer s.m.Inflight.Add(r.Context(), -1)

	attempt := "1"
	if a := r.Header.Get("X-Attempt"); a != "" && a != "1" {
		attempt = "retry"
	}

	// Weakness 2: detach from the client. If the client times out and closes
	// the connection, this request still runs to completion.
	ctx := context.WithoutCancel(r.Context())
	attemptDeadline, hasDeadline := parseDeadline(r.Header.Get("X-Attempt-Deadline"))
	if !s.cfg.DeadlinePropagation {
		hasDeadline = false // the lookup never sees the deadline
	}

	status, body := s.lookup(ctx, r.PathValue("id"), attemptDeadline, hasDeadline)

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	w.Write(body)

	outcome := outcomeOf(status)
	elapsed := time.Since(start).Seconds()
	s.m.Requests.Add(ctx, 1, metric.WithAttributes(attribute.String("attempt", attempt), attribute.String("outcome", outcome)))
	s.m.RequestDuration.Record(ctx, elapsed, metric.WithAttributes(attribute.String("outcome", outcome)))
	// Wasted work is judged against this attempt's own deadline: the moment
	// the client abandoned it. X-Deadline (logical) is not read by the server.
	// An expired answer is the mitigation giving up, not completed work: it
	// is counted as outcome=expired, never as a late completion.
	if d, ok := parseDeadline(r.Header.Get("X-Attempt-Deadline")); ok && outcome != "expired" && time.Now().After(d) {
		s.m.LateCompletions.Add(ctx, 1, metric.WithAttributes(attribute.String("attempt", attempt)))
	}
}

// lookup is the read-through cache: Redis first, Postgres on a miss, then
// fill Redis. A Redis error is treated as a miss. With hasDeadline (the
// DEADLINE_PROPAGATION flag) the attempt's deadline is checked before the
// cache and bounds the wait for a pool connection; a query that has started
// runs to the end and fills the cache.
func (s *server) lookup(ctx context.Context, rawID string, deadline time.Time, hasDeadline bool) (int, []byte) {
	id, err := strconv.Atoi(rawID)
	if err != nil {
		return http.StatusBadRequest, []byte(`{"error":"id must be an integer"}`)
	}
	if hasDeadline && !time.Now().Before(deadline) {
		return statusExpired, []byte(`{"error":"deadline passed before the cache lookup"}`)
	}
	key := "item:" + rawID

	if cached, err := s.cache.Get(ctx, key).Bytes(); err == nil {
		s.m.CacheHits.Add(ctx, 1)
		return http.StatusOK, cached
	}
	s.m.CacheMisses.Add(ctx, 1)

	// LOAD_SHEDDING: join the pool's wait queue only if it is shorter than
	// MaxDBWaiters; otherwise answer 503 at once. Hits never get here.
	n := s.waiters.Add(1)
	if s.cfg.LoadShedding && n > int64(s.cfg.MaxDBWaiters) {
		s.waiters.Add(-1)
		return statusShed, []byte(`{"error":"database queue full"}`)
	}
	s.m.DBWaiters.Add(ctx, 1)

	// Weakness 1: without the flags, Acquire waits with no limit and no
	// timeout. Under overload this is where requests queue up.
	acquireCtx := ctx
	if hasDeadline {
		var cancel context.CancelFunc
		acquireCtx, cancel = context.WithDeadline(ctx, deadline)
		defer cancel()
	}
	waitStart := time.Now()
	conn, err := s.db.Acquire(acquireCtx)
	s.m.DBPoolWait.Record(ctx, time.Since(waitStart).Seconds())
	s.waiters.Add(-1)
	s.m.DBWaiters.Add(ctx, -1)
	if err != nil {
		if hasDeadline && errors.Is(err, context.DeadlineExceeded) {
			return statusExpired, []byte(`{"error":"deadline passed while waiting for a connection"}`)
		}
		return http.StatusInternalServerError, []byte(`{"error":"db unavailable"}`)
	}
	defer conn.Release()

	var body []byte
	// The query runs on ctx, not acquireCtx: once started it is not cut off.
	err = conn.QueryRow(ctx,
		`SELECT json_build_object('id', id, 'name', name, 'payload', payload)::text FROM items WHERE id = $1`, id,
	).Scan(&body)
	if errors.Is(err, pgx.ErrNoRows) {
		return http.StatusNotFound, []byte(`{"error":"not found"}`)
	}
	if err != nil {
		return http.StatusInternalServerError, []byte(`{"error":"query failed"}`)
	}
	s.cache.Set(ctx, key, body, s.cfg.CacheTTL)
	return http.StatusOK, body
}

func outcomeOf(status int) string {
	switch {
	case status < 400:
		return "ok"
	case status == http.StatusNotFound:
		return "not_found"
	case status == statusExpired:
		return "expired"
	case status == statusShed:
		return "shed"
	case status < 500:
		return "client_error"
	default:
		return "error"
	}
}

// parseDeadline reads X-Deadline and X-Attempt-Deadline: absolute Unix time in milliseconds.
func parseDeadline(h string) (time.Time, bool) {
	ms, err := strconv.ParseInt(h, 10, 64)
	if err != nil {
		return time.Time{}, false
	}
	return time.UnixMilli(ms), true
}

func fatal(msg string, err error) {
	slog.Error(msg, "err", err)
	os.Exit(1)
}

// detectCache reads the server's INFO: Valkey reports server_name:valkey and
// valkey_version; Redis reports only redis_version.
func detectCache(ctx context.Context, c *redis.Client) (engine, version string) {
	info, err := c.Info(ctx, "server").Result()
	if err != nil {
		slog.Error("cache INFO failed", "err", err)
		return "unknown", "unknown"
	}
	fields := map[string]string{}
	for _, line := range strings.Split(info, "\r\n") {
		if k, v, ok := strings.Cut(line, ":"); ok {
			fields[k] = v
		}
	}
	if v, ok := fields["valkey_version"]; ok {
		return "valkey", v
	}
	return "redis", fields["redis_version"]
}

// cacheConfig reads one setting with CONFIG GET, so the reported value is
// the one the cache server is actually running with.
func cacheConfig(ctx context.Context, c *redis.Client, key string) string {
	v, err := c.ConfigGet(ctx, key).Result()
	if err != nil || v[key] == "" {
		slog.Error("cache CONFIG GET failed", "key", key, "err", err)
		return "unknown"
	}
	return v[key]
}
