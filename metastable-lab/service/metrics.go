package main

import (
	"context"
	"time"

	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/exporters/otlp/otlpmetric/otlpmetricgrpc"
	"go.opentelemetry.io/otel/metric"
	sdkmetric "go.opentelemetry.io/otel/sdk/metric"
	"go.opentelemetry.io/otel/sdk/resource"
	semconv "go.opentelemetry.io/otel/semconv/v1.37.0"
)

// Metrics holds the server-side instruments. The OTLP-to-Prometheus
// translation adds the unit and _total suffixes, so "request_duration" with
// unit "s" becomes request_duration_seconds and "requests" becomes requests_total.
type Metrics struct {
	Requests        metric.Int64Counter       // requests_total{attempt, outcome}
	RequestDuration metric.Float64Histogram   // request_duration_seconds{outcome}
	Inflight        metric.Int64UpDownCounter // inflight_requests
	DBPoolWait      metric.Float64Histogram   // db_pool_wait_seconds
	CacheHits       metric.Int64Counter       // cache_hits_total
	CacheMisses     metric.Int64Counter       // cache_misses_total
	LateCompletions metric.Int64Counter       // late_completions_total{attempt}
	DBWaiters       metric.Int64UpDownCounter // db_pool_waiters: waiting for a pool connection now
}

// setupMetrics exports every 1 s over OTLP/gRPC to the Collector
// (OTEL_EXPORTER_OTLP_ENDPOINT). Histograms use base-2 exponential buckets,
// which Prometheus stores as native histograms, so quantiles need no
// hand-picked bucket boundaries.
func setupMetrics(ctx context.Context, cfg Config) (*Metrics, func(context.Context) error, error) {
	exp, err := otlpmetricgrpc.New(ctx, otlpmetricgrpc.WithInsecure())
	if err != nil {
		return nil, nil, err
	}
	res := resource.NewSchemaless(semconv.ServiceName("metastable-service"))
	expHist := sdkmetric.NewView(
		sdkmetric.Instrument{Kind: sdkmetric.InstrumentKindHistogram},
		sdkmetric.Stream{Aggregation: sdkmetric.AggregationBase2ExponentialHistogram{MaxSize: 160, MaxScale: 20}},
	)
	provider := sdkmetric.NewMeterProvider(
		sdkmetric.WithResource(res),
		sdkmetric.WithReader(sdkmetric.NewPeriodicReader(exp, sdkmetric.WithInterval(time.Second))),
		sdkmetric.WithView(expHist),
	)
	m := provider.Meter("metastable-lab")

	var ms Metrics
	must := func(err error) {
		if err != nil {
			panic(err)
		}
	}
	ms.Requests, err = m.Int64Counter("requests", metric.WithDescription("Requests by attempt (1 = original, retry) and outcome"))
	must(err)
	ms.RequestDuration, err = m.Float64Histogram("request_duration", metric.WithUnit("s"), metric.WithDescription("Server-side request duration by outcome"))
	must(err)
	ms.Inflight, err = m.Int64UpDownCounter("inflight_requests", metric.WithDescription("Requests currently being handled"))
	must(err)
	ms.DBPoolWait, err = m.Float64Histogram("db_pool_wait", metric.WithUnit("s"), metric.WithDescription("Time spent waiting for a DB connection from the pool"))
	must(err)
	ms.CacheHits, err = m.Int64Counter("cache_hits", metric.WithDescription("Redis cache hits"))
	must(err)
	ms.CacheMisses, err = m.Int64Counter("cache_misses", metric.WithDescription("Redis cache misses"))
	must(err)
	ms.LateCompletions, err = m.Int64Counter("late_completions", metric.WithDescription("Requests that finished after their X-Attempt-Deadline (wasted work); outcome=expired excluded"))
	must(err)
	ms.DBWaiters, err = m.Int64UpDownCounter("db_pool_waiters", metric.WithDescription("Requests waiting for a DB pool connection right now"))
	must(err)

	// lab_config_info: constant 1, labelled with the active configuration, so
	// every Grafana run shows which flags produced it.
	attrs := make([]attribute.KeyValue, 0, len(cfg.Attrs()))
	for _, kv := range cfg.Attrs() {
		attrs = append(attrs, attribute.String(kv[0], kv[1]))
	}
	_, err = m.Int64ObservableGauge("lab_config_info",
		metric.WithDescription("Active server configuration (value is always 1)"),
		metric.WithInt64Callback(func(_ context.Context, o metric.Int64Observer) error {
			o.Observe(1, metric.WithAttributes(attrs...))
			return nil
		}))
	must(err)
	// slo_target: the SLO_TARGET flag as a value, so PromQL can compute the
	// error budget (1 − slo_target) and the burn rate.
	_, err = m.Float64ObservableGauge("slo_target",
		metric.WithDescription("SLO on goodput ÷ offered (SLO_TARGET flag)"),
		metric.WithFloat64Callback(func(_ context.Context, o metric.Float64Observer) error {
			o.Observe(cfg.SLOTarget)
			return nil
		}))
	must(err)

	ms.zero(ctx)

	return &ms, provider.Shutdown, nil
}

// Label values every counter can take. zero() creates each series at 0 at
// startup, so on the dashboard "no data" means a broken pipeline, never
// "nothing happened".
var (
	attemptValues = []string{"1", "retry"}
	// expired: DEADLINE_PROPAGATION (504); shed: LOAD_SHEDDING (503).
	outcomeValues = []string{"ok", "not_found", "client_error", "error", "expired", "shed"}
)

func (ms *Metrics) zero(ctx context.Context) {
	for _, a := range attemptValues {
		for _, o := range outcomeValues {
			ms.Requests.Add(ctx, 0, metric.WithAttributes(attribute.String("attempt", a), attribute.String("outcome", o)))
		}
		ms.LateCompletions.Add(ctx, 0, metric.WithAttributes(attribute.String("attempt", a)))
	}
	ms.CacheHits.Add(ctx, 0)
	ms.CacheMisses.Add(ctx, 0)
	ms.Inflight.Add(ctx, 0)
	ms.DBWaiters.Add(ctx, 0)
}
