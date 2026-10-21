package tablesync

import (
	"context"
	"crypto/ed25519"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// Config configures a Syncer (see ConfigFromEnv for the variables).
type Config struct {
	S3     *S3
	Prefix string // e.g. "fencepost/tables/"
	// PublicKey verifies the manifest signature. nil = checksums only, which
	// cmd/decide allows in dev/test environments alone.
	PublicKey ed25519.PublicKey
	Poll      time.Duration // fallback poll interval (default 60 s)
	CacheDir  string        // optional: last good bundle on disk for restarts
	Channel   string        // Redis pub/sub channel (used by cmd/decide)
	// Environment is this decide's FENCEPOST_ENVIRONMENT; a manifest
	// published for another one is refused (CheckManifest).
	Environment string
}

// DefaultPoll is the fallback poll interval when no notification arrives.
const DefaultPoll = 60 * time.Second

// syncTimeout bounds one sync (latest.json plus both files), so a stalled
// object store can never wedge the loop.
const syncTimeout = 30 * time.Second

// Syncer pulls published bundles and swaps them into the live stores.
type Syncer struct {
	cfg      Config
	tables   *tables.Store
	policies *policy.Provider

	mu   sync.Mutex // one sync at a time
	etag string
	seq  atomic.Int64
	// floor is the highest seq this instance ever applied, persisted in
	// CacheDir (seqFile) and loaded by New: after a restart a bundle older
	// than it is a rollback even though nothing is applied yet.
	floor atomic.Int64
	now   func() time.Time

	applied, rejected atomic.Int64
}

// New builds a Syncer for the given stores.
func New(cfg Config, t *tables.Store, p *policy.Provider) *Syncer {
	if cfg.Poll <= 0 {
		cfg.Poll = DefaultPoll
	}
	s := &Syncer{cfg: cfg, tables: t, policies: p, now: time.Now}
	s.floor.Store(s.readFloor())
	return s
}

// seqFile holds the highest applied seq, next to the cached bundle.
const seqFile = "seq"

func (s *Syncer) readFloor() int64 {
	if s.cfg.CacheDir == "" {
		return 0
	}
	data, err := os.ReadFile(filepath.Join(s.cfg.CacheDir, seqFile))
	if err != nil {
		return 0
	}
	n, err := strconv.ParseInt(strings.TrimSpace(string(data)), 10, 64)
	if err != nil || n < 0 {
		slog.Warn("tables: unreadable seq floor, ignoring", "dir", s.cfg.CacheDir)
		return 0
	}
	return n
}

func (s *Syncer) writeFloor(seq int64) {
	if s.cfg.CacheDir == "" || seq <= s.floor.Load() {
		return
	}
	s.floor.Store(seq)
	if err := os.MkdirAll(s.cfg.CacheDir, 0o700); err != nil {
		slog.Warn("tables: cache dir unusable", "dir", s.cfg.CacheDir, "err", err)
		return
	}
	path := filepath.Join(s.cfg.CacheDir, seqFile)
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, []byte(strconv.FormatInt(seq, 10)+"\n"), 0o600); err != nil || os.Rename(tmp, path) != nil {
		slog.Warn("tables: seq floor write failed", "path", path, "err", err)
	}
}

// Floor is the persisted highest seq (0: none).
func (s *Syncer) Floor() int64 { return s.floor.Load() }

// Seq is the sequence number of the bundle in use (0: none yet).
func (s *Syncer) Seq() int64 { return s.seq.Load() }

// Applied and Rejected count bundles swapped in and bundles refused.
func (s *Syncer) Applied() int64  { return s.applied.Load() }
func (s *Syncer) Rejected() int64 { return s.rejected.Load() }

// ErrStale is a bundle whose seq is lower than the one in use (a rollback
// attempt, or a replica that has not caught up): refused.
var ErrStale = errors.New("tablesync: bundle older than the one in use")

func (s *Syncer) key(rel string) string { return s.cfg.Prefix + strings.TrimLeft(rel, "/") }

// Sync fetches latest.json and, when it names a newer bundle, verifies and
// applies it. Any error leaves the current snapshots in place.
func (s *Syncer) Sync(ctx context.Context, trigger string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	ctx, cancel := context.WithTimeout(ctx, syncTimeout)
	defer cancel()
	data, etag, notModified, err := s.cfg.S3.Get(ctx, s.key("latest.json"), s.etag)
	if err != nil {
		return s.fail(trigger, err)
	}
	if notModified {
		return nil
	}
	b, err := s.fetch(ctx, data)
	if errors.Is(err, errSame) {
		s.etag = etag
		return nil
	}
	if err != nil {
		return s.fail(trigger, err)
	}
	s.apply(b, trigger)
	s.etag = etag
	s.writeCache(b)
	return nil
}

