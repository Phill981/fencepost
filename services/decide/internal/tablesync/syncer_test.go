package tablesync

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// fakeS3 is an in-memory bucket with ETags and request counting.
type fakeS3 struct {
	mu      sync.Mutex
	objects map[string][]byte
	gets    map[string]int
	down    bool
}

func newFakeS3(t *testing.T) (*fakeS3, *S3) {
	f := &fakeS3{objects: map[string][]byte{}, gets: map[string]int{}}
	srv := httptest.NewServer(f)
	t.Cleanup(srv.Close)
	return f, &S3{Endpoint: srv.URL, Bucket: "bkt", PathStyle: true, AccessKey: "k", SecretKey: "s"}
}

func (f *fakeS3) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if !strings.HasPrefix(r.Header.Get("Authorization"), "AWS4-HMAC-SHA256 Credential=k/") {
		http.Error(w, "unsigned", http.StatusForbidden)
		return
	}
	if f.down {
		http.Error(w, "down", http.StatusServiceUnavailable)
		return
	}
	key := strings.TrimPrefix(r.URL.Path, "/bkt/")
	switch r.Method {
	case http.MethodPut:
		body, _ := io.ReadAll(r.Body)
		f.objects[key] = body
	case http.MethodGet:
		f.gets[key]++
		data, ok := f.objects[key]
		if !ok {
			http.NotFound(w, r)
			return
		}
		sum := sha256.Sum256(data)
		etag := `"` + hex.EncodeToString(sum[:8]) + `"`
		if r.Header.Get("If-None-Match") == etag {
			w.WriteHeader(http.StatusNotModified)
			return
		}
		w.Header().Set("ETag", etag)
		w.Write(data)
	}
}

func (f *fakeS3) set(key string, data []byte) {
	f.mu.Lock()
	f.objects[key] = data
	f.mu.Unlock()
}

func (f *fakeS3) getCount(key string) int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.gets[key]
}

const prefix = "fp/tables/"

func botsDoc(version string) []byte {
	return []byte(fmt.Sprintf(`{"version":%q,"families":[{"id":"openai:gptbot","operator":"OpenAI","name":"GPTBot",`+
		`"ua_tokens":["GPTBot"],"purpose":"training","verify":["ip"],"ip_ranges":["20.171.206.0/24"]}],"search_engines":[]}`, version))
}

func policiesDoc(site, mode string) []byte {
	return []byte(fmt.Sprintf(`{"sites":{%q:{"version":3,"default_mode":%q,"default_actions":{"ai_training":"block"},"routes":[]}}}`, site, mode))
}

// publish writes a bundle the way the control plane does.
func publish(t *testing.T, f *fakeS3, priv ed25519.PrivateKey, seq int64, bots, pols []byte) {
	t.Helper()
	m := &Manifest{Format: Format, Seq: seq, PublishedAt: time.Now().UTC().Format(time.RFC3339), Sites: 1}
	dir := fmt.Sprintf("bundles/%d/", seq)
	m.Files.Bots = FileFor(dir+"bots.json", bots)
	m.Files.Policies = FileFor(dir+"policies.json", pols)
	f.set(prefix+m.Files.Bots.Key, bots)
	f.set(prefix+m.Files.Policies.Key, pols)
	env, err := Seal(m, priv)
	if err != nil {
		t.Fatal(err)
	}
	f.set(prefix+"latest.json", env)
}

func newStores(t *testing.T) (*tables.Store, *policy.Provider) {
	t.Helper()
	store, err := tables.Load("", "")
	if err != nil {
		t.Fatal(err)
	}
	return store, policy.NewProvider("", "")
}

func keys(t *testing.T) (ed25519.PublicKey, ed25519.PrivateKey) {
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	return pub, priv
}

