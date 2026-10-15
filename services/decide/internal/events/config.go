package events

import (
	"log/slog"
	"strings"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
)

// RegionConfig is where one data region's rows are stored.
type RegionConfig struct {
	Region        string
	ClickHouseURL string   // direct inserts (events + crawl_ledger); "" = none
	Sink          string   // clickhouse | kafka | both (ParseSink)
	Brokers       []string // Kafka bootstrap servers of this region
	Topic         string   // Kafka topic of this region
}

// HasKafka reports whether Kafka publishing is configured for the region.
func (c RegionConfig) HasKafka() bool { return len(c.Brokers) > 0 && c.Topic != "" }

// RegionConfigsFromEnv reads the per-region sink configuration.
//
// For each region R in license.Regions (env suffix upper-cased, e.g. _US):
//
//	CLICKHOUSE_URL_R   ClickHouse HTTP endpoint for R's events + crawl_ledger
//	KAFKA_TOPIC_R      Kafka topic for R's events (scorer of R consumes it)
//	KAFKA_BROKERS_R    brokers for R (default: KAFKA_BROKERS, but only when
//	                   KAFKA_TOPIC_R is set explicitly)
//	EVENTS_SINK_R      destination override (default: EVENTS_SINK)
//
// The default region ("eu") falls back to the pre-region single-store
// variables (CLICKHOUSE_URL, KAFKA_TOPIC, KAFKA_BROKERS), so an existing
// deployment keeps writing exactly where it did, and it always gets a sink
// (the in-memory ring when nothing is set, as before). Any other region gets
// a sink only when it is configured explicitly; without one its rows are
// dropped, never sent to another region's store.
func RegionConfigsFromEnv(getenv func(string) string) []RegionConfig {
	get := func(k string) string { return strings.TrimSpace(getenv(k)) }
	var out []RegionConfig
	for _, region := range license.Regions {
		suffix := "_" + strings.ToUpper(region)
		isDefault := region == license.DefaultRegion
		c := RegionConfig{Region: region}
		c.ClickHouseURL = get("CLICKHOUSE_URL" + suffix)
		c.Topic = get("KAFKA_TOPIC" + suffix)
		brokers := get("KAFKA_BROKERS" + suffix)
		mode := get("EVENTS_SINK" + suffix)
		if mode == "" {
			mode = get("EVENTS_SINK")
		}
		if isDefault {
			if c.ClickHouseURL == "" {
				c.ClickHouseURL = get("CLICKHOUSE_URL")
			}
			if c.Topic == "" {
				c.Topic = get("KAFKA_TOPIC")
			}
			if c.Topic == "" {
				c.Topic = "fencepost.events"
			}
			if brokers == "" {
				brokers = get("KAFKA_BROKERS")
			}
		} else if brokers == "" && c.Topic != "" {
			brokers = get("KAFKA_BROKERS")
		}
		c.Brokers = splitList(brokers)
		c.Sink = ParseSink(mode)
		if !isDefault {
			if c.ClickHouseURL == "" && !c.HasKafka() {
				continue // not configured: rows of this region are dropped
			}
			// A region configured only for Kafka must not fall into the
			// memory ring because the global mode says "clickhouse".
			if c.ClickHouseURL == "" && c.Sink == SinkClickHouse {
				c.Sink = SinkKafka
			}
		}
		out = append(out, c)
	}
	return out
}

func splitList(v string) []string {
	var out []string
	for _, b := range strings.Split(v, ",") {
		if b = strings.TrimSpace(b); b != "" {
			out = append(out, b)
		}
	}
	return out
}

// NewRegionalSinks builds the event router and the crawl_ledger router for
// the configured regions. The ledger always inserts straight into ClickHouse
// (never Kafka), so a region without CLICKHOUSE_URL_R has no ledger sink and
// drops its ledger rows; the default region keeps the memory-ring fallback.
func NewRegionalSinks(cfgs []RegionConfig) (eventsRouter, ledgerRouter *Sink) {
	evts := map[string]*Sink{}
	ledgers := map[string]*Sink{}
	for _, c := range cfgs {
		var brokers []string
		topic := ""
		if c.Sink != SinkClickHouse {
			brokers, topic = c.Brokers, c.Topic
		}
		evts[c.Region] = NewSinkWith(c.ClickHouseURL, c.Sink, brokers, topic)
		if c.ClickHouseURL != "" || c.Region == license.DefaultRegion {
			ledgers[c.Region] = NewTableSink(c.ClickHouseURL, LedgerTable)
		}
		slog.Info("events sink", "region", c.Region, "destination", c.Sink,
			"clickhouse", c.ClickHouseURL != "", "brokers", len(brokers), "topic", topic)
	}
	return NewRegionRouter(evts), NewRegionRouter(ledgers)
}