var errSame = errors.New("same bundle")

// bundle is one verified, parsed bundle, ready to swap in.
type bundle struct {
	m                  *Manifest
	envelope, bots, pl []byte
	tables             *tables.Tables
	policies           map[string]*policy.Policy
}

func (s *Syncer) fetch(ctx context.Context, envelope []byte) (*bundle, error) {
	m, err := OpenEnvelope(envelope, s.cfg.PublicKey)
	if err != nil {
		return nil, err
	}
	if err := s.checkSeq(m.Seq); err != nil {
		return nil, err
	}
	if err := CheckManifest(m, s.now(), s.cfg.Environment); err != nil {
		return nil, err
	}
	get := func(f File) ([]byte, error) {
		data, _, _, err := s.cfg.S3.Get(ctx, s.key(f.Key), "")
		if err != nil {
			return nil, err
		}
		return data, CheckFile(f, data)
	}
	b := &bundle{m: m, envelope: envelope}
	if b.bots, err = get(m.Files.Bots); err != nil {
		return nil, err
	}
	if b.pl, err = get(m.Files.Policies); err != nil {
		return nil, err
	}
	return b, b.parse()
}

func (s *Syncer) checkSeq(seq int64) error {
	cur, floor := s.seq.Load(), s.floor.Load()
	switch {
	case cur > 0 && seq == cur:
		return errSame
	case seq < cur:
		return fmt.Errorf("%w: seq %d < %d", ErrStale, seq, cur)
	case seq < floor:
		// Nothing applied yet in this process, but an earlier run applied
		// a newer bundle: rollback.
		return fmt.Errorf("%w: seq %d < %d (applied before the restart)", ErrStale, seq, floor)
	}
	return nil
}

func (b *bundle) parse() error {
	t, err := tables.Parse(b.bots)
	if err != nil {
		return err
	}
	var doc struct {
		Sites map[string]*policy.Policy `json:"sites"`
	}
	if err := json.Unmarshal(b.pl, &doc); err != nil {
		return fmt.Errorf("tablesync: policies.json: %w", err)
	}
	for site, p := range doc.Sites {
		if p == nil {
			delete(doc.Sites, site)
			continue
		}
		if p.Site == "" {
			p.Site = site
		}
	}
	b.tables, b.policies = t, doc.Sites
	return nil
}

// apply swaps both snapshots in, back to back, after everything verified.
func (s *Syncer) apply(b *bundle, trigger string) {
	prev := s.tables.Current().Version
	s.tables.Swap(b.tables)
	s.policies.SetPublished(b.policies)
	s.seq.Store(b.m.Seq)
	s.writeFloor(b.m.Seq)
	s.applied.Add(1)
	slog.Info("tables: published bundle applied", "trigger", trigger, "seq", b.m.Seq,
		"tables", b.tables.Version, "previous_tables", prev, "sites", len(b.policies),
		"families", len(b.tables.Families), "published_at", b.m.PublishedAt)
}

func (s *Syncer) fail(trigger string, err error) error {
	s.rejected.Add(1)
	slog.Warn("tables: sync failed, keeping the current bundle", "trigger", trigger, "seq", s.seq.Load(), "err", err)
	return err
}

// ---- last good bundle on disk ----

var cacheFiles = [...]string{"latest.json", "bots.json", "policies.json"}

func (s *Syncer) writeCache(b *bundle) {
	if s.cfg.CacheDir == "" {
		return
	}
	if err := os.MkdirAll(s.cfg.CacheDir, 0o700); err != nil {
		slog.Warn("tables: cache dir unusable", "dir", s.cfg.CacheDir, "err", err)
		return
	}
	for i, data := range [][]byte{b.envelope, b.bots, b.pl} {
		path := filepath.Join(s.cfg.CacheDir, cacheFiles[i])
		tmp := path + ".tmp"
		if err := os.WriteFile(tmp, data, 0o600); err != nil || os.Rename(tmp, path) != nil {
			slog.Warn("tables: cache write failed", "path", path, "err", err)
			return
		}
	}
}

