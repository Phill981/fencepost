// Package h2fp implements the layer-4d HTTP/2 client fingerprint heuristics.
//
// The fingerprint is the "Akamai" format from Shuster, "Passive Fingerprinting
// of HTTP/2 Clients" (Black Hat EU 2017): four pipe-separated parts taken from
// the start of the client's connection,
//
//		SETTINGS|WINDOW_UPDATE|PRIORITY|PSEUDO_HEADER_ORDER
//		1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p
//
//	  - SETTINGS: the parameters of the client's first SETTINGS frame as
//	    id:value pairs, ";"-separated, in the order sent.
//	  - WINDOW_UPDATE: the increment of the first connection-level (stream 0)
//	    WINDOW_UPDATE, 0 when none was sent.
//	  - PRIORITY: PRIORITY frames sent before the first HEADERS as
//	    stream:exclusive:depends_on:weight tuples, ","-separated, 0 when none.
//	  - PSEUDO_HEADER_ORDER: the order of :method :authority :scheme :path in
//	    the first HEADERS frame as letters m a s p, ","-separated.
//
// Application code rarely sees these frames — TLS and HTTP/2 terminate at the
// web server or proxy — so the value reaches decide from wherever it is
// visible: a fronting proxy that computes it and forwards it as a header
// (the SDKs forward `x-h2-fingerprint` by default), or the Node SDK's own
// capture on a node:http2 server. The latter cannot observe WINDOW_UPDATE or
// PRIORITY frames, nor the order of SETTINGS or which of them were sent with
// their default value, so it sends a PARTIAL fingerprint: those parts are
// "*" and the settings are the sorted, non-default ones (see Partial).
//
// Everything here fails open: a missing, malformed or unknown fingerprint is
// neutral, and no signal from this package can push a request past the
// likely_automation band edge on its own.
package h2fp

import (
	"errors"
	"slices"
	"strconv"
	"strings"
)

// Limits keep a hostile header from costing anything meaningful to parse.
const (
	MaxLen        = 1024
	maxSettings   = 32
	maxPriorities = 64
)

// Unknown marks a part the capturing side could not observe ("*").
const Unknown = "*"

// Setting is one SETTINGS parameter.
type Setting struct {
	ID  uint16
	Val uint32
}

// Priority is one PRIORITY frame (weight as on the wire plus one, 1-256 —
// the convention used by the Akamai paper and by nginx-ssl-fingerprint).
type Priority struct {
	Stream    uint32
	Exclusive bool
	DependsOn uint32
	Weight    uint16
}

// Fingerprint is a parsed, normalised HTTP/2 fingerprint.
type Fingerprint struct {
	Settings []Setting
	// WindowUpdate is valid only when WUKnown.
	WindowUpdate uint32
	WUKnown      bool
	// Priorities is valid only when PrioKnown (empty = no PRIORITY frames).
	Priorities []Priority
	PrioKnown  bool
	// Pseudo is the pseudo-header order, e.g. "masp".
	Pseudo string
}

// Partial reports whether the capturing side could not observe every part
// (WINDOW_UPDATE or PRIORITY is "*"). The settings of a partial fingerprint
// are compared in their projected form (Projected).
func (f Fingerprint) Partial() bool { return !f.WUKnown || !f.PrioKnown }

// ErrMalformed is returned for anything that is not a well-formed fingerprint.
var ErrMalformed = errors.New("h2fp: malformed fingerprint")

// Parse parses and normalises an Akamai-format fingerprint. Normalisation:
// surrounding whitespace and case are ignored, "," is accepted between
// settings as well as ";", an empty PRIORITY part means "0", and the pseudo
// header order may be written "m,a,s,p" or "masp". A partial fingerprint has
// "*" for WINDOW_UPDATE and/or PRIORITY; its settings are projected (sorted,
// defaults and ids a capture cannot see dropped) so that the same client
// always yields the same string.
func Parse(s string) (Fingerprint, error) {
	var f Fingerprint
	s = strings.ToLower(strings.TrimSpace(s))
	if s == "" || len(s) > MaxLen {
		return f, ErrMalformed
	}
	parts := strings.Split(s, "|")
	if len(parts) != 4 {
		return f, ErrMalformed
	}
	for i := range parts {
		parts[i] = strings.TrimSpace(parts[i])
	}

	var err error
	if f.Settings, err = parseSettings(parts[0]); err != nil {
		return Fingerprint{}, err
	}

	if parts[1] != Unknown {
		v, err := strconv.ParseUint(parts[1], 10, 32)
		if err != nil {
			return Fingerprint{}, ErrMalformed
		}
		f.WindowUpdate, f.WUKnown = uint32(v), true
	}

	if parts[2] != Unknown {
		if f.Priorities, err = parsePriorities(parts[2]); err != nil {
			return Fingerprint{}, err
		}
		f.PrioKnown = true
	}

	if f.Pseudo, err = parsePseudo(parts[3]); err != nil {
		return Fingerprint{}, err
	}

	if f.Partial() {
		f.Settings = project(f.Settings)
	}
	return f, nil
}