func TestSyncAppliesVerifiedBundleAndKeepsLastGood(t *testing.T) {
	ctx := context.Background()
	f, s3 := newFakeS3(t)
	pub, priv := keys(t)
	store, prov := newStores(t)
	boot := store.Current().Version
	s := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, CacheDir: t.TempDir()}, store, prov)

	// Nothing published yet: the local tables stay.
	if err := s.Sync(ctx, "test"); !errors.Is(err, ErrNotFound) || store.Current().Version != boot {
		t.Fatalf("empty bucket: err %v, tables %s", err, store.Current().Version)
	}

	publish(t, f, priv, 100, botsDoc("v-pub-1"), policiesDoc("site_a", "enforce"))
	if err := s.Sync(ctx, "test"); err != nil {
		t.Fatal(err)
	}
	if store.Current().Version != "v-pub-1" || s.Seq() != 100 || !store.Published() {
		t.Fatalf("bundle not applied: %s seq %d", store.Current().Version, s.Seq())
	}
	if p := prov.Get("site_a"); p.DefaultMode != "enforce" || p.Site != "site_a" {
		t.Fatalf("published policy not served: %+v", p)
	}
	if p := prov.Get("site_other"); p.Version != 0 {
		t.Fatalf("an unpublished site must keep the default/control path: %+v", p)
	}

	// Unchanged latest.json: a conditional GET, no file downloads.
	before := f.getCount(prefix + "bundles/100/bots.json")
	s.Sync(ctx, "test")
	if f.getCount(prefix+"bundles/100/bots.json") != before {
		t.Error("an unchanged bundle must not be downloaded again")
	}

	cases := []struct {
		name string
		mut  func()
		want error
	}{
		{"bad signature", func() {
			_, other := keys(t)
			publish(t, f, other, 200, botsDoc("v-evil"), policiesDoc("site_a", "monitor"))
		}, ErrSignature},
		{"tampered file", func() {
			publish(t, f, priv, 201, botsDoc("v-pub-2"), policiesDoc("site_a", "monitor"))
			f.set(prefix+"bundles/201/bots.json", botsDoc("v-tampered"))
		}, ErrChecksum},
		{"older seq (rollback)", func() {
			publish(t, f, priv, 50, botsDoc("v-old"), policiesDoc("site_a", "monitor"))
		}, ErrStale},
		{"unparsable tables", func() {
			publish(t, f, priv, 202, []byte(`{"families":[]}`), policiesDoc("site_a", "monitor"))
		}, nil},
		{"store down", func() { f.mu.Lock(); f.down = true; f.mu.Unlock() }, nil},
	}
	for _, c := range cases {
		c.mut()
		err := s.Sync(ctx, "test")
		if err == nil || (c.want != nil && !errors.Is(err, c.want)) {
			t.Errorf("%s: err %v, want %v", c.name, err, c.want)
		}
		if store.Current().Version != "v-pub-1" || s.Seq() != 100 || prov.Get("site_a").DefaultMode != "enforce" {
			t.Fatalf("%s: last good bundle not kept (tables %s, seq %d)", c.name, store.Current().Version, s.Seq())
		}
	}
	f.mu.Lock()
	f.down = false
	f.mu.Unlock()

	publish(t, f, priv, 300, botsDoc("v-pub-3"), policiesDoc("site_a", "monitor"))
	if err := s.Sync(ctx, "test"); err != nil || store.Current().Version != "v-pub-3" {
		t.Fatalf("recovery: %v %s", err, store.Current().Version)
	}
	if s.Applied() != 2 {
		t.Errorf("applied = %d, want 2", s.Applied())
	}
}

func TestCacheSurvivesRestartWithStoreDown(t *testing.T) {
	ctx := context.Background()
	f, s3 := newFakeS3(t)
	pub, priv := keys(t)
	dir := t.TempDir()
	store, prov := newStores(t)
	publish(t, f, priv, 7, botsDoc("v-cached"), policiesDoc("site_a", "enforce"))
	if err := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, CacheDir: dir}, store, prov).Sync(ctx, "t"); err != nil {
		t.Fatal(err)
	}

	f.mu.Lock()
	f.down = true
	f.mu.Unlock()
	store2, prov2 := newStores(t)
	s2 := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, CacheDir: dir}, store2, prov2)
	s2.Boot(ctx, time.Second)
	if store2.Current().Version != "v-cached" || s2.Seq() != 7 || prov2.Get("site_a").DefaultMode != "enforce" {
		t.Fatalf("boot from cache: %s seq %d", store2.Current().Version, s2.Seq())
	}

	// A tampered cache is refused like a tampered download.
	os.WriteFile(filepath.Join(dir, "bots.json"), botsDoc("v-tampered"), 0o600)
	store3, prov3 := newStores(t)
	s3c := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, CacheDir: dir}, store3, prov3)
	s3c.Boot(ctx, time.Second)
	if store3.Published() || s3c.Seq() != 0 {
		t.Fatalf("tampered cache applied: %s", store3.Current().Version)
	}
}

