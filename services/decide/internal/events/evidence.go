package events

// Reputation evidence: the trust model of shared reputation (layer 5).
//
// Shared reputation is cross-tenant: one site's visitors raise the score of
// the same IP prefix / JA4 on every other site of the region. So it must
// only ever be fed by what decide itself observed and concluded, never by
// what a tenant says it observed. POST /v1/events rows are tenant input
// (score, verdict, sample_rate, ip and ja4 are whatever the caller sends)
// and therefore never feed reputation.
//
// Instead, decide emits one Evidence record per decision it makes (a
// /v1/decide call), authored entirely by decide:
//
//   - site_id is the license's site (never client data);
//   - ip_prefix and ja4 are what the SDK sent for this decision; the tenant
//     controls them, which is why the scorer requires agreement between
//     several distinct sites and caps every site's share (services/scorer
//     reputation.py), so no single tenant can condemn an identifier;
//   - bad / hard are decide's own conclusion: bad = the score before any
//     reputation signal was ≥ 60 (so reputation cannot feed itself), hard =
//     bad and the verdict was block or limit;
//   - verified identities (published IP ranges, Web Bot Auth) and
//     allowlisted requests emit nothing: reputation is for unidentified
//     traffic, and a verified crawler blocked by policy is not abusive.
//
// The records travel on the region's Kafka topic with the message header
// fp-kind: evidence. Only decide produces to that topic and only decide's
// sink sets the header; a row posted to /v1/events is published with no
// header, whatever its body says, and the scorer inserts it into ClickHouse
// but never counts it towards reputation. Evidence records are never
// inserted into ClickHouse.

import (
	"context"
	"encoding/json"
	"log/slog"
	"net/netip"
	"time"

	"github.com/segmentio/kafka-go"
)

// EvidenceHeader marks a decide-authored reputation evidence message.
const (
	EvidenceHeader = "fp-kind"
	EvidenceKind   = "evidence"
)

// Evidence is one decide-authored reputation observation. The request path
// fills At and Addr; TS and IPPrefix are derived from them by the sink's
// worker (Finish), keeping the formatting off the hot path.
type Evidence struct {
	TS       string `json:"ts"`
	SiteID   string `json:"site_id"`
	IPPrefix string `json:"ip_prefix"`
	JA4      string `json:"ja4,omitempty"`
	Bad      uint8  `json:"bad"`
	Hard     uint8  `json:"hard"`

	At   time.Time  `json:"-"`
	Addr netip.Addr `json:"-"`
}

// Finish derives TS and IPPrefix from At and Addr when they are unset.
func (e *Evidence) Finish() {
	if e.TS == "" {
		at := e.At
		if at.IsZero() {
			at = time.Now()
		}
		e.TS = at.UTC().Format(chTime)
	}
	if e.IPPrefix == "" {
		e.IPPrefix = PrefixOf(e.Addr)
	}
}

// WantsEvidence reports whether a region's sink would ship evidence (it has
// a Kafka producer, i.e. a scorer downstream; or it is a memory-ring sink in
// tests). Callers skip building records otherwise.
func (s *Sink) WantsEvidence(region string) bool {
	leaf := s.Region(region)
	return leaf != nil && leaf.evid != nil && (leaf.kafka != nil || leaf.clickhouseURL == "")
}

// PushEvidence enqueues one evidence record for the region's scorer. Never
// blocks; overflow is dropped and counted.
func (s *Sink) PushEvidence(region string, ev Evidence) {
	leaf := s.Region(region)
	if leaf == nil || leaf.evid == nil {
		return
	}
	select {
	case leaf.evid <- ev:
	default:
		leaf.mu.Lock()
		leaf.evDropped++
		leaf.mu.Unlock()
	}
}

// RecentEvidence returns the evidence held in the memory ring (sinks without
// Kafka), oldest first. For tests.
func (s *Sink) RecentEvidence() []Evidence {
	if s.regions != nil {
		var out []Evidence
		for _, r := range s.Regions() {
			out = append(out, s.regions[r].RecentEvidence()...)
		}
		return out
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]Evidence(nil), s.evRing...)
}

func (s *Sink) runEvidence() {
	defer close(s.evDone)
	ticker := time.NewTicker(flushEvery)
	defer ticker.Stop()
	batch := make([]Evidence, 0, batchMax)
	flush := func() {
		if len(batch) == 0 {
			return
		}
		if s.kafka != nil {
			s.kafka.publishEvidence(batch)
		} else {
			s.mu.Lock()
			s.evRing = append(s.evRing, batch...)
			if n := len(s.evRing) - ringSize; n > 0 {
				s.evRing = append([]Evidence(nil), s.evRing[n:]...)
			}
			s.mu.Unlock()
		}
		batch = batch[:0]
	}
	for {
		select {
		case e, ok := <-s.evid:
			if !ok {
				flush()
				return
			}
			e.Finish()
			batch = append(batch, e)
			if len(batch) >= batchMax {
				flush()
			}
		case <-ticker.C:
			flush()
		}
	}
}

func (k *kafkaWriter) publishEvidence(batch []Evidence) {
	msgs := make([]kafka.Message, 0, len(batch))
	for _, e := range batch {
		b, err := json.Marshal(e)
		if err != nil {
			continue
		}
		msgs = append(msgs, kafka.Message{
			Value:   b,
			Headers: []kafka.Header{{Key: EvidenceHeader, Value: []byte(EvidenceKind)}},
		})
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := k.w.WriteMessages(ctx, msgs...); err != nil {
		slog.Warn("events: kafka evidence publish failed", "err", err, "batch", len(batch), "topic", k.topic)
	}
}
