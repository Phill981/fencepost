package model

import (
	"log/slog"
	"math/rand/v2"
	"os"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

// Config is the shadow-scoring configuration (env: FEATURE_LOGGING,
// FEATURE_LOG_RATE, MODEL_FILE; CLICKHOUSE_URL is shared with the events
// sink).
type Config struct {
	Logging       bool    // FEATURE_LOGGING=1; default off
	Rate          float64 // FEATURE_LOG_RATE in (0,1]; default 0.01
	ModelFile     string  // MODEL_FILE; empty = no shadow model
	ClickHouseURL string
}

// DefaultRate is the default FEATURE_LOG_RATE.
const DefaultRate = 0.01

// ConfigFromEnv reads the env. Anything unparsable falls back to the safe
// default (logging off, rate 0.01).
func ConfigFromEnv(clickhouseURL string) Config {
	c := Config{Rate: DefaultRate, ModelFile: strings.TrimSpace(os.Getenv("MODEL_FILE")), ClickHouseURL: clickhouseURL}
	switch strings.ToLower(strings.TrimSpace(os.Getenv("FEATURE_LOGGING"))) {
	case "1", "true", "on", "yes":
		c.Logging = true
	}
	if r, err := strconv.ParseFloat(strings.TrimSpace(os.Getenv("FEATURE_LOG_RATE")), 64); err == nil && r > 0 && r <= 1 {
		c.Rate = r
	}
	return c
}

// Shadow builds feature vectors, logs a sample of them and scores them with
// the shadow model. A nil *Shadow is valid and does nothing, which is what a
// default deployment (no FEATURE_LOGGING, no MODEL_FILE) runs.
//
// Nothing here returns a value to the caller: the model's output can only
// land in the features table.
type Shadow struct {
	ens     *Ensemble
	logging bool
	rate    float64
	weight  float32
	sink    *Sink
	sample  func() float64 // replaceable in tests

	evaluated, disagree, panics atomic.Int64
}

// New builds a Shadow from cfg. It returns nil when there is nothing to do.
// A MODEL_FILE that fails validation is logged and ignored: the service
// boots and runs without shadow scoring (feature logging, if on, continues
// with shadow_score = null).
func New(cfg Config) *Shadow {
	var ens *Ensemble
	if cfg.ModelFile != "" {
		e, err := LoadFile(cfg.ModelFile)
		if err != nil {
			slog.Error("model: MODEL_FILE rejected, running WITHOUT shadow scoring",
				"file", cfg.ModelFile, "err", err)
		} else {
			ens = e
			slog.Info("model: shadow model loaded (shadow mode: never affects verdicts)",
				"file", cfg.ModelFile, "model_id", e.ID, "trees", e.Trees(), "nodes", e.Nodes(),
				"max_depth", e.MaxDepth, "synthetic", e.Meta["synthetic"])
		}
	}
	if !cfg.Logging && ens == nil {
		return nil
	}
	if cfg.Rate <= 0 || cfg.Rate > 1 {
		cfg.Rate = DefaultRate
	}
	s := &Shadow{ens: ens, logging: cfg.Logging, rate: cfg.Rate, weight: float32(1 / cfg.Rate), sample: rand.Float64}
	if cfg.Logging {
		s.sink = NewSink(cfg.ClickHouseURL)
		slog.Info("model: feature logging on", "rate", cfg.Rate, "table", FeaturesTable,
			"clickhouse", cfg.ClickHouseURL != "")
	} else {
		slog.Warn("model: shadow model loaded but FEATURE_LOGGING is off; shadow scores are only counted, not stored")
	}
	return s
}

// Observe is the decide hook. It runs after the response is final, takes
// its input by value and returns nothing. It recovers its own panics: the
// decide handler's fail-open recover would otherwise turn a shadow bug into
// a changed verdict.
func (s *Shadow) Observe(o Obs) {
	if s == nil {
		return
	}
	defer func() {
		if rec := recover(); rec != nil {
			if s.panics.Add(1) == 1 {
				slog.Error("model: shadow observe panicked (verdict unaffected)", "panic", rec)
			}
		}
	}()
	logIt := s.logging && s.sample() < s.rate
	if !logIt && s.ens == nil {
		return
	}
	v := Build(&o)
	sc := 0
	if s.ens != nil {
		sc = s.ens.Score(&v)
		s.evaluated.Add(1)
		if (sc >= 60) != (o.Result.Score >= 60) {
			s.disagree.Add(1)
		}
	}
	if !logIt {
		return
	}
	row := Row{
		TS:             time.Now().UTC().Format("2006-01-02 15:04:05.000"),
		SiteID:         o.Site,
		RequestID:      o.RID,
		FeatureVersion: FeatureVersion,
		RuleScore:      o.Result.Score,
		RuleBand:       o.Result.Band,
		Verdict:        o.Verdict,
		Mode:           o.Mode,
		Family:         o.Result.Family,
		FamilyGroup:    o.Result.Group,
		Evidence:       o.Result.Evidence,
		SampleRate:     s.weight,
	}
	if row.Evidence == nil {
		row.Evidence = []string{}
	}
	if s.ens != nil {
		p := sc // declared here so only logged rows allocate
		row.ShadowScore, row.ModelID = &p, s.ens.ID
	}
	for i, f := range v {
		row.Features[i] = float32(f)
	}
	s.sink.Push(row)
}

// Stats reports shadow evaluations, rule/model disagreements at the 60
// (likely_automation) edge and recovered panics.
func (s *Shadow) Stats() (evaluated, disagree, panics int64) {
	if s == nil {
		return 0, 0, 0
	}
	return s.evaluated.Load(), s.disagree.Load(), s.panics.Load()
}

// Sink exposes the feature sink (nil when logging is off). Tests only.
func (s *Shadow) Sink() *Sink {
	if s == nil {
		return nil
	}
	return s.sink
}

// Close flushes the sink and logs the counters.
func (s *Shadow) Close() {
	if s == nil {
		return
	}
	ev, dis, pan := s.Stats()
	if s.sink != nil {
		s.sink.Close()
		pushed, dropped, shipped, failed := s.sink.Stats()
		slog.Info("model: feature sink closed", "pushed", pushed, "dropped", dropped, "shipped", shipped, "failed", failed)
	}
	slog.Info("model: shadow stats", "evaluated", ev, "disagree_at_60", dis, "panics", pan)
}