func TestRunFollowsNotificationsAndPolls(t *testing.T) {
	f, s3 := newFakeS3(t)
	pub, priv := keys(t)
	store, prov := newStores(t)
	s := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, Poll: 50 * time.Millisecond}, store, prov)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	notify := make(chan string, 1)
	go s.Run(ctx, notify)

	wait := func(seq int64) {
		t.Helper()
		deadline := time.Now().Add(3 * time.Second)
		for s.Seq() != seq && time.Now().Before(deadline) {
			time.Sleep(5 * time.Millisecond)
		}
		if s.Seq() != seq {
			t.Fatalf("seq %d, want %d", s.Seq(), seq)
		}
	}
	publish(t, f, priv, 10, botsDoc("v-10"), policiesDoc("s", "monitor"))
	notify <- "10"
	wait(10)
	// No notification at all: the poll catches up.
	publish(t, f, priv, 11, botsDoc("v-11"), policiesDoc("s", "monitor"))
	wait(11)
	// A notification for a seq already in use costs no request.
	before := f.getCount(prefix + "latest.json")
	notify <- "11"
	time.Sleep(20 * time.Millisecond)
	if got := f.getCount(prefix + "latest.json"); got > before+1 { // at most one poll tick in between
		t.Errorf("stale notification fetched latest.json (%d → %d)", before, got)
	}
}

func TestUnsignedModeChecksumsOnly(t *testing.T) {
	f, s3 := newFakeS3(t)
	store, prov := newStores(t)
	publish(t, f, nil, 5, botsDoc("v-unsigned"), policiesDoc("s", "monitor"))
	if err := New(Config{S3: s3, Prefix: prefix}, store, prov).Sync(context.Background(), "t"); err != nil {
		t.Fatal(err)
	}
	pub, _ := keys(t)
	store2, prov2 := newStores(t)
	if err := New(Config{S3: s3, Prefix: prefix, PublicKey: pub}, store2, prov2).Sync(context.Background(), "t"); !errors.Is(err, ErrSignature) {
		t.Fatalf("an unsigned bundle must be refused once a key is configured: %v", err)
	}
}

func TestConfigFromEnv(t *testing.T) {
	env := map[string]string{}
	get := func(k string) string { return env[k] }
	if _, on, err := ConfigFromEnv(get); on || err != nil {
		t.Fatal("no bucket must mean disk mode")
	}
	env["TABLES_S3_BUCKET"] = "b"
	if _, _, err := ConfigFromEnv(get); err == nil {
		t.Error("bucket without endpoint accepted")
	}
	env["TABLES_S3_ENDPOINT"] = "http://127.0.0.1:9000"
	pub, _ := keys(t)
	env["TABLES_PUBLIC_KEY"] = encodeStd(pub)
	env["TABLES_S3_PREFIX"] = "x/y"
	cfg, on, err := ConfigFromEnv(get)
	if err != nil || !on || cfg.Prefix != "x/y/" || cfg.Poll != DefaultPoll || cfg.Channel != "fencepost:tables" ||
		!cfg.S3.PathStyle || !cfg.PublicKey.Equal(pub) {
		t.Fatalf("cfg %+v err %v", cfg, err)
	}
	env["TABLES_PUBLIC_KEY"] = "short"
	if _, _, err := ConfigFromEnv(get); err == nil {
		t.Error("bad key accepted")
	}
	env["TABLES_PUBLIC_KEY"] = ""
	env["TABLES_POLL_INTERVAL"] = "10ms"
	if _, _, err := ConfigFromEnv(get); err == nil {
		t.Error("sub-second poll accepted")
	}
	env["TABLES_POLL_INTERVAL"] = ""
	env["TABLES_S3_PREFIX"] = "../etc"
	if _, _, err := ConfigFromEnv(get); err != nil {
		t.Errorf("dots and slashes are allowed: %v", err)
	}
	env["TABLES_S3_PREFIX"] = "a b?"
	if _, _, err := ConfigFromEnv(get); err == nil {
		t.Error("prefix with spaces accepted")
	}
}

func encodeStd(b []byte) string {
	out, _ := json.Marshal(b) // []byte marshals as std base64
	return strings.Trim(string(out), `"`)
}
