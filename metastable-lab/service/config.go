package main

import (
	"log/slog"
	"os"
	"strconv"
	"strings"
	"time"
)

// Config is read once from environment variables at startup.
// Every experiment phase and every mitigation is selected here, so two runs
// differ only in the flags they were started with.
type Config struct {
	// Plumbing.
	ListenAddr  string
	DatabaseURL string // points at Toxiproxy, not at Postgres directly
	CacheAddr   string
	DBPoolSize  int32
	CacheTTL    time.Duration

	// Detected at startup from the cache server's INFO, not configured.
	CacheEngine    string
	CacheVersion   string
	CacheMaxmemory string // bytes; 0 = unbounded
	CachePolicy    string // eviction policy

	// Reported only: the service does not act on these. LabProfile names the
	// make profile that started the stack; BaseDBLatencyMs is the latency
	// Toxiproxy adds to every Postgres response (applied by make up).
	LabProfile      string
	BaseDBLatencyMs int

	// Mitigation flags (Session 4), all off by default.
	// DeadlinePropagation: answer 504 (outcome=expired) once the attempt's own
	// deadline (X-Attempt-Deadline) has passed: checked before the cache
	// lookup, and used as the context deadline of the pool acquire.
	DeadlinePropagation bool
	// LoadShedding: on a cache miss, answer 503 (outcome=shed) at once when
	// MaxDBWaiters requests are already waiting for a pool connection.
	LoadShedding bool
	MaxDBWaiters int

	// SLOTarget is the user contract: the share of logical requests that must
	// be goodput (SLI = goodput ÷ offered). Exported as the gauge slo_target
	// for the dashboard's SLO line and burn rate; the service does not act on it.
	SLOTarget float64
}

func loadConfig() Config {
	return Config{
		ListenAddr:  env("LISTEN_ADDR", ":8080"),
		DatabaseURL: env("DATABASE_URL", "postgres://lab:lab@toxiproxy:5433/lab?sslmode=disable"),
		CacheAddr:   env("CACHE_ADDR", "valkey:6379"),
		DBPoolSize:  int32(envInt("DB_POOL_SIZE", 10)),
		CacheTTL:    time.Duration(envInt("CACHE_TTL_SECONDS", 3600)) * time.Second,

		LabProfile:      env("LAB_PROFILE", "none"),
		BaseDBLatencyMs: envInt("BASE_DB_LATENCY_MS", 0),

		DeadlinePropagation: envBool("DEADLINE_PROPAGATION", false),
		LoadShedding:        envBool("LOAD_SHEDDING", false),
		// Little's Law: pool throughput ≈ 116/s × wait budget ≈ 0.2 s
		// (client timeout 250 ms − one query ≈ 45 ms) ≈ 23 waiters.
		MaxDBWaiters: envInt("MAX_DB_WAITERS", 23),

		SLOTarget: envFloat("SLO_TARGET", 0.99),
	}
}

// Attrs is the configuration as string pairs: logged at startup and exported
// as the labels of the lab_config_info metric.
func (c Config) Attrs() [][2]string {
	return [][2]string{
		{"db_pool_size", strconv.Itoa(int(c.DBPoolSize))},
		{"cache_ttl_seconds", strconv.Itoa(int(c.CacheTTL.Seconds()))},
		{"cache_engine", c.CacheEngine},
		{"cache_version", c.CacheVersion},
		{"cache_maxmemory", c.CacheMaxmemory},
		{"cache_policy", c.CachePolicy},
		{"lab_profile", c.LabProfile},
		{"base_db_latency_ms", strconv.Itoa(c.BaseDBLatencyMs)},
		{"deadline_propagation", strconv.FormatBool(c.DeadlinePropagation)},
		{"load_shedding", strconv.FormatBool(c.LoadShedding)},
		{"max_db_waiters", strconv.Itoa(c.MaxDBWaiters)},
		{"slo_target", strconv.FormatFloat(c.SLOTarget, 'f', -1, 64)},
	}
}

func (c Config) Log() {
	args := []any{"listen_addr", c.ListenAddr, "cache_addr", c.CacheAddr}
	for _, kv := range c.Attrs() {
		args = append(args, kv[0], kv[1])
	}
	slog.Info("active configuration", args...)
}

func env(key, def string) string {
	if v, ok := os.LookupEnv(key); ok && v != "" {
		return v
	}
	return def
}

func envInt(key string, def int) int {
	v, err := strconv.Atoi(env(key, strconv.Itoa(def)))
	if err != nil {
		slog.Error("invalid integer flag, using default", "key", key, "default", def)
		return def
	}
	return v
}

func envFloat(key string, def float64) float64 {
	v, err := strconv.ParseFloat(env(key, strconv.FormatFloat(def, 'f', -1, 64)), 64)
	if err != nil || v <= 0 || v >= 1 {
		slog.Error("invalid fraction flag (0 < v < 1), using default", "key", key, "default", def)
		return def
	}
	return v
}

func envBool(key string, def bool) bool {
	switch strings.ToLower(env(key, strconv.FormatBool(def))) {
	case "1", "true", "on", "yes":
		return true
	case "0", "false", "off", "no":
		return false
	}
	slog.Error("invalid boolean flag, using default", "key", key, "default", def)
	return def
}