// LoadCache applies the bundle saved by the last successful sync, verified
// exactly like a downloaded one. Used at boot when the store is unreachable.
func (s *Syncer) LoadCache() error {
	if s.cfg.CacheDir == "" {
		return errors.New("tablesync: no cache dir")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	var parts [3][]byte
	for i, name := range cacheFiles {
		data, err := os.ReadFile(filepath.Join(s.cfg.CacheDir, name))
		if err != nil {
			return err
		}
		parts[i] = data
	}
	m, err := OpenEnvelope(parts[0], s.cfg.PublicKey)
	if err != nil {
		return err
	}
	if err := s.checkSeq(m.Seq); err != nil {
		return err
	}
	if err := CheckManifest(m, s.now(), s.cfg.Environment); err != nil {
		return err
	}
	if err := CheckFile(m.Files.Bots, parts[1]); err != nil {
		return err
	}
	if err := CheckFile(m.Files.Policies, parts[2]); err != nil {
		return err
	}
	b := &bundle{m: m, envelope: parts[0], bots: parts[1], pl: parts[2]}
	if err := b.parse(); err != nil {
		return err
	}
	s.apply(b, "cache")
	return nil
}

// ---- lifecycle ----

// Boot runs the first sync within timeout; when the store cannot be read it
// falls back to the cached bundle, and failing that to whatever the tables
// store already holds (BOTS_FILE / bots.json / embedded).
func (s *Syncer) Boot(ctx context.Context, timeout time.Duration) {
	c, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	if err := s.Sync(c, "boot"); err == nil && s.Seq() > 0 {
		return
	}
	if err := s.LoadCache(); err == nil {
		slog.Info("tables: object store unreachable at boot, using the cached bundle", "seq", s.Seq())
		return
	}
	slog.Warn("tables: no published bundle yet, serving the local tables until one arrives",
		"tables", s.tables.Current().Version)
}

// Run syncs on every notification (the payload is the published seq; one
// that is not newer is skipped without a fetch) and every Poll, until ctx is
// done. notify may be nil (no Redis: poll only).
func (s *Syncer) Run(ctx context.Context, notify <-chan string) {
	t := time.NewTicker(s.cfg.Poll)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			s.Sync(ctx, "poll")
		case msg, ok := <-notify:
			if !ok {
				notify = nil
				continue
			}
			if n, err := strconv.ParseInt(strings.TrimSpace(msg), 10, 64); err == nil && n <= s.Seq() {
				continue
			}
			s.Sync(ctx, "notify")
		}
	}
}

// ConfigFromEnv reads the TABLES_* variables. enabled is false (and the
// rest irrelevant) when TABLES_S3_BUCKET is unset: decide then reads
// BOTS_FILE / bots.json from disk as before.
func ConfigFromEnv(getenv func(string) string) (cfg Config, enabled bool, err error) {
	bucket := getenv("TABLES_S3_BUCKET")
	if bucket == "" {
		return Config{}, false, nil
	}
	endpoint := getenv("TABLES_S3_ENDPOINT")
	if endpoint == "" {
		return Config{}, true, errors.New("tablesync: TABLES_S3_ENDPOINT is required with TABLES_S3_BUCKET")
	}
	cfg.S3 = &S3{
		Endpoint: endpoint, Bucket: bucket, Region: getenv("TABLES_S3_REGION"),
		AccessKey: getenv("TABLES_S3_ACCESS_KEY"), SecretKey: getenv("TABLES_S3_SECRET_KEY"),
		PathStyle: getenv("TABLES_S3_PATH_STYLE") != "0",
	}
	cfg.Prefix = getenv("TABLES_S3_PREFIX")
	if cfg.Prefix == "" {
		cfg.Prefix = "fencepost/tables/"
	}
	if !strings.HasSuffix(cfg.Prefix, "/") {
		cfg.Prefix += "/"
	}
	for _, r := range cfg.Prefix {
		if !(r == '/' || r == '-' || r == '_' || r == '.' || r >= '0' && r <= '9' || r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z') {
			return Config{}, true, fmt.Errorf("tablesync: TABLES_S3_PREFIX %q: only letters, digits and / . - _", cfg.Prefix)
		}
	}
	if k := getenv("TABLES_PUBLIC_KEY"); k != "" {
		if cfg.PublicKey, err = ParsePublicKey(k); err != nil {
			return Config{}, true, err
		}
	}
	cfg.Poll = DefaultPoll
	if v := getenv("TABLES_POLL_INTERVAL"); v != "" {
		d, perr := time.ParseDuration(v)
		if perr != nil || d < time.Second {
			return Config{}, true, fmt.Errorf("tablesync: TABLES_POLL_INTERVAL %q: a Go duration of at least 1s", v)
		}
		cfg.Poll = d
	}
	cfg.CacheDir = getenv("TABLES_CACHE_DIR")
	cfg.Channel = getenv("TABLES_CHANNEL")
	if cfg.Channel == "" {
		cfg.Channel = "fencepost:tables"
	}
	return cfg, true, nil
}
