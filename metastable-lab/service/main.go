// Command service is the system under test: GET /item/{id}, a read-through
// Redis cache in front of Postgres (reached through Toxiproxy).
//
// Two weaknesses are deliberate and must stay:
//  1. No bound on concurrent in-flight requests. The DB pool's wait queue is
//     the hidden, unbounded queue.
//  2. The server never checks whether the client has already given up: work
//     runs on a context detached from the client connection, so a client
//     timeout does not cancel the cache or DB call.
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
	"syscall"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/metric"
)

type server struct {
	cfg   Config
	db    *pgxpool.Pool
	cache *redis.Client
	m     *Metrics
}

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

	status, body := s.lookup(ctx, r.PathValue("id"))

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	w.Write(body)

	outcome := outcomeOf(status)
	elapsed := time.Since(start).Seconds()
	s.m.Requests.Add(ctx, 1, metric.WithAttributes(attribute.String("attempt", attempt), attribute.String("outcome", outcome)))
	s.m.RequestDuration.Record(ctx, elapsed, metric.WithAttributes(attribute.String("outcome", outcome)))
	// Wasted work is judged against this attempt's own deadline: the moment
	// the client abandoned it. X-Deadline (logical) is read by later mitigations.
	if deadline, ok := parseDeadline(r.Header.Get("X-Attempt-Deadline")); ok && time.Now().After(deadline) {
		s.m.LateCompletions.Add(ctx, 1, metric.WithAttributes(attribute.String("attempt", attempt)))
	}
}

// lookup is the read-through cache: Redis first, Postgres on a miss, then
// fill Redis. A Redis error is treated as a miss.
func (s *server) lookup(ctx context.Context, rawID string) (int, []byte) {
	id, err := strconv.Atoi(rawID)
	if err != nil {
		return http.StatusBadRequest, []byte(`{"error":"id must be an integer"}`)
	}
	key := "item:" + rawID

	if cached, err := s.cache.Get(ctx, key).Bytes(); err == nil {
		s.m.CacheHits.Add(ctx, 1)
		return http.StatusOK, cached
	}
	s.m.CacheMisses.Add(ctx, 1)

	// Weakness 1: Acquire waits with no limit and no timeout. Under overload
	// this is where requests queue up.
	waitStart := time.Now()
	conn, err := s.db.Acquire(ctx)
	s.m.DBPoolWait.Record(ctx, time.Since(waitStart).Seconds())
	if err != nil {
		return http.StatusInternalServerError, []byte(`{"error":"db unavailable"}`)
	}
	defer conn.Release()

	var body []byte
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