func parseSettings(s string) ([]Setting, error) {
	if s == "" {
		return nil, nil // a client may send an empty SETTINGS frame (node:http2 does)
	}
	items := strings.FieldsFunc(s, func(r rune) bool { return r == ';' || r == ',' })
	if len(items) == 0 || len(items) > maxSettings {
		return nil, ErrMalformed
	}
	out := make([]Setting, 0, len(items))
	for _, it := range items {
		k, v, ok := strings.Cut(strings.TrimSpace(it), ":")
		if !ok {
			return nil, ErrMalformed
		}
		id, err := strconv.ParseUint(k, 10, 16)
		if err != nil || id == 0 {
			return nil, ErrMalformed
		}
		val, err := strconv.ParseUint(v, 10, 32)
		if err != nil {
			return nil, ErrMalformed
		}
		out = append(out, Setting{ID: uint16(id), Val: uint32(val)})
	}
	return out, nil
}

func parsePriorities(s string) ([]Priority, error) {
	if s == "" || s == "0" {
		return nil, nil
	}
	items := strings.Split(s, ",")
	if len(items) > maxPriorities {
		return nil, ErrMalformed
	}
	out := make([]Priority, 0, len(items))
	for _, it := range items {
		fs := strings.Split(strings.TrimSpace(it), ":")
		if len(fs) != 4 {
			return nil, ErrMalformed
		}
		var n [4]uint64
		for i, x := range fs {
			v, err := strconv.ParseUint(x, 10, 32)
			if err != nil {
				return nil, ErrMalformed
			}
			n[i] = v
		}
		if n[0] == 0 || n[0] > 1<<31-1 || n[1] > 1 || n[2] > 1<<31-1 || n[3] < 1 || n[3] > 256 {
			return nil, ErrMalformed
		}
		out = append(out, Priority{
			Stream: uint32(n[0]), Exclusive: n[1] == 1, DependsOn: uint32(n[2]), Weight: uint16(n[3]),
		})
	}
	return out, nil
}

// parsePseudo accepts "m,a,s,p" or "masp": each of m a s p at most once.
func parsePseudo(s string) (string, error) {
	s = strings.ReplaceAll(s, ",", "")
	if s == "" || len(s) > 4 {
		return "", ErrMalformed
	}
	seen := 0
	for _, c := range s {
		i := strings.IndexRune("masp", c)
		if i < 0 || seen&(1<<i) != 0 {
			return "", ErrMalformed
		}
		seen |= 1 << i
	}
	return s, nil
}

// RFC 9113 §6.5.2 initial values. A capture that only sees the effective
// remote settings (node:http2 `session.remoteSettings`) cannot tell "sent
// with the default value" from "not sent", so the projection drops defaults.
var settingDefaults = map[uint16]uint32{
	1: 4096,       // HEADER_TABLE_SIZE
	2: 1,          // ENABLE_PUSH
	3: 4294967295, // MAX_CONCURRENT_STREAMS (unlimited)
	4: 65535,      // INITIAL_WINDOW_SIZE
	5: 16384,      // MAX_FRAME_SIZE
	6: 4294967295, // MAX_HEADER_LIST_SIZE (unlimited)
	8: 0,          // ENABLE_CONNECT_PROTOCOL (RFC 8441)
}

// project is the view of SETTINGS a partial capture has: ids node:http2
// exposes (1-6, 8), last value per id wins, defaults dropped, sorted by id.
func project(in []Setting) []Setting {
	last := map[uint16]uint32{}
	for _, s := range in {
		if _, visible := settingDefaults[s.ID]; visible {
			last[s.ID] = s.Val
		}
	}
	out := make([]Setting, 0, len(last))
	for id, v := range last {
		if settingDefaults[id] != v {
			out = append(out, Setting{ID: id, Val: v})
		}
	}
	slices.SortFunc(out, func(a, b Setting) int { return int(a.ID) - int(b.ID) })
	return out
}

// Projected returns the settings as a partial capture would see them.
func (f Fingerprint) Projected() []Setting { return project(f.Settings) }

// String is the canonical form: Akamai format, "*" for unknown parts.
func (f Fingerprint) String() string {
	var b strings.Builder
	for i, s := range f.Settings {
		if i > 0 {
			b.WriteByte(';')
		}
		b.WriteString(strconv.FormatUint(uint64(s.ID), 10))
		b.WriteByte(':')
		b.WriteString(strconv.FormatUint(uint64(s.Val), 10))
	}
	b.WriteByte('|')
	if f.WUKnown {
		b.WriteString(strconv.FormatUint(uint64(f.WindowUpdate), 10))
	} else {
		b.WriteString(Unknown)
	}
	b.WriteByte('|')
	switch {
	case !f.PrioKnown:
		b.WriteString(Unknown)
	case len(f.Priorities) == 0:
		b.WriteByte('0')
	default:
		for i, p := range f.Priorities {
			if i > 0 {
				b.WriteByte(',')
			}
			ex := "0"
			if p.Exclusive {
				ex = "1"
			}
			b.WriteString(strconv.FormatUint(uint64(p.Stream), 10) + ":" + ex + ":" +
				strconv.FormatUint(uint64(p.DependsOn), 10) + ":" + strconv.FormatUint(uint64(p.Weight), 10))
		}
	}
	b.WriteByte('|')
	for i, c := range f.Pseudo {
		if i > 0 {
			b.WriteByte(',')
		}
		b.WriteRune(c)
	}
	return b.String()
}
